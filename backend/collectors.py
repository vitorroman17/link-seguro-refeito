from __future__ import annotations
import re, ssl, socket, json, asyncio, math, time
from typing import Dict, Any, Optional, Tuple, List
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx
from cryptography import x509
from cryptography.hazmat.backends import default_backend

# ===== Utils =====

HTTP_TIMEOUT = 8.0
UA = "LinkSeguro/1.0 (+https://vitorroman.com.br)"

def now_utc() -> datetime:
    return datetime.now(timezone.utc)

def clamp(v, lo, hi):
    return max(lo, min(v, hi))

def safe_get(d: dict, *path, default=None):
    cur = d
    for p in path:
        if not isinstance(cur, dict) or p not in cur:
            return default
        cur = cur[p]
    return cur

def registered_domain(host: str) -> str:
    """
    Extrai o domínio registrável (ex.: www.youtube.com -> youtube.com).
    Sem dependências externas. Não perfeito, mas funciona bem na prática.
    """
    h = (host or "").lower().strip(".")
    if not h or h in ("localhost", "127.0.0.1"):
        return h
    parts = h.split(".")
    if len(parts) <= 2:
        return h
    # heurística: mantém os 2 últimos labels; ex.: something.co.uk -> co.uk (opcional:
    # você pode ampliar com uma PSL embarcada se quiser mais precisão)
    return ".".join(parts[-2:])

def parse_url(u: str) -> Tuple[str, str]:
    """
    Retorna (url_normalizada, host) seguindo redirects depois.
    O fetch final é feito em fetch_final().
    """
    try:
        parsed = urlparse(u)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError("invalid")
        return (u, parsed.hostname or "")
    except Exception:
        return (u, "")

# ===== HTTP (segue redirects e captura headers finais) =====

async def fetch_final(url: str) -> Dict[str, Any]:
    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml",
        "Range": "bytes=0-0",  # baixa 1 byte, mas já pega os headers finais
    }
    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=HTTP_TIMEOUT,
        headers=headers
    ) as cli:
        r = await cli.get(url)
        return {
            "final_url": str(r.url),
            "status": r.status_code,
            "headers": {k.lower(): v for k, v in r.headers.items()},
            "source": "HTTP GET (final, follow_redirects)"
        }

# ===== TLS (SNI) + fallback =====

def _parse_cert(der: bytes, host: str) -> Dict[str, Any]:
    cert = x509.load_der_x509_certificate(der, default_backend())
    now = now_utc()
    valid_dates = cert.not_valid_before <= now <= cert.not_valid_after

    names: List[str] = []
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        names.extend([n.value.lower() for n in san.get_values_for_type(x509.DNSName)])
    except Exception:
        pass
    if not names:
        from cryptography.x509.oid import NameOID
        cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
        names = [cn.lower()]

    import fnmatch
    ok_name = any(fnmatch.fnmatch(host.lower(), pat.replace("*.", "*.")) for pat in names)

    days_left = (cert.not_valid_after - now).days
    return {
        "valid": bool(valid_dates and ok_name),
        "days_left": days_left,
        "issuer": cert.issuer.rfc4514_string(),
        "tls_version": "TLS",
    }

def check_tls_direct(host: str, port: int = 443) -> Tuple[Optional[Dict[str, Any]], str]:
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=HTTP_TIMEOUT) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                der = ssock.getpeercert(binary_form=True)
        return (_parse_cert(der, host), "TLS handshake (SNI)")
    except Exception:
        return (None, "TLS handshake (SNI)")

def check_tls_get_server_certificate(host: str, port: int = 443) -> Tuple[Optional[Dict[str, Any]], str]:
    try:
        pem = ssl.get_server_certificate((host, port))  # sem SNI, pode falhar em alguns hosts
        cert = ssl.PEM_cert_to_DER_cert(pem)
        return (_parse_cert(cert, host), "ssl.get_server_certificate")
    except Exception:
        return (None, "ssl.get_server_certificate")

def tls_multi(host: str) -> Dict[str, Any]:
    for fn in (check_tls_direct, check_tls_get_server_certificate):
        data, source = fn(host)
        if data:
            data["source"] = source
            return data
    return {"valid": None, "source": "TLS: nenhuma fonte", "days_left": None}

# ===== HSTS + security headers (dos headers finais) =====

def parse_security_headers(headers: Dict[str, str]) -> Dict[str, Any]:
    hl = {k.lower(): v for k, v in (headers or {}).items()}
    hsts_v = hl.get("strict-transport-security", "")
    return {
        "hsts": {
            "active": bool("strict-transport-security" in hl),
            "preload": "preload" in hsts_v.lower(),
            "source": "HTTP headers (final)"
        },
        "headers": {
            "csp": bool("content-security-policy" in hl or "content-security-policy-report-only" in hl),
            "xcto": hl.get("x-content-type-options", "").lower() == "nosniff",
            "refpol": "referrer-policy" in hl,
            "xfo": "x-frame-options" in hl,
            "permspol": "permissions-policy" in hl,
            "source": "HTTP headers (final)"
        }
    }

