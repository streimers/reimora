"""Google-Zugang für Reimora: OAuth (PKCE, Redirect http://localhost:8765/, Code einfügen) + Drive v3 per urllib.

Keine google-Bibliotheken. Alles Geheime liegt in /share/reimora/.geheim (700), nie in DB, Spiegel oder Dump:
  client_secret.json   OAuth-Client (einmalig vom Betreiber abgelegt)
  google_token.json    Refresh-/Access-Token
  google_pending.json  laufender Anmeldevorgang (state, code_verifier)
Scope: auth/drive (wie der bestehende Hermes-Zugang).
"""
import base64
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config
from .core import Fehler

SCOPE = "https://www.googleapis.com/auth/drive"
REDIRECT = "http://localhost:8765/"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3"
ORDNER_MIME = "application/vnd.google-apps.folder"


class GoogleFehler(Fehler):
    """Google/Drive nicht erreichbar oder abgelehnt."""


def _pfad(name):
    return config.geheim_dir() / name


def _lesen(name):
    try:
        return json.loads(_pfad(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _schreiben(name, daten):
    config.geheim_dir().mkdir(parents=True, exist_ok=True)
    p = _pfad(name)
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(daten, f)
    os.replace(tmp, p)


# ---------------------------------------------------------------- HTTP (in Tests ersetzbar)
def _http(method, url, headers=None, data=None, timeout=60):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise GoogleFehler(f"Google nicht erreichbar: {type(e).__name__}") from None


def _http_retry(method, url, headers=None, data=None, timeout=60):
    for versuch in range(4):
        try:
            s, b, h = _http(method, url, headers, data, timeout)
        except GoogleFehler:
            if versuch == 3:
                raise
            time.sleep(2 ** versuch)
            continue
        if s in (429, 500, 502, 503, 504) and versuch < 3:
            time.sleep(2 ** versuch)
            continue
        return s, b, h


# ---------------------------------------------------------------- OAuth
def _client():
    d = _lesen("client_secret.json")
    blk = (d or {}).get("installed") or (d or {}).get("web")
    if not blk or not blk.get("client_id") or not blk.get("client_secret"):
        raise GoogleFehler("client_secret.json fehlt im Ordner .geheim (Betreiber muss ihn einmalig ablegen)")
    return blk


def status() -> dict:
    t = _lesen("google_token.json")
    return {"aktiviert": config.google_aktiv(), "client_vorhanden": bool((_lesen("client_secret.json") or {})),
            "verbunden": bool(t and t.get("refresh_token"))}


def auth_url() -> str:
    c = _client()
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    _schreiben("google_pending.json", {"state": state, "code_verifier": verifier, "zeit": time.time()})
    q = urllib.parse.urlencode({
        "client_id": c["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    return f"{AUTH_URL}?{q}"


def _token_post(form: dict) -> dict:
    s, b, _ = _http_retry("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
                          urllib.parse.urlencode(form).encode())
    try:
        d = json.loads(b.decode("utf-8"))
    except ValueError:
        d = {}
    if s != 200:
        fehler = d.get("error_description") or d.get("error") or f"HTTP {s}"
        raise GoogleFehler(f"Google lehnt ab: {fehler}")
    return d


def code_einloesen(wert: str) -> dict:
    """Code oder die ganze localhost-Adresse einfügen → Token holen und speichern."""
    wert = (wert or "").strip().strip('"').strip("'")
    pend = _lesen("google_pending.json")
    if not pend:
        raise GoogleFehler("Kein Anmeldevorgang offen — erst „Anmelde-Adresse erzeugen“")
    if time.time() - pend.get("zeit", 0) > 1800:
        raise GoogleFehler("Anmeldevorgang abgelaufen (30 Minuten) — neue Adresse erzeugen")
    code = wert
    if wert.startswith("http"):
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(wert).query)
        if "error" in qs:
            raise GoogleFehler(f"Google meldet: {qs['error'][0]}")
        if "code" not in qs:
            raise GoogleFehler("In der Adresse steht kein code=…")
        if qs.get("state", [""])[0] != pend["state"]:
            raise GoogleFehler("state passt nicht zum offenen Anmeldevorgang")
        code = qs["code"][0]
    if not code:
        raise GoogleFehler("Code fehlt")
    c = _client()
    d = _token_post({"code": code, "client_id": c["client_id"], "client_secret": c["client_secret"],
                     "redirect_uri": REDIRECT, "grant_type": "authorization_code", "code_verifier": pend["code_verifier"]})
    if not d.get("refresh_token"):
        raise GoogleFehler("Google lieferte keinen Refresh-Token (Zugriff in den Google-Kontoeinstellungen entziehen und neu verbinden)")
    if SCOPE not in (d.get("scope") or "").split():
        raise GoogleFehler("Der erteilte Zugriff enthält den Drive-Scope nicht")
    _schreiben("google_token.json", {"refresh_token": d["refresh_token"], "access_token": d.get("access_token"),
                                      "expires_at": time.time() + int(d.get("expires_in", 3600)), "scope": d.get("scope")})
    _pfad("google_pending.json").unlink(missing_ok=True)
    return status()


def abmelden() -> dict:
    for n in ("google_token.json", "google_pending.json"):
        _pfad(n).unlink(missing_ok=True)
    return status()


def access_token() -> str:
    t = _lesen("google_token.json")
    if not t or not t.get("refresh_token"):
        raise GoogleFehler("Google ist nicht verbunden")
    if t.get("access_token") and t.get("expires_at", 0) - 60 > time.time():
        return t["access_token"]
    c = _client()
    d = _token_post({"refresh_token": t["refresh_token"], "client_id": c["client_id"],
                     "client_secret": c["client_secret"], "grant_type": "refresh_token"})
    t["access_token"] = d["access_token"]
    t["expires_at"] = time.time() + int(d.get("expires_in", 3600))
    _schreiben("google_token.json", t)
    return t["access_token"]


# ---------------------------------------------------------------- Drive
def _drive(method, url, params=None, body=None, headers=None, data=None, timeout=60):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    h = {"Authorization": "Bearer " + access_token(), **(headers or {})}
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json; charset=UTF-8"
    s, b, rh = _http_retry(method, url, h, data, timeout)
    if s == 401:                      # Token zwischenzeitlich ungültig → einmal frisch holen
        t = _lesen("google_token.json") or {}
        t["expires_at"] = 0
        _schreiben("google_token.json", t)
        h["Authorization"] = "Bearer " + access_token()
        s, b, rh = _http_retry(method, url, h, data, timeout)
    if s >= 400:
        try:
            msg = json.loads(b.decode()).get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            msg = ""
        raise GoogleFehler(f"Drive HTTP {s}: {msg or 'Fehler'}"[:300])
    return b, rh


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "\\'")


def liste(q: str, felder="id,name,mimeType,size,md5Checksum,modifiedTime") -> list[dict]:
    out, token = [], None
    while True:
        p = {"q": q, "fields": f"nextPageToken,files({felder})", "pageSize": 200,
             "supportsAllDrives": "false"}
        if token:
            p["pageToken"] = token
        b, _ = _drive("GET", DRIVE + "/files", p)
        d = json.loads(b.decode())
        out += d.get("files", [])
        token = d.get("nextPageToken")
        if not token:
            return out


def ordner_finden(name: str, eltern: str = "root") -> str | None:
    r = liste(f"name='{_q(name)}' and mimeType='{ORDNER_MIME}' and '{_q(eltern)}' in parents and trashed=false",
              "id,name,createdTime")
    return sorted(r, key=lambda x: x.get("createdTime", ""))[0]["id"] if r else None


def ordner_anlegen(name: str, eltern: str = "root") -> str:
    b, _ = _drive("POST", DRIVE + "/files", {"fields": "id"},
                  {"name": name, "mimeType": ORDNER_MIME, "parents": [eltern]})
    return json.loads(b.decode())["id"]


def ordner_sicherstellen(name: str, eltern: str = "root") -> str:
    return ordner_finden(name, eltern) or ordner_anlegen(name, eltern)


def hochladen(pfad, name: str, eltern: str, datei_id: str | None, mime: str) -> str:
    """Neue Datei oder neuer Inhalt für eine vorhandene (kein Löschen). Resumable, ein Block."""
    data = open(pfad, "rb").read()
    meta = {"name": name} if datei_id else {"name": name, "parents": [eltern]}
    if datei_id:
        url, method = f"{UPLOAD}/files/{datei_id}", "PATCH"
    else:
        url, method = f"{UPLOAD}/files", "POST"
    _, rh = _drive(method, url, {"uploadType": "resumable", "fields": "id"}, meta,
                   {"X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(len(data))})
    loc = {k.lower(): v for k, v in rh.items()}.get("location")
    if not loc:
        raise GoogleFehler("Drive lieferte keine Upload-Adresse")
    s, b, _ = _http_retry("PUT", loc, {"Content-Type": mime, "Content-Length": str(len(data))}, data, timeout=300)
    if s >= 400:
        raise GoogleFehler(f"Drive-Upload HTTP {s}")
    return json.loads(b.decode())["id"]


def herunterladen(datei_id: str, ziel) -> int:
    """Inhalt in die Datei `ziel` schreiben (Größe zurück)."""
    b, _ = _drive("GET", f"{DRIVE}/files/{datei_id}", {"alt": "media"}, timeout=300)
    with open(ziel, "wb") as f:
        f.write(b)
    return len(b)
