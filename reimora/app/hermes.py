"""Hermes-API-Client (OpenAI-kompatibel, /v1/chat/completions). Nur stdlib.

Gemessen 2026-12-21 (NOTES-P3a-1.md):
- TLS gegen die Hermes-CA; das Server-Zertifikat gilt nur für den Namen `hermes-agent`, nicht für die
  LAN-IP → verbunden wird zur konfigurierten Adresse, geprüft wird gegen `servername` (Standard hermes-agent).
- Die CA hat keine KeyUsage-Erweiterung → VERIFY_X509_STRICT aus (Kette, Name, Laufzeit bleiben geprüft).
- `model` wirkt bei Hermes nur zusammen mit `provider` im Body (sonst ignoriert es Hermes still).
Zugang liegt in .geheim/hermes.json ({"url","token","servername"}) + .geheim/hermes-ca.crt, nie in der DB.
"""
import http.client
import json
import os
import socket
import ssl
from urllib.parse import urlparse

from . import config
from .core import Fehler

STANDARD_URL = "https://192.168.179.190:8443"
STANDARD_SERVERNAME = "hermes-agent"
PROVIDER = "openrouter"
MODELL = "deepseek/deepseek-v4.1-flash-1214"
FALLBACK = "openai/gpt-5.6-luna-pro"
MIN_TOKEN_LEN = 16
TIMEOUT_S = 240


def _datei():
    return config.geheim_dir() / "hermes.json"


def ca_datei():
    return config.geheim_dir() / "hermes-ca.crt"


def lesen() -> dict:
    try:
        d = json.loads(_datei().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {"url": d.get("url") or STANDARD_URL, "token": d.get("token") or "",
            "servername": d.get("servername") or STANDARD_SERVERNAME}


def speichern(url: str | None, token: str | None, ca_pem: str | None = None) -> None:
    alt = lesen()
    url = (url or "").strip() or alt["url"]
    p = urlparse(url)
    if p.scheme != "https" or not p.hostname:
        raise Fehler("Hermes-Adresse muss mit https:// beginnen")
    token = (token or "").strip() or alt["token"]
    if token and len(token) < MIN_TOKEN_LEN:
        raise Fehler("Hermes-Token zu kurz (mindestens 16 Zeichen)")
    if ca_pem and ca_pem.strip() and "BEGIN CERTIFICATE" not in ca_pem:
        raise Fehler("CA: kein PEM-Zertifikat")
    config.geheim_dir().mkdir(parents=True, exist_ok=True)
    neu = {"url": url.rstrip("/"), "token": token, "servername": alt["servername"]}
    _schreiben(_datei(), json.dumps(neu, indent=2))
    if ca_pem and ca_pem.strip():
        _schreiben(ca_datei(), ca_pem.strip() + "\n")


def _schreiben(pfad, text: str) -> None:
    tmp = pfad.with_name(pfad.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, pfad)


def status() -> dict:
    z = lesen()
    return {"url": z["url"], "token_gesetzt": bool(z["token"]), "token_ok": len(z["token"]) >= MIN_TOKEN_LEN,
            "ca_vorhanden": ca_datei().is_file()}


def _kontext() -> ssl.SSLContext:
    ca = ca_datei()
    if not ca.is_file():
        raise Fehler("Hermes-CA fehlt (hermes-ca.crt im Ordner .geheim)")
    ctx = ssl.create_default_context(cafile=str(ca))
    ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return ctx


def anfrage(methode: str, pfad: str, body: dict | None = None, timeout: float = TIMEOUT_S) -> tuple[int, dict | None]:
    z = lesen()
    if not z["token"]:
        raise Fehler("Hermes-Token fehlt (Admin → Hermes verbinden)")
    if len(z["token"]) < MIN_TOKEN_LEN:
        raise Fehler("Hermes-Token zu kurz")
    p = urlparse(z["url"])
    host, port = p.hostname, p.port or 443
    ctx = _kontext()
    c = http.client.HTTPSConnection(host, port, context=ctx, timeout=timeout)

    def _connect():
        s = socket.create_connection((host, port), 10)
        c.sock = ctx.wrap_socket(s, server_hostname=z["servername"])
    c.connect = _connect
    try:
        c.request(methode, pfad, json.dumps(body) if body is not None else None,
                  {"Authorization": "Bearer " + z["token"], "Content-Type": "application/json"})
        r = c.getresponse()
        raw = r.read()
    except (OSError, ssl.SSLError, http.client.HTTPException) as e:
        raise Fehler(f"Hermes nicht erreichbar: {type(e).__name__}") from None
    finally:
        c.close()
    try:
        return r.status, json.loads(raw.decode("utf-8"))
    except ValueError:
        return r.status, None


def pruefen() -> dict:
    """GET /v1/models — belegt Erreichbarkeit, TLS und Token."""
    s, d = anfrage("GET", "/v1/models", timeout=15)
    if s == 401:
        raise Fehler("Hermes lehnt das Token ab (401)")
    if s != 200:
        raise Fehler(f"Hermes antwortet mit HTTP {s}")
    return {"ok": True}


def chat(modell: str, system: str, user: str, max_tokens: int = 4000) -> str:
    """Eine Anfrage mit festem Modell; Antworttext oder Fehler."""
    body = {"model": modell, "provider": PROVIDER, "max_tokens": max_tokens, "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    s, d = anfrage("POST", "/v1/chat/completions", body)
    if s == 401:
        raise Fehler("Hermes lehnt das Token ab (401)")
    if s != 200 or not d:
        raise Fehler(f"Hermes antwortet mit HTTP {s}")
    try:
        ch = d["choices"][0]
        text = ch["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise Fehler("Hermes-Antwort unlesbar") from None
    if ch.get("finish_reason") == "error":
        raise Fehler("Modellfehler: " + text[:200])
    return text
