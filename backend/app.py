from fastapi import FastAPI
from pydantic import BaseModel, AnyUrl
import os, re, asyncio
import httpx
from urllib.parse import urlparse
from datetime import datetime, timezone
from dateutil import parser as dtparser
import tldextract

# fallback WHOIS
try:
    import whois
except Exception:
    whois = None

APP_NAME = "link-seguro"
APP_VERSION = "1.0.0"
app = FastAPI(title="Link Seguro API")

class ReqBody(BaseModel):
    url: AnyUrl

# --------------------------- utilidades --------------------------------------
IP_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")
def is_ip_host(h: str) -> bool:
    return bool(IP_RE.match(h))

def registrable_domain(host: str) -> str:
    """
    Converte 'www.youtube.com' -> 'youtube.com' usando a Public Suffix List.
    Se não conseguir, devolve o host original.
    """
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
    }

# --------------------------- coletas -----------------------------------------
async def fetch_http(u: str):
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=12.0) as c:
            r = await c.get(u)
        return {"status": r.status_code}, None
    except httpx.HTTPError as e:
        return None, f"httpx_error:{type(e).__name__}"

async def check_tls_valid(u: str):
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=12.0) as c:
            await c.get(u)  # httpx valida TLS por padrão
        return {"valid": True}, None
    except httpx.HTTPError as e:
        return {"valid": False}, f"tls_error:{type(e).__name__}"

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
                created = ev.get("eventDate")
                break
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

async def otx_reputation(host: str):
    api_key = os.getenv("OTX_KEY") or os.getenv("OTX_API_KEY")
    if not api_key:
        return {"used": False, "hits": 0}
    try:
        headers = {"X-OTX-API-KEY": api_key}
        url = f"https://otx.alienvault.com/api/v1/indicators/domain/{host}/general"
        async with httpx.AsyncClient(timeout=12.0, headers=headers) as c:
            r = await c.get(url)
        if r.status_code != 200:
            return {"used": True, "hits": 0}
        data = r.json()
        hits = len(data.get("pulse_info", {}).get("pulses", []))
        return {"used": True, "hits": hits}
    except Exception:
        return {"used": True, "hits": 0}

# --------------------------- decisão -----------------------------------------
def score_and_decide(flags, http_info, tls_info, rdap_days, otx, net_error):
    score = 0
    # HTTPS / TLS
    if flags["is_https"]:
        if tls_info and tls_info.get("valid"): score += 2
        else: score -= 4
    else:
        score -= 3
    # idade domínio
    if rdap_days is not None:
        if rdap_days >= 365: score += 1
        elif rdap_days <= 90: score -= 2
    # reputação
    if otx.get("used"):
        if otx.get("hits", 0) > 0: score -= 5
    # HTTP / rede
    if net_error: score -= 2
    elif http_info and isinstance(http_info.get("status"), int):
        st = http_info["status"]
        if 200 <= st < 400: score += 1
        elif st >= 500: score -= 2
    # anatomia URL
    if flags["has_ip"] or flags["has_at"] or flags["is_puny"] or flags["tld"] in {"top","xyz","gq","cf","tk","link","biz","work","click"}:
        score -= 3

    # veredito
    if otx.get("used") and otx.get("hits", 0) > 0:
        decision = "risky"
    elif flags["is_https"] and tls_info and not tls_info.get("valid"):
        decision = "risky"
    else:
        decision = "safe" if score >= 3 else ("risky" if score <= -3 else "suspicious")

    # se faltam evidências
    essentials = [http_info is not None or net_error, tls_info is not None, rdap_days is not None]
    if sum(1 for x in essentials if x) < 2:
        decision = "unknown"
    return decision, score

# --------------------------- endpoints ---------------------------------------
@app.get("/healthz")
def healthz():
    return {"status": "ok", "app": APP_NAME, "version": APP_VERSION}

@app.post("/validar_link")
async def validar_link(req: ReqBody):
    url = str(req.url).strip()
    flags = analyze_url_flags(url)

    http_info, net_error = await fetch_http(url)

    tls_info = None
    if flags["is_https"]:
        tls_info, tls_err = await check_tls_valid(url)
        if tls_err and not net_error:
            net_error = tls_err

    rdap_days = None
    apex = flags["apex"]
    if apex and not is_ip_host(apex):
        rdap_days = await rdap_age_days(apex)
        if rdap_days is None:
            rdap_days = await whois_age_days(apex)

    otx = await otx_reputation(apex) if apex else {"used": False, "hits": 0}

    decision, score = score_and_decide(flags, http_info, tls_info, rdap_days, otx, net_error)

    return {
        "decision": decision,
        "score": score,
        "http": http_info or {},
        "extra": {
            "tls": tls_info or {},
            "rdap": ({"created_days": rdap_days} if rdap_days is not None else {}),
            "otx": otx,
            "net_error": net_error,
            "apex": apex,
        },
    }
