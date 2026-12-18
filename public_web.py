"""Consulta acotada de URL públicas, sin autenticación, cookies ni proxies."""
from __future__ import annotations
import http.client
import ipaddress
import re
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
from urllib.robotparser import RobotFileParser

AGENT = "MonitorReputacionDigital/1.0"
MAX_BYTES = 2_500_000
RESTRICTED = {
    "facebook.com": "Facebook: requiere una integración autorizada de Meta para recuperar comentarios.",
    "fb.com": "Facebook: requiere una integración autorizada de Meta.",
    "fb.watch": "Facebook: requiere una integración autorizada de Meta.",
    "instagram.com": "Instagram: requiere una integración autorizada de Meta para recuperar comentarios.",
    "tiktok.com": "TikTok: consulta de comentarios no implementada; requiere acceso autorizado.",
    "amazon.com": "Amazon: consulta de reseñas no implementada; requiere una fuente autorizada.",
    "amazon.com.mx": "Amazon: consulta de reseñas no implementada; requiere una fuente autorizada.",
    "mercadolibre.com.mx": "Mercado Libre: requiere una integración autorizada para recolectar opiniones.",
    "mercadolibre.com": "Mercado Libre: requiere una integración autorizada para recolectar opiniones.",
    "walmart.com.mx": "Walmart: requiere una fuente autorizada de reseñas.",
    "walmart.com": "Walmart: requiere una fuente autorizada de reseñas.",
    "costco.com.mx": "Costco: requiere una fuente autorizada de reseñas.",
    "costco.com": "Costco: requiere una fuente autorizada de reseñas.",
    "liverpool.com.mx": "Liverpool: requiere una fuente autorizada de reseñas.",
    "maps.app.goo.gl": "Google Maps: conecta una API autorizada de Google para consultar reseñas.",
    "goo.gl": "Enlace abreviado: utiliza la URL pública final; para Maps se requiere una API.",
}
class FetchError(Exception):
    pass

def hostname(url):
    return (urlsplit(url).hostname or "").lower().rstrip(".")

def restriction(url):
    p = urlsplit(url)
    h = hostname(url)
    for domain, message in RESTRICTED.items():
        if h == domain or h.endswith("." + domain):
            return message
    if h.startswith("maps.google.") or (h.startswith(("google.","www.google.")) and p.path.startswith("/maps")):
        return "Google Maps: conecta una API autorizada de Google para consultar reseñas."
    if re.match(r"(?:.*\.)?amazon\.[a-z.]+$",h):
        return "Amazon: se requiere una fuente autorizada de reseñas."
    return ""

def normalize_url(raw):
    raw = str(raw or "").strip()
    if not raw or len(raw)>2048 or any(ord(c)<32 or ord(c)==127 for c in raw) or "\\" in raw:
        raise FetchError("Introduce una URL pública válida (https://...).")
    if "://" not in raw:
        raw = "https://" + raw
    try:
        p = urlsplit(raw)
        h = (p.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        port = p.port
    except (ValueError, UnicodeError):
        raise FetchError("La dirección no tiene un dominio válido.") from None
    if p.scheme not in ("https","http") or not h or p.username is not None or p.password is not None:
        raise FetchError("Solo se aceptan enlaces web HTTP/HTTPS sin credenciales.")
    if port is not None and port != (443 if p.scheme=="https" else 80):
        raise FetchError("Solo se permiten los puertos web habituales.")
    try:
        ipaddress.ip_address(h)
    except ValueError:
        pass
    else:
        raise FetchError("Usa un dominio público, no una dirección IP.")
    if "." not in h or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",x) for x in h.split(".")) or h.endswith((".local",".internal",".localhost",".onion",".test",".invalid",".arpa")):
        raise FetchError("Solo se permiten dominios públicos.")
    # Eliminar parámetros de seguimiento. Rechazar credenciales en la URL.
    try:
        params = parse_qsl(p.query, keep_blank_values=True, max_num_fields=100)
    except ValueError:
        raise FetchError("Demasiados parámetros en la URL.") from None
    if any(re.search(r"(?i)(^|[_-])(token|password|secret|signature|credential|api[_-]?key|auth|session)([_-]|$)",k) or k.lower().startswith("x-amz-") for k,_ in params):
        raise FetchError("Utiliza un enlace público sin tokens ni credenciales.")
    params = [(k,v) for k,v in params if not k.lower().startswith("utm_") and k.lower() not in ("fbclid","gclid")]
    return urlunsplit((p.scheme,h,quote(p.path or "/",safe="/%:@!$&'()*+,;=-._~"),urlencode(params), ""))

def resolve_public(host, port):
    try:
        # Todas las respuestas deben ser públicas. La conexión va a una IP
        # validada, no se vuelve a resolver el dominio al abrir el socket.
        addresses = list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)))
    except OSError:
        raise FetchError("No se pudo resolver el dominio.") from None
    if not addresses:
        raise FetchError("No se encontró una dirección pública.")
    for addr in addresses:
        try: ip = ipaddress.ip_address(addr)
        except ValueError: raise FetchError("Dirección de red inválida.") from None
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
            or getattr(ip,"ipv4_mapped",None) is not None or getattr(ip,"sixtofour",None) is not None
            or getattr(ip,"teredo",None) is not None or ip in ipaddress.ip_network("64:ff9b::/96")):
            raise FetchError("La red de destino no es pública o no está permitida.")
    return addresses

