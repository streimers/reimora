"""FastAPI-App: /api/… (JSON) + PWA als statische Dateien unter /."""
import asyncio
import logging
import os
import re
import sys
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Body, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, auswertung, betrieb, config, core, db, dokumente, exporter, fakten, google, hermes, importer, suche, vorgaenge, eingang, stammdaten, erfassung, mcp
from .money import fmt_cent, parse_cent

log = logging.getLogger("reimora")
STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    pw = config.access_password()
    if len(pw) < config.MIN_PASSWORD_LEN:
        msg = (f"FEHLER: Add-on-Option 'access_password' fehlt oder ist kürzer als {config.MIN_PASSWORD_LEN} Zeichen. "
               "Bitte unter Konfiguration setzen und das Add-on neu starten.")
        log.error(msg)
        print(msg, file=sys.stderr, flush=True)
        raise SystemExit(1)
    config.ensure_dirs()
    c = db.connect()
    try:
        v = db.migrate(c)
        log.info("Reimora %s gestartet, Schema v%s, Daten in %s", config.VERSION, v, config.data_dir())
    finally:
        c.close()
    task = None
    if os.environ.get("REIMORA_SCHEDULER", "1") != "0":
        task = asyncio.create_task(betrieb.scheduler())
    try:
        yield
    finally:
        if task:
            task.cancel()


