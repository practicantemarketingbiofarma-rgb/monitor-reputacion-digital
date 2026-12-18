from __future__ import annotations
import html as html_escape
from urllib.parse import quote_plus
import pandas as pd
import streamlit as st
from public_web import FetchError
from reputation import analyze, metrics
from report import build_excel, file_name, local_date

st.set_page_config(page_title="Monitor de Reputación Digital",page_icon="🔎",layout="wide")
st.markdown("""
<style>
.block-container {max-width:1200px;padding-top:2rem;padding-bottom:3rem}
[data-testid="stMetric"] {background:#F4F8F8;border:1px solid #E0E8E8;border-radius:12px;padding:15px 16px}
[data-testid="stMetricLabel"] {color:#41606A}
[data-testid="stMetricValue"] {color:#176B79;font-weight:650}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:14px}
h1,h2,h3 {letter-spacing:-.035em}
.reputation-ring {width:156px;height:156px;border-radius:50%;display:grid;place-items:center;margin:12px auto}
.reputation-ring > div {width:136px;height:136px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:white;font-size:42px;font-weight:700;letter-spacing:-2px}
.ring-label {text-align:center;font-weight:650;font-size:18px;margin:6px 0}
.ring-caption {text-align:center;color:#63747A;font-size:14px}
</style>
""",unsafe_allow_html=True)

def gauge(score,evaluables,total):
    color="#168467" if score is not None and score>=80 else "#B47A10" if score is not None and score>=50 else "#BB4B55" if score is not None else "#C4D0D2"
    fill=f"conic-gradient({color} {score*3.6}deg,#E7ECEC 0deg)" if score is not None else "#E7ECEC"
    display="—" if score is None else str(score)
    label="Muestra insuficiente" if score is None else "Proporción favorable"
    st.markdown(f'<div class="reputation-ring" style="background:{fill}"><div style="color:{color}">{display}</div></div><div class="ring-label">{label}</div><div class="ring-caption">{evaluables} evaluables de {total} registros</div>',unsafe_allow_html=True)

def table(rows,cols=None):
    if not rows:
        st.info("No se encontraron registros disponibles para esta sección.")
        return
    df=pd.DataFrame(rows)
    if cols:df=df[[c for c in cols if c in df.columns]]
    cfg={c:st.column_config.LinkColumn(c,display_text="Abrir fuente") for c in ("Fuente","Enlace") if c in df.columns and df[c].astype(str).str.startswith(("https://","http://")).all()}
    if "Comentario" in df.columns:cfg["Comentario"]=st.column_config.TextColumn("Comentario",width="large")
    if "Titular" in df.columns:cfg["Titular"]=st.column_config.TextColumn("Titular",width="large")
    st.dataframe(df,hide_index=True,use_container_width=True,column_config=cfg)

st.title("Monitor de Reputación Digital")
st.caption("Dirección Comercial de Marca · Opiniones públicas y menciones externas")
st.write("Introduce un enlace público para revisar las opiniones que estén accesibles y buscar referencias informativas relacionadas.")
with st.form("search"):
    url=st.text_input("Enlace de la página",placeholder="https://liferpal.mx/")
    with st.expander("Opciones de búsqueda"):
        st.caption("Opcional. Si no se especifica la marca, se utilizará el nombre del sitio o el dominio. Solo se analizan páginas públicas.")
        brand=st.text_input("Nombre de marca para buscar noticias",placeholder="Liferpal",max_chars=120)
        days=st.selectbox("Periodo de noticias",[7,30,90],index=2,format_func=lambda x:f"Últimos {x} días")
        extra=st.text_area("Hasta 2 enlaces públicos adicionales de reseñas (uno por línea)",placeholder="https://ejemplo.com/opiniones",max_chars=4000)
    submitted=st.form_submit_button("Analizar reputación",type="primary",use_container_width=True)
if submitted:
    st.session_state.pop("reputation_result",None)
    try:
        with st.spinner("Consultando fuentes públicas y clasificando opiniones disponibles…"):
            result=analyze(url,days,brand,[u.strip() for u in extra.splitlines() if u.strip()])
        st.session_state["reputation_result"]=result
    except FetchError as e:st.warning(str(e))
    except Exception:
        st.error("No fue posible completar la consulta. Intenta con otro enlace público o inténtalo más tarde.")
result=st.session_state.get("reputation_result")
if result is None:
    st.info("No se necesita token para iniciar un análisis público. Facebook, Instagram, Google Maps y marketplaces requieren conexiones autorizadas para recuperar sus comentarios. El monitor no las simula.")
    st.stop()

m=metrics(result["reviews"])
st.divider()
left,right=st.columns([3,2])
with left:
    st.subheader(result["name"])
    st.caption(f'{result["url"]} · Analizado el {local_date(result).strftime("%d/%m/%Y %H:%M")} (Ciudad de México)')
