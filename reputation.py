"""Extracción de opiniones explícitas y referencias informativas, sin inferir reseñas."""
from __future__ import annotations
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
import re
import unicodedata
from urllib.parse import urljoin, urlencode, urlsplit
from lxml import etree, html
from public_web import PublicFetcher, FetchError, hostname, normalize_url, restriction

MAX_REVIEWS=150
TOPICS={
    "Calidad y experiencia":("calidad","producto","funciona","resultado","sabor","efectivo","eficaz","quality","works","product"),
    "Precio y promociones":("precio","caro","barato","costo","descuento","oferta","promocion","price","expensive","cheap","discount"),
    "Servicio y atención":("servicio","atencion","amable","respuesta","cliente","soporte","service","support","customer","staff"),
    "Disponibilidad y compra":("disponibilidad","stock","agotado","existencia","comprar","compra","mayoreo","distribuidor","available","buy","sold out"),
    "Envíos y entregas":("envio","entrega","llego","pedido","paquete","delivery","shipping","order","package"),
    "Devoluciones y confianza":("devolucion","reembolso","estafa","fraude","garantia","refund","scam","return","warranty"),
    "Experiencia web":("pagina","sitio","navegacion","pago","carrito","website","checkout","payment"),
}
POS=("excelente","recomiendo","recomendado","recomendada","me encanta","me encanto","me gusta","muy bueno","muy buena","buena calidad","buen servicio","buena atencion","increible","maravilloso","perfecto","satisfecho","satisfecha","me funciono","me sirvio","rapido","amable","genial","en tiempo","excellent","great","love it","highly recommend","good quality","good service","works well","satisfied","fast delivery","amazing")
NEG=("pesimo","pesima","malo","mala","terrible","horrible","fraude","estafa","decepcion","decepcionado","no funciona","no sirve","no es excelente","no es bueno","no es buena","no estoy satisfecho","no estoy satisfecha","no me gusto","no me gusta","no recomiendo","no lo recomiendo","no lo recomiendo","no me llego","no llego","nunca llego","no contestan","no responden","mal servicio","mala calidad","mala atencion","muy caro","demasiado caro","dinero perdido","quiero un reembolso","quiero devolucion","danado","defectuoso","not recommend","does not work","doesn't work","not good","not satisfied","never arrived","bad service","poor quality","awful","scam","disappointed","broken","too expensive","refund")
INTENT=("cuanto cuesta","donde comprar","donde consigo","donde lo venden","me interesa","quiero comprar","quiero pedir","tienen disponible","hay stock","precio","mayoreo","donde encuentro","hacen envios","how much","where to buy","i want to buy","in stock")
RISK=("fraude","estafa","scam","producto falsificado","falsificacion","falsificado","reembolso","refund","reaccion adversa","efecto adverso","intoxicacion","alergia","hospitalizacion","adverse reaction")
POS_EMOJI=("😍","🥰","🤩","❤️","❤","👍","👏","💯")
NEG_EMOJI=("😡","🤬","👎","😠")

def norm(value):
    s=unicodedata.normalize("NFKD",str(value or "").casefold())
    s="".join(c for c in s if not unicodedata.combining(c))
    return " ".join(re.sub(r"[\u200b-\u200f]", "",s).split())

def hits(text,terms):
    return [t for t in terms if re.search(r"(?<!\w)"+re.escape(norm(t))+r"(?!\w)",text)]