app = FastAPI(title="Reimora", version=config.VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# ------------------------------------------------------------------ Infrastruktur
def get_conn():
    c = db.connect()
    try:
        yield c
    finally:
        c.close()


def require_login(request: Request, conn=Depends(get_conn)):
    if not auth.pruefen(conn, request.cookies.get(auth.COOKIE)):
        raise HTTPException(401, "Anmeldung erforderlich")


@app.middleware("http")
async def sicherheit(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and urlparse(origin).netloc != request.headers.get("host", ""):
            return JSONResponse({"detail": "Origin nicht erlaubt"}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Content-Security-Policy",
                            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; frame-ancestors 'none'")
    if request.url.path.startswith("/api/") or request.url.path in ("/sw.js", "/"):
        resp.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
    return resp


@app.exception_handler(core.Fehler)
async def fehler_handler(request, exc: core.Fehler):
    msg = str(exc)
    return JSONResponse({"detail": msg}, status_code=404 if "nicht gefunden" in msg else 422)


# ------------------------------------------------------------------ öffentlich
@app.get("/api/health")
def health():
    return {"status": "ok", "version": config.VERSION}


@app.post("/api/login")
def login(request: Request, response: Response, body: dict = Body(...), conn=Depends(get_conn)):
    ip = request.client.host if request.client else "?"
    try:
        token = auth.login(conn, str(body.get("passwort", "")), ip)
    except PermissionError:
        raise HTTPException(429, "Zu viele Fehlversuche, bitte eine Minute warten")
    if not token:
        time.sleep(0.4)
        raise HTTPException(401, "Passwort falsch")
    secure = request.headers.get("x-forwarded-proto", "").lower() == "https"
    response.set_cookie(auth.COOKIE, token, max_age=config.SESSION_DAYS * 86400, httponly=True, samesite="lax",
                        secure=secure, path="/")
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response, conn=Depends(get_conn)):
    auth.logout(conn, request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def me(request: Request, conn=Depends(get_conn)):
    return {"angemeldet": auth.pruefen(conn, request.cookies.get(auth.COOKIE)), "version": config.VERSION}


# ------------------------------------------------------------------ geschützt
api = APIRouter(prefix="/api", dependencies=[Depends(require_login)])


def _cent(body, feld, default=0):
    v = body.get(feld)
    if v in (None, ""):
        return default
    try:
        return parse_cent(v)
    except ValueError as e:
        raise core.Fehler(f"{feld}: {e}")


def _insert(conn, tabelle, werte: dict):
    cols = ",".join(werte)
    cur = conn.execute(f"INSERT INTO {tabelle}({cols}) VALUES ({','.join('?' * len(werte))})", tuple(werte.values()))
    return cur.lastrowid


def _pick(body, felder):
    return {k: body[k] for k in felder if k in body}


def _get(conn, tabelle, rid):
    r = conn.execute(f"SELECT * FROM {tabelle} WHERE id=?", (rid,)).fetchone()
    if not r:
        raise core.Fehler(f"{tabelle} nicht gefunden")
    return dict(r)


# --- Objekt / Kontakt
OBJ = ("typ", "bezeichnung", "einheit", "adresse", "stellplatz", "keller", "notiz")
KON = ("name", "rolle", "email", "telefon", "adresse", "notiz")


@api.get("/objekte")
def objekte(conn=Depends(get_conn)):
    return [dict(r) for r in conn.execute("SELECT * FROM objekt ORDER BY id")]


@api.post("/objekte")
def objekt_neu(body: dict = Body(...), conn=Depends(get_conn)):
    if not (body.get("bezeichnung") or "").strip():
        raise core.Fehler("bezeichnung fehlt")
    with db.tx(conn):
        oid = _insert(conn, "objekt", _pick(body, OBJ))
        db.log_aenderung(conn, "objekt", oid, "App", "angelegt")
    return _get(conn, "objekt", oid)


@api.put("/objekte/{oid}")
def objekt_aendern(oid: int, body: dict = Body(...), conn=Depends(get_conn)):
    alt = _get(conn, "objekt", oid)
    neu = _pick(body, OBJ)
    if neu:
        with db.tx(conn):
            conn.execute(f"UPDATE objekt SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), oid))
            db.log_aenderung(conn, "objekt", oid, "App", "geändert", body.get("grund"), {k: alt[k] for k in neu})
    return _get(conn, "objekt", oid)


@api.get("/kontakte")
def kontakte(conn=Depends(get_conn)):
    return [dict(r) for r in conn.execute("SELECT * FROM kontakt WHERE ausgeblendet=0 ORDER BY name")]


@api.post("/kontakte")
def kontakt_neu(body: dict = Body(...), conn=Depends(get_conn)):
    if not (body.get("name") or "").strip():
        raise core.Fehler("name fehlt")
    with db.tx(conn):
        kid = _insert(conn, "kontakt", _pick(body, KON))
        db.log_aenderung(conn, "kontakt", kid, "App", "angelegt")
    return _get(conn, "kontakt", kid)


@api.put("/kontakte/{kid}")
def kontakt_aendern(kid: int, body: dict = Body(...), conn=Depends(get_conn)):
    alt = _get(conn, "kontakt", kid)
    neu = _pick(body, KON)
    if neu:
        with db.tx(conn):
            conn.execute(f"UPDATE kontakt SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), kid))
            db.log_aenderung(conn, "kontakt", kid, "App", "geändert", body.get("grund"), {k: alt[k] for k in neu})
    return _get(conn, "kontakt", kid)


# --- Mietverhältnis / Sollstellungen / Abgleich
def _mv_werte(body):
    w = _pick(body, ("objekt_id", "kaution_anlage", "notiz"))
    w["beginn"] = core._iso(body.get("beginn"), "beginn", pflicht=True)
    w["ende"] = core._iso(body.get("ende"), "ende")
    for f in ("grundmiete", "stellplatz", "kueche", "nebenkosten_vz", "kaution"):
        w[f"{f}_cent"] = _cent(body, f)
    if body.get("faellig_tag"):
        w["faellig_tag"] = int(body["faellig_tag"])
    return w


@api.get("/mietverhaeltnisse")
def mietverhaeltnisse(conn=Depends(get_conn)):
    return stammdaten.liste(conn)


@api.get("/mietverhaeltnisse/{mid}")
def mv_detail(mid: int, conn=Depends(get_conn)):
    return stammdaten.detail(conn, mid)


@api.post("/mietverhaeltnisse")
def mv_neu(body: dict = Body(...), conn=Depends(get_conn)):
    """mieter: [{kontakt_id}], mitbewohner: [{name, verhaeltnis, …}]; Altform mieter_kontakt_id wird akzeptiert."""
    mieter = body.get("mieter") or ([{"kontakt_id": body["mieter_kontakt_id"]}] if body.get("mieter_kontakt_id") else [])
    return stammdaten.anlegen(conn, _mv_werte(body), mieter, body.get("mitbewohner") or [])


@api.put("/mietverhaeltnisse/{mid}")
def mv_aendern(mid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return stammdaten.aendern(conn, mid, body)


@api.post("/mietverhaeltnisse/{mid}/personen")
def mv_person_neu(mid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return stammdaten.person_neu(conn, mid, body.get("rolle") or "Mitbewohner", body)


@api.put("/mietverhaeltnisse/{mid}/personen/{pid}")
def mv_person_aendern(mid: int, pid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return stammdaten.person_aendern(conn, mid, pid, body)


@api.delete("/mietverhaeltnisse/{mid}/personen/{pid}")
def mv_person_weg(mid: int, pid: int, grund: str = "", conn=Depends(get_conn)):
    return stammdaten.person_entfernen(conn, mid, pid, grund)


@api.put("/sollstellungen/{sid}")
def soll_aendern(sid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return stammdaten.soll_aendern(conn, sid, body.get("grund"), body.get("betrag"), body.get("prozent"))


@api.get("/einstellungen/faelligkeitstag")
def faelligkeit_lesen(conn=Depends(get_conn)):
    return {"faelligkeitstag": stammdaten.faelligkeitstag(conn)}


@api.put("/einstellungen/faelligkeitstag")
def faelligkeit_setzen(body: dict = Body(...), conn=Depends(get_conn)):
    return {"faelligkeitstag": stammdaten.faelligkeitstag_setzen(conn, body.get("faelligkeitstag"))}


# --- Erfassung
@api.post("/mieteingaenge")
def mieteingang_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return erfassung.mieteingang(conn, body)


@api.post("/ausgaben")
def ausgabe_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return erfassung.ausgabe(conn, body)


@api.post("/zahlungen/{zid}/beleg")
def zahlung_beleg(zid: int, datei: UploadFile = File(...), conn=Depends(get_conn)):
    return erfassung.beleg_hochladen(conn, zid, datei.file, datei.filename or "beleg")


@api.post("/mietverhaeltnisse/{mid}/anpassungen")
def mv_anpassung(mid: int, body: dict = Body(...), conn=Depends(get_conn)):
    mv = _get(conn, "mietverhaeltnis", mid)
    ab = (body.get("ab_monat") or "")[:7]
    if not re.fullmatch(r"\d{4}-\d{2}", ab):
        raise core.Fehler("ab_monat: YYYY-MM")
    with db.tx(conn):
        _insert(conn, "mietanpassung", {
            "mietverhaeltnis_id": mid, "ab_monat": ab,
            "grundmiete_cent": _cent(body, "grundmiete") if "grundmiete" in body else mv["grundmiete_cent"],
            "stellplatz_cent": _cent(body, "stellplatz") if "stellplatz" in body else mv["stellplatz_cent"],
            "kueche_cent": _cent(body, "kueche") if "kueche" in body else mv["kueche_cent"],
            "nebenkosten_vz_cent": _cent(body, "nebenkosten_vz") if "nebenkosten_vz" in body else mv["nebenkosten_vz_cent"],
            "grund": body.get("grund")})
        db.log_aenderung(conn, "mietverhaeltnis", mid, "App", "mietanpassung", body.get("grund"), {"ab_monat": ab})
    return core.sollstellungen_erzeugen(conn, mid)


@api.post("/mietverhaeltnisse/{mid}/sollstellungen")
def mv_soll(mid: int, body: dict = Body(default={}), conn=Depends(get_conn)):
    return core.sollstellungen_erzeugen(conn, mid, bis=body.get("bis"))


@api.get("/mietverhaeltnisse/{mid}/abgleich")
def mv_abgleich(mid: int, stand: str | None = None, conn=Depends(get_conn)):
    _get(conn, "mietverhaeltnis", mid)
    heute = date.fromisoformat(stand) if stand else None
    return core.abgleich(conn, mid, heute)


# --- Buchungen
@api.get("/zahlungen")
def zahlungen(jahr: int | None = None, kategorie: str | None = None, steuerart: str | None = None,
              richtung: str | None = None, bezahlt: str | None = None, ausgeblendet: bool = False,
              limit: int = 500, offset: int = 0, conn=Depends(get_conn)):
    return core.zahlungen_liste(conn, jahr, kategorie, steuerart, richtung, bezahlt, ausgeblendet,
                                min(limit, 2000), offset)


@api.post("/zahlungen")
def zahlung_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return core.zahlung_anlegen(conn, body)


@api.get("/zahlungen/{zid}")
def zahlung_detail(zid: int, conn=Depends(get_conn)):
    z = core._zahlung_dict(core.zahlung_holen(conn, zid))
    z["verlauf"] = core.verlauf(conn, "zahlung", zid)
    z["zuordnungen"] = [dict(r) for r in conn.execute(
        "SELECT u.*, s.periode, s.art FROM zuordnung u JOIN sollstellung s ON s.id=u.sollstellung_id WHERE u.zahlung_id=?", (zid,))]
    z["dokumente"] = [dict(r) for r in conn.execute(
        "SELECT id,titel,dateiname FROM dokument WHERE zuordnung_typ='zahlung' AND zuordnung_id=? AND ausgeblendet=0", (zid,))]
    return z


@api.put("/zahlungen/{zid}")
def zahlung_aendern(zid: int, body: dict = Body(...), conn=Depends(get_conn)):
    grund = body.pop("grund", "")
    return core.zahlung_aendern(conn, zid, body, grund)


@api.post("/zahlungen/{zid}/ausblenden")
def zahlung_ausblenden(zid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return core.ausblenden(conn, zid, body.get("grund"))


@api.post("/zahlungen/{zid}/wiederherstellen")
def zahlung_wieder(zid: int, body: dict = Body(default={}), conn=Depends(get_conn)):
    return core.wiederherstellen(conn, zid, body.get("grund"))


@api.post("/zahlungen/{zid}/storno")
def zahlung_storno(zid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return core.storno(conn, zid, body.get("grund"), datum=body.get("datum"))


@api.get("/zahlungen/{zid}/vorschlaege")
def zahlung_vorschlaege(zid: int, conn=Depends(get_conn)):
    return core.vorschlaege(conn, zid)


@api.post("/zahlungen/{zid}/zuordnung")
def zahlung_zuordnen(zid: int, body: dict = Body(...), conn=Depends(get_conn)):
    core.zuordnen(conn, zid, body.get("zuordnungen") or [])
    return zahlung_detail(zid, conn)


# --- Auswertung / Übersicht / Suche
@api.get("/auswertung/{jahr}")
def auswertung_jahr(jahr: int, conn=Depends(get_conn)):
    return auswertung.jahreswerte(conn, jahr)


@api.get("/uebersicht")
def uebersicht(jahr: int | None = None, conn=Depends(get_conn)):
    jahre = auswertung.jahre(conn)
    if jahr is None:
        heute = config.heute().year
        jahr = heute if heute in jahre else (jahre[-1] if jahre else heute)
    mv = []
    for r in conn.execute("SELECT m.id, o.bezeichnung AS objekt FROM mietverhaeltnis m JOIN objekt o ON o.id=m.objekt_id"):
        a = core.abgleich(conn, r["id"])
        mv.append({"id": r["id"], "mieter": stammdaten.detail(conn, r["id"])["mieter"], "objekt": r["objekt"],
                   "warnung_cent": a["warnung_cent"], "warnung": fmt_cent(a["warnung_cent"]),
                   "rueckstand_cent": a["rueckstand_cent"], "rueckstand": fmt_cent(a["rueckstand_cent"]),
                   "naechste_erwartete": a["naechste_erwartete"]})
    return {"jahr": jahr, "jahre": jahre, "werte": auswertung.jahreswerte(conn, jahr), "mietverhaeltnisse": mv,
            "dokumente": conn.execute("SELECT COUNT(*) FROM dokument WHERE ausgeblendet=0").fetchone()[0],
            "vorgaenge": vorgaenge.fristen(conn)}


@api.get("/suche")
def suchen(q: str = "", conn=Depends(get_conn)):
    return suche.suchen(conn, q)


# --- Import / Export
def _limit_copy(upload: UploadFile, ziel: Path):
    n = 0
    with open(ziel, "wb") as out:
        while chunk := upload.file.read(1 << 20):
            n += len(chunk)
            if n > config.MAX_UPLOAD_BYTES:
                out.close()
                ziel.unlink(missing_ok=True)
                raise core.Fehler("Datei größer als 25 MB")
            out.write(chunk)


@api.post("/import/excel")
def import_excel(datei: UploadFile = File(...), conn=Depends(get_conn)):
    if not (datei.filename or "").lower().endswith(".xlsx"):
        raise core.Fehler("Nur .xlsx")
    config.eingang_dir().mkdir(parents=True, exist_ok=True)
    ziel = config.eingang_dir() / f"import-{int(time.time())}.xlsx"
    _limit_copy(datei, ziel)
    try:
        return importer.excel_importieren(conn, ziel, wer="Import")
    except core.Fehler:
        raise
    except Exception as e:                        # kaputte xlsx → verständliche Meldung
        log.exception("Import fehlgeschlagen")
        raise core.Fehler(f"Excel konnte nicht gelesen werden: {type(e).__name__}")


@api.post("/export/excel")
def export_excel(conn=Depends(get_conn)):
    p = exporter.excel_exportieren(conn)
    return {"datei": p.name, "groesse": p.stat().st_size, "download": f"/api/exporte/{p.name}"}


@api.get("/exporte")
def exporte():
    d = config.exporte_dir()
    return [{"datei": p.name, "groesse": p.stat().st_size, "download": f"/api/exporte/{p.name}"}
            for p in sorted(d.glob("*.xlsx"), reverse=True)] if d.is_dir() else []


@api.get("/exporte/{name}")
def export_download(name: str):
    if not re.fullmatch(r"[\w.\-]+\.xlsx", name):
        raise HTTPException(404)
    p = config.exporte_dir() / name
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, filename=name, media_type=dokumente.ERLAUBT[".xlsx"], content_disposition_type="attachment")


# --- Dokumente
@api.get("/dokumente")
def dokumente_liste(kategorie: str | None = None, ausgeblendet: bool = False, conn=Depends(get_conn)):
    return dokumente.liste(conn, kategorie, ausgeblendet)


@api.get("/dokumente/kategorien")
def dokumente_kategorien():
    return list(dokumente.KATEGORIEN)


@api.post("/dokumente")
def dokument_upload(datei: UploadFile = File(...), titel: str = Form(""), kategorie: str = Form("Sonstiges"),
                    datum: str = Form(""), zuordnung_typ: str = Form(""), zuordnung_id: str = Form(""),
                    conn=Depends(get_conn)):
    return dokumente.speichern(conn, datei.file, datei.filename or "datei", titel or None, kategorie, datum or None,
                               zuordnung_typ or None, int(zuordnung_id) if zuordnung_id else None)


@api.get("/dokumente/{did}")
def dokument_detail(did: int, ausgeblendet: bool = False, conn=Depends(get_conn)):
    r = dokumente.holen(conn, did)
    if r["ausgeblendet"] and not ausgeblendet:
        raise core.Fehler("Dokument nicht gefunden (ausgeblendet)")
    return dict(r)


@api.get("/dokumente/{did}/download")
def dokument_download(did: int, ausgeblendet: bool = False, inline: bool = False, conn=Depends(get_conn)):
    r = dokumente.holen(conn, did)
    if r["ausgeblendet"] and not ausgeblendet:
        raise core.Fehler("Dokument nicht gefunden (ausgeblendet)")
    p = dokumente.pfad(r)
    if not p.is_file():
        raise core.Fehler("Datei nicht gefunden")
    zeigen = inline and r["mime"] in ("image/jpeg", "image/png", "image/webp")
    return FileResponse(p, filename=r["dateiname"], media_type=r["mime"],
                        content_disposition_type="inline" if zeigen else "attachment")


@api.post("/dokumente/{did}/ausblenden")
def dokument_ausblenden(did: int, body: dict = Body(...), conn=Depends(get_conn)):
    return dokumente.ausblenden(conn, did, body.get("grund"))


@api.post("/dokumente/{did}/einblenden")
def dokument_einblenden(did: int, conn=Depends(get_conn)):
    return dokumente.einblenden(conn, did)


@api.delete("/dokumente/{did}")
def dokument_loeschen(did: int, body: dict = Body(...), conn=Depends(get_conn)):
    return dokumente.loeschen(conn, did, body.get("grund"))


@api.post("/dokumente/{did}/art")
def dokument_art(did: int, body: dict = Body(...)):
    c = db.connect()
    try:
        return fakten.art_setzen(c, did, body.get("art"))
    finally:
        c.close()


# --- Fakten (nur per Knopf; Vorschlag → bestätigen)
@api.get("/fakten/katalog")
def fakten_katalog():
    return fakten.katalog_liste()


@api.get("/dokumente/{did}/fakten")
def fakten_liste(did: int, conn=Depends(get_conn)):
    return fakten.liste(conn, did)


@api.post("/dokumente/{did}/fakten/auslesen", status_code=202)
def fakten_auslesen(did: int):
    return fakten.starten(did)


@api.post("/dokumente/{did}/fakten/{fid}/bestaetigen")
def fakt_bestaetigen(did: int, fid: int, body: dict = Body(default={}), conn=Depends(get_conn)):
    return fakten.bestaetigen(conn, did, fid, body.get("wert"))


@api.post("/dokumente/{did}/fakten/{fid}/verwerfen")
def fakt_verwerfen(did: int, fid: int, conn=Depends(get_conn)):
    return fakten.verwerfen(conn, did, fid)


# --- Betrieb / Admin
@api.get("/betrieb/status")
def betrieb_status():
    return betrieb.betrieb_status()


@api.post("/betrieb/lauf", status_code=202)
def betrieb_lauf(body: dict = Body(...)):
    return betrieb.manuell_starten(str(body.get("lauf", "")))


@api.get("/admin/google")
def admin_google():
    return google.status()


@api.post("/admin/google/url")
def admin_google_url():
    if not config.google_aktiv():
        raise core.Fehler("Add-on-Option google_aktiv ist aus")
    return {"url": google.auth_url()}


@api.post("/admin/google/code")
def admin_google_code(body: dict = Body(...)):
    return google.code_einloesen(str(body.get("code", "")))


@api.post("/admin/google/abmelden")
def admin_google_abmelden():
    return google.abmelden()


@api.get("/admin/hermes")
def admin_hermes():
    return hermes.status()


@api.put("/admin/hermes")
def admin_hermes_setzen(body: dict = Body(...)):
    hermes.speichern(body.get("url"), body.get("token"), body.get("ca_pem"))
    return hermes.status()


@api.post("/admin/hermes/pruefen")
def admin_hermes_pruefen():
    return hermes.pruefen()


# --- Vorgänge (Tickets)
@api.get("/vorgaenge")
def vorgaenge_liste(status: str | None = None, kategorie: str | None = None, kontakt_id: int | None = None,
                    tag: str | None = None, q: str | None = None, offen: bool | None = None,
                    conn=Depends(get_conn)):
    return vorgaenge.liste(conn, status, kategorie, kontakt_id, tag, q, offen)


@api.get("/vorgaenge/optionen")
def vorgaenge_optionen(conn=Depends(get_conn)):
    return {"status": list(vorgaenge.STATUS), "kategorien": list(vorgaenge.KATEGORIEN),
            "arten": list(vorgaenge.ARTEN), "richtungen": list(vorgaenge.RICHTUNGEN),
            "tags": vorgaenge.tags_alle(conn)}


@api.get("/vorgaenge/fristen")
def vorgaenge_fristen(stand: str | None = None, conn=Depends(get_conn)):
    return vorgaenge.fristen(conn, date.fromisoformat(stand) if stand else None)


@api.post("/vorgaenge")
def vorgang_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return vorgaenge.anlegen(conn, body)


@api.get("/vorgaenge/{vid}")
def vorgang_detail(vid: int, conn=Depends(get_conn)):
    return vorgaenge.detail(conn, vid)


@api.put("/vorgaenge/{vid}")
def vorgang_aendern(vid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return vorgaenge.aendern(conn, vid, body)


@api.post("/vorgaenge/{vid}/eintraege")
def eintrag_neu(vid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return vorgaenge.eintrag_anlegen(conn, vid, body)


@api.post("/vorgaenge/{vid}/anhang")
def vorgang_anhang(vid: int, datei: UploadFile = File(...), eintrag_id: str = Form(""), titel: str = Form(""),
                   conn=Depends(get_conn)):
    """Anhang/Foto hochladen (Zuordnung Vorgang); mit eintrag_id zusätzlich an den Eintrag hängen."""
    vorgaenge.holen(conn, vid)
    name = datei.filename or "datei"
    kat = "Foto" if Path(name).suffix.lower() in eingang.BILD else "Korrespondenz"
    dok = dokumente.speichern(conn, datei.file, name, titel or None, kat, None, "vorgang", vid)
    if eintrag_id:
        e = vorgaenge.eintrag_holen(conn, int(eintrag_id))
        if e["vorgang_id"] != vid:
            raise core.Fehler("Eintrag gehört zu einem anderen Vorgang")
        vorgaenge.anhang_zuordnen(conn, e["id"], dok["id"])
    return dok


@api.put("/eintraege/{eid}")
def eintrag_aendern(eid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return vorgaenge.eintrag_aendern(conn, eid, body)


# --- Eingang (Puffer)
@api.get("/eingang")
def eingang_liste(erledigt: bool = False, conn=Depends(get_conn)):
    return eingang.liste(conn, "erledigt" if erledigt else "offen")


@api.post("/eingang")
def eingang_upload(datei: UploadFile = File(...), conn=Depends(get_conn)):
    return eingang.hochladen(conn, datei.file, datei.filename or "datei")


@api.get("/eingang/{eid}/download")
def eingang_download(eid: int, inline: bool = False, conn=Depends(get_conn)):
    r = eingang.holen(conn, eid)
    p = eingang.pfad(r)
    if not p.is_file():
        raise core.Fehler("Datei nicht gefunden")
    zeigen = inline and r["mime"] in ("image/jpeg", "image/png", "image/webp", "application/pdf")
    return FileResponse(p, filename=r["anzeigename"], media_type=r["mime"],
                        content_disposition_type="inline" if zeigen else "attachment")


@api.post("/eingang/{eid}/dokument")
def eingang_dokument(eid: int, body: dict = Body(default={}), conn=Depends(get_conn)):
    return eingang.als_dokument(conn, eid, body.get("titel"), body.get("kategorie") or "Sonstiges", body.get("datum"))


@api.post("/eingang/{eid}/vorgang")
def eingang_an_vorgang(eid: int, body: dict = Body(...), conn=Depends(get_conn)):
    if not body.get("vorgang_id"):
        raise core.Fehler("vorgang_id fehlt")
    return eingang.an_vorgang(conn, eid, int(body["vorgang_id"]), body.get("art"), body.get("richtung"), body.get("text"))


@api.post("/eingang/{eid}/neuer-vorgang")
def eingang_neuer_vorgang(eid: int, body: dict = Body(default={}), conn=Depends(get_conn)):
    return eingang.neuer_vorgang(conn, eid, body)


app.include_router(mcp.router)
app.include_router(api)

# PWA zuletzt (greift nur, wenn kein /api-Pfad passt)
if STATIC.is_dir():
    app.mount("/", StaticFiles(directory=STATIC, html=True), name="pwa")