# ===== DNSSEC (DS) – duas fontes DoH =====

async def doh_cloudflare_ds(domain: str) -> Tuple[Optional[bool], str]:
    url = f"https://cloudflare-dns.com/dns-query?name={domain}&type=DS"
    headers = {"accept": "application/dns-json", "user-agent": UA}
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as cli:
        r = await cli.get(url, headers=headers)
        j = r.json()
    ok = bool(j.get("Answer"))
    return (ok, "DoH: Cloudflare (DS)")

async def doh_google_ds(domain: str) -> Tuple[Optional[bool], str]:
    url = f"https://dns.google/resolve?name={domain}&type=DS"
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as cli:
        j = (await cli.get(url)).json()
    ok = bool(j.get("Answer"))
    return (ok, "DoH: Google (DS)")

async def dnssec_multi(domain: str) -> Dict[str, Any]:
    for fn in (doh_cloudflare_ds, doh_google_ds):
        try:
            ok, src = await fn(domain)
            return {"ok": ok, "source": src}
        except Exception:
            continue
    return {"ok": None, "source": "DNSSEC: nenhuma fonte"}

# ===== RDAP / Idade do domínio – IANA bootstrap + rdap.org =====

_IANA_BOOTSTRAP_CACHE: Optional[Dict[str, Any]] = None

async def iana_bootstrap() -> Dict[str, Any]:
    global _IANA_BOOTSTRAP_CACHE
    if _IANA_BOOTSTRAP_CACHE:
        return _IANA_BOOTSTRAP_CACHE
    url = "https://data.iana.org/rdap/dns.json"
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as cli:
        j = (await cli.get(url)).json()
    _IANA_BOOTSTRAP_CACHE = j
    return j

async def rdap_via_iana(domain: str) -> Tuple[Optional[int], str]:
    tld = domain.rsplit(".", 1)[-1]
    try:
        boot = await iana_bootstrap()
        servers: List[str] = safe_get(boot, "services", default=[])
        # services é uma lista de [[tlds...], [urls...]]
        rdap_urls: List[str] = []
        for item in servers:
            tlds = item[0]; urls = item[1]
            if tld in tlds:
                rdap_urls = urls
                break
        if not rdap_urls:
            raise ValueError("no rdap server for tld")
        url = rdap_urls[0].rstrip("/") + "/domain/" + domain
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as cli:
            j = (await cli.get(url)).json()
        created = None
        for ev in j.get("events", []):
            if ev.get("eventAction") in ("registration", "registered", "create"):
                created = ev.get("eventDate"); break
        if not created:
            return (None, f"RDAP (IANA→{urlparse(url).netloc})")
        d0 = datetime.fromisoformat(created.replace("Z","+00:00"))
        days = (now_utc() - d0).days
        return (days, f"RDAP (IANA→{urlparse(url).netloc})")
    except Exception:
        return (None, "RDAP (IANA bootstrap)")

async def rdap_org(domain: str) -> Tuple[Optional[int], str]:
    try:
        url = f"https://rdap.org/domain/{domain}"
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as cli:
            j = (await cli.get(url)).json()
        created = None
        for ev in j.get("events", []):
            if ev.get("eventAction") in ("registration", "registered", "create"):
                created = ev.get("eventDate"); break
        if not created:
            return (None, "RDAP.org")
        d0 = datetime.fromisoformat(created.replace("Z","+00:00"))
        days = (now_utc() - d0).days
        return (days, "RDAP.org")
    except Exception:
        return (None, "RDAP.org")

async def rdap_age_multi(host: str) -> Dict[str, Any]:
    dom = registered_domain(host)
    for fn in (rdap_via_iana, rdap_org):
        days, src = await fn(dom)
        if isinstance(days, int):
            return {"created_days": days, "source": src}
    return {"created_days": None, "source": "RDAP: nenhuma fonte"}

# ===== Conteúdo misto (scan leve do HTML) =====

async def mixed_content_scan(final_url: str, headers: Dict[str, str]) -> Dict[str, Any]:
    try:
        parsed = urlparse(final_url)
        if parsed.scheme.lower() != "https":
            return {"count": 0, "source": "HTML scan (skip: non-https)"}
        # baixa até 512 KB
        hdrs = {"User-Agent": UA, "Accept": "text/html", "Range": "bytes=0-524287"}
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True, headers=hdrs) as cli:
            r = await cli.get(final_url)
            html = r.text or ""
        # procura http:// em atributos comuns
        hits = re.findall(r'''(?:src|href|data-src)\s*=\s*["']http://''', html, flags=re.I)
        return {"count": len(hits), "source": "HTML scan"}
    except Exception:
        return {"count": None, "source": "HTML scan"}