with right:
    try:
        excel=build_excel(result)
        st.download_button("⬇ Descargar informe Excel",data=excel,file_name=file_name(result),mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",type="primary",use_container_width=True)
    except Exception:
        st.warning("No se pudo generar el archivo Excel en esta revisión.")
tabs=st.tabs(["Resumen","Comentarios y reseñas","Menciones en noticias","Fuentes consultadas"])
with tabs[0]:
    st.subheader("Percepción de las opiniones recuperadas")
    a,b=st.columns([1,2])
    with a:
        with st.container(border=True):
            gauge(m["score"],m["evaluable"],m["total"])
            st.caption("Índice de positivos entre opiniones evaluables. No estima la reputación de toda la marca.")
    with b:
        c,d=st.columns(2)
        c.metric("Opiniones encontradas",m["total"])
        d.metric("Cobertura de clasificación",f'{m["coverage"]}%' if m["coverage"] is not None else "N/D")
        c.metric("Positivas",m["count"]["Positivo"] if m["total"] else "N/D")
        d.metric("Negativas",m["count"]["Negativo"] if m["total"] else "N/D")
        c.metric("Consultas con intención de compra",m["queries"] if m["total"] else "N/D")
        d.metric("Señales a revisar",m["risk"] if m["total"] else "N/D")
    if m["total"]:
        palette={"Positivo":"#168467","Negativo":"#BB4B55","Neutral":"#D3A13F","Mixto":"#C98638","Consulta":"#38889E","Sin clasificar":"#C4D0D2"}
        chunks=[]; legends=[]
        for label,color in palette.items():
            n=m["count"][label]
            if n:chunks.append(f'<div title="{label}: {n}" style="width:{n/m["total"]*100:.5f}%;background:{color};height:15px"></div>')
            legends.append(f'<span style="white-space:nowrap"><span style="color:{color}">●</span> {label}: <b>{n}</b></span>')
        st.markdown('<div style="display:flex;overflow:hidden;border-radius:12px;margin:18px 0 8px">'+''.join(chunks)+'</div><div style="display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:#36545B">'+''.join(legends)+'</div>',unsafe_allow_html=True)
    else:
        st.warning("No se recuperaron opiniones individuales del enlace. Esto no implica una reputación mala ni ausencia de opiniones en Internet. Revisa las fuentes o introduce una página pública que muestre las reseñas.")
    if result["ratings"]:
        st.markdown("### Valoraciones publicadas en las páginas")
        st.caption("Datos globales declarados por cada página, no verificados de manera independiente. No se mezclan con las opiniones analizadas.")
        table(result["ratings"])
    st.markdown("### Presencia y temas comerciales")
    p,q=st.columns(2)
    with p:
        st.metric("Referencias en noticias",len(result["news"]) if result["news_status"].startswith("RSS de noticias") else "N/D")
        st.caption(result["news_status"])
    with q:
        consulted=sum(x["Estado"]=="Consultada" and x["Fuente"]!="Google News (RSS público)" for x in result["sources"])
        st.metric("Páginas públicas consultadas",consulted)
        st.caption("Incluye el enlace y hasta dos secciones relacionadas del mismo dominio, más enlaces adicionales opcionales.")
    if m["topics"]:
        st.bar_chart(pd.DataFrame(m["topics"].most_common(),columns=["Tema","Coincidencias"]).set_index("Tema"),horizontal=True,color="#39878D")
        st.caption("Una opinión puede mencionar varios temas. El conteo indica coincidencias de palabras, no calidad del producto.")
    if m["total"] and m["queries"]:st.markdown("**Oportunidad comercial:** revisar las consultas de compra y disponibilidad en la sección de comentarios.")
    if m["total"] and m["risk"]:st.warning("Revisa las señales de posible riesgo en su contexto. No confirman una incidencia.")
    st.caption("El periodo elegido corresponde a noticias. Las opiniones son las que expone cada página al momento de la consulta, incluidas las que no tienen fecha.")
with tabs[1]:
    st.subheader("Opiniones individuales")
    if result["reviews"]:
        labels=["Todas","Positivo","Negativo","Neutral","Mixto","Consulta","Sin clasificar"]
        chosen=st.selectbox("Clasificación",labels)
        query=st.text_input("Buscar palabra en comentarios")
        review_rows=[r for r in result["reviews"] if (chosen=="Todas" or r["Sentimiento"]==chosen) and (not query.strip() or query.casefold() in (r["Comentario"]+" "+r["Temas"]+" "+r["Objeto reseñado"]).casefold())]
        table(review_rows,["Comentario","Sentimiento","Valoración","Mínimo","Máximo","Objeto reseñado","Fecha publicada","Temas","Consulta comercial","Revisar alerta","Origen","Tipo","Fuente"])
        st.caption("Clasificación orientativa por palabras y valoración. «Sin clasificar» no significa neutral; las valoraciones sin texto también se identifican.")
    else:st.info("Sin reseñas o comentarios públicos individuales recuperados.")
with tabs[2]:
    st.subheader(f"Referencias de los últimos {result['days']} días")
    st.caption("Google News RSS · búsqueda de mejor esfuerzo, sin garantía de cobertura. Son titulares potencialmente relacionados; no opiniones verificadas.")
    st.write(result["news_status"])
    table(result["news"],["Titular","Medio","Fecha UTC","Tipo","Enlace"])
    query='"'+result["name"].replace('"',"")+'" opiniones'
    st.markdown(f"[Buscar otras referencias públicas de la marca](https://www.google.com/search?q={quote_plus(query)})")
with tabs[3]:
    st.subheader("Alcance y trazabilidad")
    table(result["sources"],["Fuente","Estado","Detalle"])
    st.markdown("**Cómo interpretar el reporte**")
    st.markdown("- No inicia sesión ni intenta eludir restricciones de acceso.\n- No recupera comentarios de plataformas que exigen autenticación.\n- Puede recuperar opiniones visibles mediante datos estructurados y bloques de comentarios que el servidor entrega como HTML.\n- Los datos cargados por JavaScript, reseñas en otras páginas y opiniones no indexadas pueden no estar disponibles.\n- La clasificación es orientativa; no es una encuesta representativa. El índice necesita al menos 10 opiniones evaluables y una cobertura de clasificación del 20%.")
