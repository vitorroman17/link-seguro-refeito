try:
    from . import logdb
except Exception:
    import logdb

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, AnyUrl
import os, re, ssl, socket, asyncio, json
import httpx
from urllib.parse import urlparse
from datetime import datetime, timezone
from dateutil import parser as dtparser
import tldextract
from dotenv import load_dotenv


# WHOIS como fallback para idade do domínio
try:
    import whois
except Exception:
    whois = None

APP_NAME = "link-seguro"
APP_VERSION = "1.2.0"
load_dotenv()
app = FastAPI(title="Link Seguro API")

origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS","*").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

class ReqBody(BaseModel):
    url: AnyUrl

IP_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")
def is_ip_host(h: str) -> bool:
    return bool(IP_RE.match(h))

def registrable_domain(host: str) -> str:
    try:
        ext = tldextract.extract(host)
        if ext.domain and ext.suffix:
            return f"{ext.domain}.{ext.suffix}"
        return host
    except Exception:
        return host

def analyze_url_flags(u: str):
    p = urlparse(u); host = p.hostname or ""
    apex = registrable_domain(host) if host else ""
    return {
        "is_https": (p.scheme.lower() == "https"),
        "has_ip": is_ip_host(host),
        "has_at": "@" in u,
        "is_puny": (host or "").startswith("xn--"),
        "host": host,
        "apex": apex,
        "tld": (apex.split(".")[-1] if "." in apex else "").lower(),
        "port": p.port or (443 if p.scheme.lower()=="https" else 80)
    }

# -------- HTTP request (pega status, headers e html para conteúdo misto) -----
async def fetch_http(u: str):
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=12.0, headers={"User-Agent":"LinkSeguro/1.2"}) as c:
            r = await c.get(u)
        text = None
        ct = (r.headers.get("content-type") or "").lower()
        if "text/html" in ct or "application/xhtml" in ct:
            # limita para não pesar
            text = r.text[:200_000]
        return {
            "status": r.status_code,
            "headers": dict(r.headers),
            "final_url": str(r.url),
            "content_type": r.headers.get("content-type"),
            "html_snippet": text,
        }, None
    except httpx.HTTPError as e:
        return None, f"httpx_error:{type(e).__name__}"

# -------- TLS/certificado (dias para expirar, emissor, versão TLS) -----------
async def tls_details(host: str, port: int = 443):
    try:
        ctx = ssl.create_default_context()
        # não verifica hostname aqui; já deixamos httpx validar no fetch_http
        with socket.create_connection((host, port), timeout=8) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                cert = ssock.getpeercert()
                # versão do TLS
                try:
                    ver = ssock.version() or ""
                except Exception:
                    ver = ""
        # validade do certificado
        not_after = cert.get("notAfter")
        issuer = ", ".join("=".join(x) for x in cert.get("issuer", [("CN","?")]))
        days_left = None
        if not_after:
            exp = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
            days_left = (exp - datetime.now(timezone.utc)).days
        return {
            "valid": True,
            "issuer": issuer or None,
            "tls_version": ver.replace("TLSv","TLS "),
            "days_left": days_left,
            "source": "TLS handshake"
        }
    except Exception as e:
        return {"valid": False, "error": str(e), "source": "TLS handshake"}

# -------- RDAP/WHOIS idade ----------------------------------------------------
async def rdap_age_days(host: str):
    try:
        url = f"https://rdap.org/domain/{host}"
        async with httpx.AsyncClient(timeout=12.0) as c:
            r = await c.get(url)
        if r.status_code != 200:
            return None
        data = r.json()
        created = None
        for ev in data.get("events", []):
            if ev.get("eventAction") in ("registration", "creation"):
                created = ev.get("eventDate"); break
        if not created:
            return None
        dt = dtparser.parse(created)
        return max((datetime.now(timezone.utc) - dt).days, 0)
    except Exception:
        return None

async def whois_age_days(host: str):
    if not whois:
        return None
    try:
        data = await asyncio.to_thread(whois.whois, host)
        created = getattr(data, "creation_date", None)
        if isinstance(created, list):
            created = min([d for d in created if d]) if created else None
        if not created:
            return None
        if getattr(created, "tzinfo", None) is None:
            created = created.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - created).days
    except Exception:
        return None

# -------- DNSSEC (via Cloudflare DoH) ----------------------------------------
async def dnssec_status(apex: str):
    try:
        # DS record presente => domínio assinado; não validamos cadeia inteira (escopo dev).
        url = f"https://cloudflare-dns.com/dns-query?name={apex}&type=DS"
        async with httpx.AsyncClient(timeout=8.0, headers={"accept":"application/dns-json","user-agent":"LinkSeguro/1.2"}) as c:
            r = await c.get(url)
        if r.status_code != 200:
            return {"ok": None, "source": "Cloudflare DoH"}
        data = r.json()
        has_ds = bool(data.get("Answer"))
        return {"ok": True if has_ds else False, "source": "Cloudflare DoH"}
    except Exception:
        return {"ok": None, "source": "Cloudflare DoH"}