# ===== Reputação (opcional, se tiver chaves) =====

async def rep_otx(domain: str, key: Optional[str]) -> Tuple[Optional[str], str]:
    if not key: return (None, "OTX (disabled)")
    try:
        url = f"https://otx.alienvault.com/api/v1/indicators/domain/{domain}/general"
        headers = {"X-OTX-API-KEY": key, "User-Agent": UA}
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as cli:
            j = (await cli.get(url, headers=headers)).json()
        # Sinal simples: se aparece em pulses/indicators
        pulses = j.get("pulse_info", {}).get("count", 0)
        return ("listed" if pulses else "clean", "OTX")
    except Exception:
        return (None, "OTX")

async def rep_urlhaus(domain: str) -> Tuple[Optional[str], str]:
    try:
        # URLHaus domain search (resposta simples; aqui só inferimos presença)
        url = f"https://urlhaus.abuse.ch/api/host/{domain}/"
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as cli:
            r = await cli.post(url, data={"host": domain})
            j = r.json()
        status = j.get("query_status")
        return ("listed" if status == "ok" else "clean", "URLHaus")
    except Exception:
        return (None, "URLHaus")

async def reputation_multi(domain: str, otx_key: Optional[str]) -> Dict[str, Any]:
    votes: List[str] = []
    sources: List[str] = []
    for fn in (lambda d: rep_otx(d, otx_key), rep_urlhaus):
        try:
            status, src = await fn(domain)
            sources.append(src)
            if status:
                votes.append(status)
        except Exception:
            continue
    verdict = None
    if votes:
        # se qualquer fonte disser "listed" marcamos como "listed"
        verdict = "listed" if "listed" in votes else "clean"
    return {"status": verdict, "source": ", ".join(sources) if sources else "reputation: nenhuma fonte"}

# ===== Orquestrador =====

async def collect_all(input_url: str, otx_key: Optional[str] = None) -> Dict[str, Any]:
    norm, host = parse_url(input_url)
    if not host:
        raise ValueError("URL inválida")

    # HTTP final (segue redirects) — base para headers/HSTS/Status
    http_info = await fetch_final(norm)
    final_url = http_info["final_url"]
    final_host = urlparse(final_url).hostname or host

    # TLS (sempre no host final)
    tls = tls_multi(final_host)

    # Headers/HSTS
    sec = parse_security_headers(http_info["headers"])

    # DNSSEC
    dns = await dnssec_multi(registered_domain(final_host))

    # RDAP Age
    rd = await rdap_age_multi(final_host)

    # Mixed content
    mixed = await mixed_content_scan(final_url, http_info["headers"])

    # Reputation (opcional)
    rep = await reputation_multi(registered_domain(final_host), otx_key)

    # Local URL checks
    local_flags = {
        "hasIP": bool(re.match(r"^(?:\d{1,3}\.){3}\d{1,3}$", final_host or "")),
        "hasAt": "@" in final_url,
        "isPuny": (final_host or "").startswith("xn--"),
    }

    return {
        "url_info": {"input": input_url, "final": final_url, "source": "Entrada do usuário"},
        "http": {"status": http_info["status"], "source": http_info["source"]},
        "tls": tls,
        "hsts": sec["hsts"],
        "headers": sec["headers"],
        "dnssec": dns,
        "rdap": rd,
        "mixed": mixed,
        "reputation": rep,
        "local": {"tld": registered_domain(final_host).split(".")[-1] if final_host else "", **local_flags},
    }

def decide(payload: Dict[str, Any]) -> str:
    tls_ok  = bool(payload["tls"].get("valid"))
    http_ok = 200 <= int(payload["http"].get("status") or 0) < 400
    age     = payload.get("rdap", {}).get("created_days")
    age_new = isinstance(age, int) and age <= 90
    flags   = payload.get("local", {})
    url_bad = bool(flags.get("hasIP") or flags.get("hasAt"))
    rep_bad = (payload.get("reputation", {}).get("status") == "listed")

    # Regra anti-falso-positivo:
    # Só "risky" se um crítico REAL falhar e houver outro sinal forte
    if (not tls_ok or not http_ok or url_bad or rep_bad) and (age_new or rep_bad or url_bad):
        return "risky"

    # Se faltou evidência (ex.: RDAP None) mas HTTPS/HTTP ok -> "suspicious"
    if (age is None) or (not tls_ok and http_ok):
        return "suspicious"

    return "safe"