def safe_text(value,limit=3000):
    if not isinstance(value,(str,int,float)): return ""
    value=str(value)
    if "<" in value and ">" in value:
        try: value=html.fragment_fromstring(value,create_parent=True).text_content()
        except (ValueError,etree.ParserError): pass
    value=" ".join(value.split())
    value=re.sub(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", "[correo omitido]", value)
    value=re.sub(r"\b(?:\+?52[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}\b","[teléfono omitido]",value)
    return value[:limit]

def number(v):
    try:
        if isinstance(v,bool): return None
        n=float(str(v).replace(",","."))
        return n if -1e8<n<1e8 else None
    except (TypeError,ValueError): return None

def scale_rating(r):
    if not isinstance(r,dict): return None,None,None
    value=number(r.get("ratingValue"))
    low=number(r.get("worstRating")) if r.get("worstRating") is not None else 1.0
    high=number(r.get("bestRating")) if r.get("bestRating") is not None else 5.0
    if low is None or high is None or value is None or high<=low or not low<=value<=high:
        return None,None,None
    return value,low,high

def rating_sentiment(value,low,high):
    if value is None: return None
    p=(value-low)/(high-low)
    if p>=0.75:return "Positivo"
    if p<=0.25:return "Negativo"
    return "Neutral"

def classify(text,value=None,low=None,high=None):
    normalized=norm(text)
    # No convertir consultas ni ausencia de palabras en opiniones neutras.
    normalized=re.sub(r"https?://\S+|@[\w.]+"," ",normalized)
    normalized=re.sub(r"\bno (?:es |esta |fue )?mal[oa]?\b"," ",normalized)
    negative=hits(normalized,NEG)
    pos_text=normalized
    for phrase in sorted(negative,key=len,reverse=True):
        pos_text=re.sub(r"(?<!\w)"+re.escape(phrase)+r"(?!\w)"," ",pos_text)
    positive=hits(pos_text,POS)
    pos_emoji=[e for e in POS_EMOJI if e in text]
    neg_emoji=[e for e in NEG_EMOJI if e in text]
    interest=hits(normalized,INTENT)
    intent=bool(interest and ("?" in text or "¿" in text or hits(normalized,("me interesa","quiero comprar","quiero pedir","i want to buy","donde comprar","cuanto cuesta","donde consigo"))))
    positive+=pos_emoji; negative+=neg_emoji
    textual="Mixto" if positive and negative else "Positivo" if positive else "Negativo" if negative else None
    sr=rating_sentiment(value,low,high)
    if textual=="Mixto" or (sr in ("Positivo","Negativo") and textual and sr!=textual):
        label="Mixto"
    elif sr in ("Positivo","Negativo"):
        label=sr
    elif textual:
        label=textual
    elif sr=="Neutral":
        label="Neutral"
    elif intent:
        label="Consulta"
    else: label="Sin clasificar"
    return label, "; ".join(positive+negative) or ("Valoración numérica" if sr else "Sin señal clara"), intent, bool(hits(normalized,RISK)), [topic for topic,terms in TOPICS.items() if hits(normalized,terms)]

def types(node):
    raw=node.get("@type",[])
    raw=raw if isinstance(raw,list) else [raw]
    return {str(x).rstrip("/").rsplit("/",1)[-1].rsplit(":",1)[-1].lower() for x in raw}

def subject_name(obj):
    if isinstance(obj,str):return safe_text(obj,150) if not obj.startswith(("http:","https:","#")) else ""
    if isinstance(obj,dict):return safe_text(obj.get("name") or obj.get("headline"),150)
    return ""

def clean_date(value):
    if not isinstance(value,str) or not value.strip():return ""
    try:
        return datetime.fromisoformat(value.strip().replace("Z","+00:00")).isoformat()
    except ValueError:
        return ""

def new_review(url,body,rating,subject="",date="",kind="Reseña estructurada",title=""):
    text=safe_text(body)
    title=safe_text(title,250)
    if title and (not text or norm(title) not in norm(text)):
        text=(title + (": "+text if text else ""))[:3000]
    value,low,high=scale_rating(rating)
    if not text and value is None: return None
    label,reason,intent,risk,topics=classify(text,value,low,high)
    return {"Fuente":url,"Dominio":hostname(url),"Objeto reseñado":subject or "No especificado","Tipo":kind,
            "Fecha publicada":clean_date(date),"Comentario":text,"Valoración":value,"Mínimo":low,"Máximo":high,
            "Sentimiento":label,"Señales":reason,"Consulta comercial":intent,"Revisar alerta":risk,"Temas":" | ".join(topics)}

def parse_page(body,url):
    try:
        doc=html.fromstring(body,parser=html.HTMLParser(no_network=True,recover=True))
    except (etree.ParserError,ValueError,TypeError):
        raise FetchError("No se pudo interpretar el HTML de la página.") from None
    entities=[]; reviews=[]; aggregates=[]
    name=next((safe_text(x,120) for x in doc.xpath('//meta[@property="og:site_name"]/@content') if safe_text(x)),"")
    title=safe_text(" ".join(doc.xpath("//title/text()")[:1]),150)
    default_subject=name or title or hostname(url)
    for script in doc.xpath('//script[@type="application/ld+json"]')[:60]:
        raw=script.text or ""
        if len(raw)>1_000_000: continue
        try: entities.append(json.loads(raw))
        except (ValueError,RecursionError): continue
    # Recorrer el grafo sin interpretar textos de publicidad como opiniones.
    stack=[(x,"",0) for x in entities]; seen_nodes=0
    while stack and seen_nodes<8000 and len(reviews)<MAX_REVIEWS:
        node,context,depth=stack.pop()
        seen_nodes+=1
        if depth>35: continue
        if isinstance(node,list):
            stack.extend((x,context,depth+1) for x in node[:1000])
            continue
        if not isinstance(node,dict):continue
        t=types(node)
        current=context
        if not t.intersection({"review","comment","aggregaterating","rating","person","author"}):
            current=subject_name(node) or context
        if name=="" and t.intersection({"organization","website","localbusiness"}) and subject_name(node):
            name=subject_name(node)
        if "review" in t:
            subject=subject_name(node.get("itemReviewed")) or context
            review=new_review(url,node.get("reviewBody") or node.get("description") or node.get("text"),node.get("reviewRating"),
                              subject,node.get("datePublished"),"Reseña estructurada",node.get("name"))
            if review: reviews.append(review)
        elif "comment" in t and (node.get("text") or node.get("description")):
            review=new_review(url,node.get("text") or node.get("description"),None,context,node.get("datePublished"),"Comentario público estructurado")
            if review: reviews.append(review)
        if "aggregaterating" in t:
            value,low,high=scale_rating(node)
            if value is not None:
                aggregates.append({"Fuente":url,"Dominio":hostname(url),"Objeto reseñado":context or default_subject,"Valoración":value,"Mínimo":low,"Máximo":high,
                                   "Núm. reseñas declarado":number(node.get("reviewCount")),"Núm. valoraciones declarado":number(node.get("ratingCount"))})
        for k,v in node.items():
            if k not in ("author","publisher","itemReviewed","reviewRating") and isinstance(v,(dict,list)):
                stack.append((v,current,depth+1))
    # Reseñas HTML con microdatos explícitos. Leer solo el texto marcado como reseña.
    def prop(el,key):
        fields=el.xpath('.//*[@itemprop and contains(concat(" ",normalize-space(@itemprop)," ")," '+key+' ")]')
        if not fields:return ""
        obj=fields[0]
        return obj.get("content") or obj.get("datetime") or obj.get("value") or obj.text_content()
    for el in doc.xpath('//*[@itemscope and (@itemtype="https://schema.org/Review" or @itemtype="http://schema.org/Review")]')[:MAX_REVIEWS]:
        rt={k:prop(el,k) for k in ("ratingValue","worstRating","bestRating")}
        rt={k:v for k,v in rt.items() if v}
        r=new_review(url,prop(el,"reviewBody") or prop(el,"description"),rt,prop(el,"itemReviewed"),prop(el,"datePublished"),"Reseña en HTML",prop(el,"name"))
        if r:reviews.append(r)
    for el in doc.xpath('//*[@itemscope and (@itemtype="https://schema.org/AggregateRating" or @itemtype="http://schema.org/AggregateRating")]')[:100]:
        rt={k:prop(el,k) for k in ("ratingValue","worstRating","bestRating")}
        rt={k:v for k,v in rt.items() if v}
        value,low,high=scale_rating(rt)
        if value is not None:
            parent=el.xpath('ancestor::*[@itemscope][1]')
            owner=prop(parent[0],"name") if parent else ""
            aggregates.append({"Fuente":url,"Dominio":hostname(url),"Objeto reseñado":safe_text(owner,150) or default_subject,
                               "Valoración":value,"Mínimo":low,"Máximo":high,
                               "Núm. reseñas declarado":number(prop(el,"reviewCount")),"Núm. valoraciones declarado":number(prop(el,"ratingCount"))})
    # WordPress y blogs: solo bloques explícitos de comentarios.
    for el in doc.xpath('//*[@id="comments"]//*[contains(concat(" ",normalize-space(@class)," ")," comment-content ")] | //*[contains(concat(" ",normalize-space(@class)," ")," comment-list ")]//*[contains(concat(" ",normalize-space(@class)," ")," comment-content ")]')[:MAX_REVIEWS]:
        r=new_review(url,el.text_content(),None,title,"","Comentario público del artículo")
        if r:reviews.append(r)
    # Descubrir hasta dos páginas públicas del mismo sitio explícitamente identificadas.
    links=[]
    for a in doc.xpath("//a[@href]")[:1500]:
        label=norm(a.text_content())
        path=str(a.get("href") or "")
        if not path or path.startswith(("#","mailto:","tel:","javascript:")):continue
        if not re.search(r"\b(resenas|opiniones|testimonios|reviews|testimonials|valoraciones|comentarios)\b",label+" "+norm(path).replace("-"," ")):continue
        try:nxt=normalize_url(urljoin(url,path))
        except FetchError:continue
        if (hostname(nxt).removeprefix("www.")==hostname(url).removeprefix("www.") and nxt!=url and nxt not in links and not restriction(nxt)):
            links.append(nxt)
        if len(links)>=2:break
    return {"name":name,"title":title,"reviews":reviews[:MAX_REVIEWS],"aggregates":aggregates[:100],"related":links}

def dedup(rows):
    output=[]; seen=set()
    for r in rows:
        # Evitar doble conteo del mismo cuerpo en HTML y JSON-LD.
        # Las reseñas sin texto podrían coincidir en valor; no multiplicarlas artificialmente.
        key=(r["Dominio"].removeprefix("www."),norm(r["Comentario"]) or ("sin texto",r["Objeto reseñado"],r["Valoración"]))
        if key in seen:continue
        seen.add(key); output.append(r)
        if len(output)>=MAX_REVIEWS:break
    return output

def brand_from_url(url):
    parts=hostname(url).removeprefix("www.").split(".")
    if not parts:return ""
    return parts[0]

def news_search(query,days,fetcher,now):
    # Feed público de noticias de mejor esfuerzo; no es una API oficial con SLA
    # ni una consulta exhaustiva de las opiniones en todo Internet.
    q=query.strip()
    if not q:return [],"No se identificó un nombre para buscar."
    q='"'+q.replace('"',"")[:110]+'"'
    url="https://news.google.com/rss/search?"+urlencode({"q":q,"hl":"es-419","gl":"MX","ceid":"MX:es-419"})
    try:
        r=fetcher.fetch(url,html_only=False,check_robots=False)
        if hostname(r.url)!="news.google.com":raise FetchError("El feed cambió de dominio.")
        root=etree.fromstring(r.body,parser=etree.XMLParser(resolve_entities=False,load_dtd=False,no_network=True,recover=False))
        if etree.QName(root).localname.lower()!="rss":raise FetchError("El servicio no devolvió un RSS compatible.")
    except (FetchError,etree.XMLSyntaxError,ValueError) as e:
        return [],"Noticias no disponibles en esta consulta. "+(str(e) if isinstance(e,FetchError) else "Respuesta RSS inválida.")
    result=[]; seen=set(); end=now.astimezone(timezone.utc); start=end-timedelta(days=days)
    for item in root.xpath("./channel/item")[:150]:
        title=safe_text(item.findtext("title"),350); source=safe_text(item.findtext("source"),150)
        try:
            link=normalize_url(item.findtext("link"))
            dt=parsedate_to_datetime(item.findtext("pubDate") or "").astimezone(timezone.utc)
        except (FetchError,ValueError,TypeError,OverflowError):continue
        if not title or not start<=dt<=end or (norm(title),norm(source)) in seen:continue
        # Mostrar potencial coincidencia, no afirmar identidad de marca verificada.
        seen.add((norm(title),norm(source)))
        result.append({"Titular":title,"Medio":source,"Fecha UTC":dt.isoformat(),"Enlace":link,"Tipo":"Mención potencial; no es reseña"})
    return result[:30],f"RSS de noticias consultado: {min(30,len(result))} coincidencias potenciales en {days} días."

def analyze(raw,days=90,brand="",extra_urls=(),fetcher_factory=PublicFetcher,now=None):
    now=now or datetime.now(timezone.utc)
    url=normalize_url(raw)
    fetcher=fetcher_factory()
    reviews=[]; ratings=[]; sources=[]; name=""; reviewed=set()
    def scan(target,discover=False):
        nonlocal name
        if target in reviewed:return []
        reviewed.add(target)
        reason=restriction(target)
        if reason:
            sources.append({"Fuente":target,"Estado":"Acceso limitado","Detalle":reason})
            return []
        try:
            result=fetcher.fetch(target)
            data=parse_page(result.body,result.url)
        except FetchError as e:
            sources.append({"Fuente":target,"Estado":"No accesible","Detalle":str(e)})
            return []
        reviewed.add(result.url)
        if discover:name=data["name"]
        reviews.extend(data["reviews"]); ratings.extend(data["aggregates"])
        sources.append({"Fuente":result.url,"Estado":"Consultada","Detalle":f'{len(data["reviews"])} registros candidatos; {len(data["aggregates"])} valoraciones globales declaradas.'})
        return data["related"] if discover else []
    related=scan(url,True)
    for target in related+list(extra_urls)[:2]:
        try: target=normalize_url(target)
        except FetchError as e:
            sources.append({"Fuente":"URL adicional","Estado":"No válida","Detalle":str(e)})
            continue
        scan(target)
    # En vínculos de plataformas restringidas no buscar el nombre de la plataforma
    # como si fuera la marca. El nombre adicional permite ampliar explícitamente.
    query=safe_text(brand,120) or (name or brand_from_url(url) if not restriction(url) else "")
    if query:
        news,news_status=news_search(query,days,fetcher,now)
    else:
        news,news_status=[],"Sin nombre de marca inequívoco. Puedes indicarlo en opciones avanzadas."
    sources.append({"Fuente":"Google News (RSS público)","Estado":"Consultada" if news_status.startswith("RSS de noticias") else "No disponible","Detalle":news_status})
    reviews=dedup(reviews)
    # Las fuentes proporcionadas podrían ser de otra marca: mantener objetos y
    # fuentes visibles; no afirmar que el conjunto sea reputación de toda la marca.
    base=hostname(url).removeprefix("www.")
    for r in reviews:
        r["Origen"]="Sitio del enlace principal" if r["Dominio"].removeprefix("www.")==base else "Otro dominio consultado"
    # No aplicar filtro artificial de fechas a opiniones sin fecha; mostrarlo explícitamente.
    unique_ratings=[]; found=set()
    for r in ratings:
        key=(r["Dominio"],norm(r["Objeto reseñado"]),r["Valoración"],r["Mínimo"],r["Máximo"],r["Núm. reseñas declarado"],r["Núm. valoraciones declarado"])
        if key not in found:found.add(key);unique_ratings.append(r)
    return {"url":url,"name":query or hostname(url),"now":now,"days":days,"reviews":reviews,"ratings":unique_ratings[:100],"news":news,"sources":sources,"news_status":news_status}

def metrics(rows):
    count=Counter(r["Sentimiento"] for r in rows)
    favorable=count["Positivo"]; negative=count["Negativo"]; evaluables=favorable+negative+count["Neutral"]+count["Mixto"]
    # Índice de favorable entre opiniones evaluables, no una reputación universal.
    # 10 opiniones y 20% de cobertura: umbral prudente, no estadístico.
    score=round(100*favorable/evaluables) if evaluables>=10 and evaluables>=0.2*len(rows) else None
    topics=Counter(t for row in rows for t in row["Temas"].split(" | ") if t)
    return {"total":len(rows),"count":count,"evaluable":evaluables,"score":score,"coverage":round(100*evaluables/len(rows),1) if rows else None,
            "queries":sum(r["Consulta comercial"] for r in rows),"risk":sum(r["Revisar alerta"] for r in rows),"topics":topics}