# -------- Conteúdo misto ------------------------------------------------------
def scan_mixed_content(html: str|None):
    if not html:
        return {"count": 0, "samples": [], "source": "HTML scan"}
    import re
    # pega http:// em src/href (bem simples; suficiente pro seu caso)
    urls = re.findall(r'''(?:src|href)\s*=\s*['"]http://[^'"]+''', html, flags=re.I)
    samples = [u.split("=",1)[1].strip(' "\'') for u in urls[:5]]
    return {"count": len(urls), "samples": samples, "source": "HTML scan"}

# -------- Decisão simples (sem reputação externa) ----------------------------
def score_and_decide(flags, http_info, tls_info, rdap_days):
    """
      +2  HTTPS com TLS válido
      -4  HTTPS com TLS inválido
      -3  Sem HTTPS
      +1  HTTP respondeu (2xx-3xx)
      -1  Erro de rede
      +1  Domínio >= 1 ano
      -2  Domínio <= 90 dias
    """
    score = 0

    if flags["is_https"]:
        if tls_info and tls_info.get("valid"): score += 2
        else: score -= 4
    else:
        score -= 3

    if rdap_days is not None:
        if rdap_days >= 365: score += 1
        elif rdap_days <= 90: score -= 2

    if http_info is not None:
        st = http_info.get("status", 0)
        if st >= 200 and st < 400: score += 1
        elif st == 0: score -= 1

    decision = "suspicious"
    if score >= 2: decision = "safe"
    elif score <= -3: decision = "risky"

    essentials = [http_info is not None, tls_info is not None, rdap_days is not None]
    if sum(1 for x in essentials if x) < 2:
        decision = "unknown"

    return decision, score

# --------------------------- endpoints ---------------------------------------
@app.get("/healthz")
def healthz():
    return {"status": "ok", "app": APP_NAME, "version": APP_VERSION}

@app.post("/validar_link")
async def validar_link(req: ReqBody, request: Request):
    url = str(req.url).strip()
    f = analyze_url_flags(url)

    http_info, net_error = await fetch_http(url)

    tls_info = None
    if f["is_https"] and f["host"]:
        tls_info = await tls_details(f["host"], f["port"])

    # idade do domínio (não aplica para IP)
    rdap_days, age_source = None, None
    if f["apex"] and not is_ip_host(f["apex"]):
        rdap_days = await rdap_age_days(f["apex"])
        age_source = "RDAP.org"
        if rdap_days is None:
            rdap_days = await whois_age_days(f["apex"])
            age_source = "WHOIS" if rdap_days is not None else None

    # HSTS & security headers
    headers = (http_info or {}).get("headers") or {}
    hsts_raw = headers.get("Strict-Transport-Security")
    hsts = bool(hsts_raw)
    hsts_preload = bool(hsts_raw and "preload" in hsts_raw.lower())
    sec_headers = {
        "csp": bool(headers.get("Content-Security-Policy")),
        "xcto": bool(headers.get("X-Content-Type-Options")),
        "refpol": bool(headers.get("Referrer-Policy")),
        "xfo": bool(headers.get("X-Frame-Options")),
        "permspol": bool(headers.get("Permissions-Policy")),
        "source": "HTTP headers"
    }

    # DNSSEC
    dnssec = await dnssec_status(f["apex"]) if f["apex"] else {"ok": None, "source": "Cloudflare DoH"}

    # Mixed content
    mixed = scan_mixed_content((http_info or {}).get("html_snippet"))

    decision, score = score_and_decide(f, http_info, tls_info, rdap_days)

    payload = {
        "decision": decision,
        "score": score,
        "http": {"status": (http_info or {}).get("status", 0)},
        "extra": {
            "url_info": {"input": url, "final": (http_info or {}).get("final_url") or url, "source": "Entrada do usuário"},
            "tls": tls_info or {"valid": False, "source": "TLS handshake"},
            "rdap": ({"created_days": rdap_days, "source": age_source} if rdap_days is not None else {"source": age_source or "RDAP.org"}),
            "hsts": {"active": hsts, "preload": hsts_preload, "source": "HTTP headers"},
            "headers": sec_headers,
            "dnssec": dnssec,
            "mixed": mixed,
            "net_error": net_error,
            "apex": f["apex"],
        },
    }
    try:
        logdb.write_log(request, url, decision, score, details=payload)
    except Exception as _e:
        print("logdb error:", _e)
    return payload

@app.on_event('startup')
async def __linkseguro_init_db():
    logdb.init_db()