class PinnedHTTP(http.client.HTTPConnection):
    def __init__(self,host,port,ip,secure,timeout):
        super().__init__(host,port,timeout=timeout)
        self.ip, self.secure = ip, secure
    def connect(self):
        self.sock = socket.create_connection((self.ip,self.port),self.timeout)
        if self.secure:
            self.sock = ssl.create_default_context().wrap_socket(self.sock, server_hostname=self.host)

@dataclass
class Response:
    url: str
    status: int
    content_type: str
    body: bytes
    location: str = ""

class PublicFetcher:
    def __init__(self, max_requests=18, max_seconds=36):
        self.max_requests=max_requests
        self.deadline=time.monotonic()+max_seconds
        self.requests=0
        self.robots={}
        self.last_request={}

    def one(self,url,limit=MAX_BYTES):
        url = normalize_url(url)
        blocked=restriction(url)
        if blocked: raise FetchError(blocked)
        if self.requests>=self.max_requests or time.monotonic()>=self.deadline:
            raise FetchError("Se alcanzó el límite de consulta de esta revisión.")
        p=urlsplit(url); port=443 if p.scheme=="https" else 80
        ips=resolve_public(p.hostname,port)
        self.requests+=1
        last=self.last_request.get(p.hostname,0)
        delay=max(0,0.6-(time.monotonic()-last))
        if delay: time.sleep(delay)
        self.last_request[p.hostname]=time.monotonic()
        target=p.path or "/"
        if p.query: target+="?"+p.query
        conn=None
        try:
            # Intentar direcciones IPv4 primero; solo una conexión por consulta.
            ip=sorted(ips,key=lambda x:":" in x)[0]
            conn=PinnedHTTP(p.hostname,port,ip,p.scheme=="https",max(0.1,min(6,self.deadline-time.monotonic())))
            conn.request("GET",target,headers={"User-Agent":AGENT,"Accept":"text/html, application/xhtml+xml, application/rss+xml, application/atom+xml, text/xml, text/plain;q=0.8","Accept-Encoding":"identity","Connection":"close"})
            r=conn.getresponse()
            ctype=r.getheader("Content-Type","").split(";")[0].strip().lower()
            loc=r.getheader("Location","")
            if r.status in (301,302,303,307,308) or r.status!=200:
                return Response(url,r.status,ctype,b"",loc)
            if r.getheader("Content-Encoding","identity").lower() not in ("","identity"):
                raise FetchError("El servidor devolvió contenido comprimido no compatible.")
            raw=bytearray()
            while True:
                if time.monotonic()>=self.deadline: raise FetchError("Se agotó el tiempo de consulta.")
                chunk=r.read1(min(65536,limit+1-len(raw)))
                if not chunk: break
                raw.extend(chunk)
                if len(raw)>limit: raise FetchError("La respuesta supera el tamaño permitido.")
            return Response(url,r.status,ctype,bytes(raw),loc)
        except (OSError, http.client.HTTPException, ssl.SSLError):
            raise FetchError("El sitio no respondió, agotó el tiempo o rechazó la conexión segura.") from None
        finally:
            if conn is not None: conn.close()

    def check_robots(self,url):
        p=urlsplit(url); origin=f"{p.scheme}://{p.netloc}"
        if origin not in self.robots:
            robot_url=origin+"/robots.txt"
            robot=RobotFileParser(robot_url)
            try:
                r=self.one(robot_url,256_000)
                # Permitir redirecciones solo verificadas de robots.txt en el mismo dominio.
                for _ in range(2):
                    if r.status not in (301,302,303,307,308) or not r.location: break
                    nxt=normalize_url(urljoin(r.url,r.location))
                    if hostname(nxt)!=hostname(robot_url): raise FetchError("No se pudo verificar robots.txt.")
                    r=self.one(nxt,256_000)
                if r.status in (404,410):
                    robot.parse([])
                elif r.status==200:
                    if b"<html" in r.body[:512].lower(): raise FetchError("No se pudo verificar robots.txt.")
                    robot.parse(r.body.decode("utf-8",errors="replace").splitlines())
                else:
                    raise FetchError("No fue posible verificar el permiso de consulta de robots.txt.")
            except FetchError:
                self.robots[origin]=None
            else: self.robots[origin]=robot
        robot=self.robots[origin]
        if robot is None or not robot.can_fetch(AGENT,url):
            raise FetchError("Consulta no permitida o robots.txt no verificable; no se intentó eludir la restricción.")
        delay=robot.crawl_delay(AGENT) or 0
        remaining=delay-(time.monotonic()-self.last_request.get(p.hostname,0))
        if remaining>0:
            if remaining>5 or time.monotonic()+remaining>self.deadline:
                raise FetchError("El retraso de consulta solicitado por el sitio supera el límite.")
            time.sleep(remaining)

    def fetch(self,url,html_only=True,check_robots=True):
        current=normalize_url(url)
        original_host=hostname(current)
        for _ in range(4):
            if not check_robots and hostname(current)!=original_host:
                raise FetchError("El servicio RSS redirigió a otro dominio.")
            blocked=restriction(current)
            if blocked: raise FetchError(blocked)
            if check_robots: self.check_robots(current)
            r=self.one(current)
            if r.status in (301,302,303,307,308) and r.location:
                nxt=normalize_url(urljoin(current,r.location))
                if urlsplit(current).scheme=="https" and urlsplit(nxt).scheme=="http":
                    raise FetchError("No se sigue una redirección de HTTPS a HTTP.")
                current=nxt
                continue
            if r.status!=200: raise FetchError(f"El sitio devolvió HTTP {r.status}.")
            if html_only and r.content_type not in ("text/html","application/xhtml+xml"):
                raise FetchError("El enlace no devolvió una página HTML pública.")
            return r
        raise FetchError("Demasiadas redirecciones.")
