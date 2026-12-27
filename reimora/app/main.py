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
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import auth, auswertung, betrieb, config, core, db, dokumente, ereignisse, exporter, loeschen, suche, vorgaenge, stammdaten, erfassung, mcp, vertraege, weg, zaehler, darlehen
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
        if suche.sicherstellen(c):
            log.info("Suchindex neu aufgebaut (Kontakte/Objekte/Mietverhältnisse)")
        log.info("Reimora %s gestartet, Schema v%s, Daten in %s", config.VERSION, v, config.data_dir())
    finally:
        c.close()
    try:
        betrieb.altlasten_bereinigen()      # Reste aus 0.3.x (Dokumente/, Eingang/, Google/Hermes in .geheim/)
    except Exception:                       # noqa: BLE001 — Aufräumen darf den Start nie verhindern
        log.exception("Altlasten-Bereinigung fehlgeschlagen")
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
    # 0.14.13 (A-213): auch die statischen Dateien (style.css, app.js …) ohne Heuristik-Cache ausliefern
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


def _get(conn, tabelle, rid):
    r = conn.execute(f"SELECT * FROM {tabelle} WHERE id=?", (rid,)).fetchone()
    if not r:
        raise core.Fehler(f"{tabelle} nicht gefunden")
    return dict(r)


# --- Objekt / Kontakt
@api.get("/objekte")
def objekte(conn=Depends(get_conn)):
    return [dict(r) for r in conn.execute("SELECT * FROM objekt ORDER BY id")]


@api.post("/objekte")
def objekt_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return stammdaten.objekt_anlegen(conn, body)


@api.get("/objekte/{oid}")
def objekt_detail(oid: int, conn=Depends(get_conn)):
    return stammdaten.objekt_detail(conn, oid)


@api.put("/objekte/{oid}")
def objekt_aendern(oid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return stammdaten.objekt_aendern(conn, oid, body)


@api.get("/kontakte")
def kontakte(conn=Depends(get_conn)):
    return [dict(r) for r in conn.execute(stammdaten.KONTAKT_SEL + " WHERE k.ausgeblendet=0 ORDER BY k.name")]


@api.post("/kontakte")
def kontakt_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return stammdaten.kontakt_anlegen(conn, body)


@api.get("/kontakte/{kid}")
def kontakt_detail(kid: int, conn=Depends(get_conn)):
    return stammdaten.kontakt_detail(conn, kid)


@api.put("/kontakte/{kid}")
def kontakt_aendern(kid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return stammdaten.kontakt_aendern(conn, kid, body)


# --- Mietverhältnis / Sollstellungen / Abgleich
@api.get("/mietverhaeltnisse")
def mietverhaeltnisse(conn=Depends(get_conn)):
    return stammdaten.liste(conn)


@api.get("/mietverhaeltnisse/{mid}")
def mv_detail(mid: int, conn=Depends(get_conn)):
    return stammdaten.detail(conn, mid)


@api.post("/mietverhaeltnisse")
def mv_neu(body: dict = Body(...), conn=Depends(get_conn)):
    """mieter: [{kontakt_id}], mitbewohner: [{name, verhaeltnis, …}]; Altform mieter_kontakt_id wird akzeptiert."""
    return stammdaten.mv_neu(conn, body)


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
    return stammdaten.soll_aendern(conn, sid, body.get("grund"), body.get("betrag"), body.get("prozent"),
                                  differenz=body.get("differenz"))


# W0 (0.11.0): „Miete fällig am“ entfällt — GET/PUT /api/einstellungen/faelligkeitstag sind entfernt;
# Vorbelegung neuer Mietverhaeltnisse ist stammdaten.FAELLIGKEIT_STANDARD (= 1), der Tag steht am
# Mietverhaeltnis (faellig_tag 1–28). Migration 012 löscht die alte Einstellung.

@api.get("/einstellungen/auswertung")
def auswertung_anzeige_lesen(conn=Depends(get_conn)):
    """W2 (A-102): Auswahl der zwei Jahreswert-Blöcke; fehlt/leer = Standard (alles wie heute)."""
    return auswertung.anzeige_lesen(conn)


@api.put("/einstellungen/auswertung")
def auswertung_anzeige_setzen(body: dict = Body(...), conn=Depends(get_conn)):
    return auswertung.anzeige_setzen(conn, body.get("auswahl"))


# --- Wertelisten pflegbar (A-106/U-17, 0.11.0): sieben Listen, Pflege über Admin und MCP
@api.get("/wertelisten")
def wertelisten_lesen(conn=Depends(get_conn)):
    from . import wertelisten as wl
    return {"listen": wl.LABELS, **wl.alle(conn)}


@api.post("/wertelisten")
def werteliste_neu(body: dict = Body(...), conn=Depends(get_conn)):
    from . import wertelisten as wl
    # 0.13.0-Fix 4: steuerrelevant auch über die HTTP-Routen pflegbar (Admin-Checkbox sendet es);
    # 0.13.1 (L-12): optionale Begründung landet im Verlauf
    return wl.neu(conn, body.get("liste"), body.get("text"), body.get("gilt_fuer"), body.get("steuerrelevant"),
                  grund=body.get("grund"))


@api.put("/wertelisten/{wid}")
def werteliste_aendern(wid: int, body: dict = Body(...), conn=Depends(get_conn)):
    from . import wertelisten as wl
    return wl.umbenennen(conn, wid, body.get("text"), body.get("gilt_fuer"), body.get("steuerrelevant"),
                         grund=body.get("grund"))


@api.delete("/wertelisten/{wid}")
def werteliste_loeschen(wid: int, body: dict = Body(...), conn=Depends(get_conn)):
    from . import wertelisten as wl
    return wl.loeschen(conn, wid, grund=_grund(body))


# --- Monatsvorgang Mieteingang (B2): offene Monate, Monatsansicht, Bestätigen
@api.get("/mieteingang/offen")
def mieteingang_offen(stand: str | None = None, conn=Depends(get_conn)):
    return core.mieteingang_monate(conn, date.fromisoformat(stand) if stand else None)


@api.get("/mieteingang/{mietverhaeltnis_id}/{periode}")
def mieteingang_monat(mietverhaeltnis_id: int, periode: str, stand: str | None = None, conn=Depends(get_conn)):
    if not re.fullmatch(r"\d{4}-\d{2}", periode):
        raise core.Fehler("periode: YYYY-MM")
    return core.mieteingang_monat(conn, mietverhaeltnis_id, periode, date.fromisoformat(stand) if stand else None)


@api.post("/mieteingang/bestaetigen")
def mieteingang_bestaetigen(body: dict = Body(...), conn=Depends(get_conn)):
    return core.mieteingang_bestaetigen(conn, body)


# --- WEG (B4/B5): Stammdaten, offene Monate, Monatsansicht, Zahlung bestätigen
@api.get("/wege")
def wege(conn=Depends(get_conn)):
    return weg.liste(conn)


@api.post("/wege")
def weg_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return weg.neu(conn, body)


@api.get("/wege/offen")
def weg_offen(stand: str | None = None, conn=Depends(get_conn)):
    return weg.weg_monate(conn, date.fromisoformat(stand) if stand else None)


@api.get("/wege/{wid}")
def weg_detail(wid: int, conn=Depends(get_conn)):
    return weg.detail(conn, wid)


@api.put("/wege/{wid}")
def weg_aendern(wid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return weg.aendern(conn, wid, body)


@api.post("/wege/{wid}/einheiten")
def weg_einheit_neu(wid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return weg.einheit_neu(conn, wid, body)


@api.put("/wege/einheiten/{eid}")
def weg_einheit_aendern(eid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return weg.einheit_aendern(conn, eid, body)


@api.get("/wege/{wid}/soll/{periode}")
def weg_soll_monat(wid: int, periode: str, stand: str | None = None, conn=Depends(get_conn)):
    if not re.fullmatch(r"\d{4}-\d{2}", periode):
        raise core.Fehler("periode: YYYY-MM")
    return weg.soll_monat(conn, wid, periode, date.fromisoformat(stand) if stand else None)


@api.post("/wege/zahlung")
def weg_zahlung_bestaetigen(body: dict = Body(...), conn=Depends(get_conn)):
    return weg.zahlung_bestaetigen(conn, body)


@api.post("/wege/{wid}/sollstellungen")
def weg_soll(wid: int, conn=Depends(get_conn)):
    return weg.soll_erzeugen(conn, wid)


# --- Darlehen / Kreditraten (0.14.0, dritter Turnus)
@api.get("/darlehen")
def darlehen_liste(conn=Depends(get_conn)):
    return darlehen.liste(conn)


@api.post("/darlehen")
def darlehen_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return darlehen.neu(conn, body)


@api.get("/darlehen/offen")
def darlehen_offen(stand: str | None = None, conn=Depends(get_conn)):
    return darlehen.darlehen_monate(conn, date.fromisoformat(stand) if stand else None)


@api.get("/darlehen/{did}")
def darlehen_detail(did: int, conn=Depends(get_conn)):
    return darlehen.detail(conn, did)


@api.put("/darlehen/{did}")
def darlehen_aendern(did: int, body: dict = Body(...), conn=Depends(get_conn)):
    return darlehen.aendern(conn, did, body)


@api.get("/darlehen/{did}/soll/{periode}")
def darlehen_soll_monat(did: int, periode: str, stand: str | None = None, conn=Depends(get_conn)):
    if not re.fullmatch(r"\d{4}-\d{2}", periode):
        raise core.Fehler("periode: YYYY-MM")
    return darlehen.soll_monat(conn, did, periode, date.fromisoformat(stand) if stand else None)


@api.post("/darlehen/rate")
def darlehen_rate_bestaetigen(body: dict = Body(...), conn=Depends(get_conn)):
    return darlehen.rate_bestaetigen(conn, body)


@api.post("/darlehen/{did}/sollstellungen")
def darlehen_soll(did: int, conn=Depends(get_conn)):
    return darlehen.soll_erzeugen(conn, did)


@api.delete("/darlehen/{did}")
def darlehen_loeschen(did: int, body: dict = Body(...), conn=Depends(get_conn)):
    return darlehen.loeschen(conn, did, _grund(body))


# --- Verlauf (B6): Änderungshistorie je Tabelle
@api.get("/verlauf")
def verlauf(tabelle: str, id: int, conn=Depends(get_conn)):
    # 0.13.1 (L-12): Wertelisten-Verlauf im Admin sichtbar; L-46: Soll-Verlauf am Mietverhältnis
    if tabelle not in ("zahlung", "mietverhaeltnis", "vorgang", "kontakt", "objekt", "weg",
                       "werteliste", "sollstellung"):
        raise core.Fehler("tabelle: zahlung|mietverhaeltnis|vorgang|kontakt|objekt|weg|werteliste|sollstellung")
    return core.verlauf(conn, tabelle, id)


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
    return stammdaten.mietanpassung_neu(conn, mid, body)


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
              weg_topf: bool | None = None, topf: bool | None = None,
              von: str | None = None, bis: str | None = None,
              limit: int = 500, offset: int = 0, conn=Depends(get_conn)):
    """0.13.0: `topf=1` = Topf-Menge (Kategorie Erhaltungsrücklage/Vorschuss WEG oder Häkchen),
    `von`/`bis` filtern auf COALESCE(datum_zahlung, datum_rechnung, faellig) — Zeilen ohne Datum
    fallen dann raus. `jahr` leer = alle Jahre."""
    von, bis = exporter.zeitraum(von, bis)
    return core.zahlungen_liste(conn, jahr, kategorie, steuerart, richtung, bezahlt, ausgeblendet,
                                min(limit, 2000), offset, weg_topf=1 if weg_topf else None,
                                topf=1 if topf else None, von=von, bis=bis)


@api.post("/zahlungen")
def zahlung_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return core.zahlung_anlegen(conn, body)


@api.get("/zahlungen/vorschlaege")
def zahlungen_vorschlaege(conn=Depends(get_conn)):
    """Vor `/zahlungen/{zid}` registrieren, sonst fängt die Pfadvariable den Namen ab."""
    return erfassung.vorschlaege(conn)


@api.get("/zahlungen/{zid}")
def zahlung_detail(zid: int, conn=Depends(get_conn)):
    z = core._zahlung_dict(core.zahlung_holen(conn, zid))
    z["vorgangsbuchung"] = core.ist_vorgangsbuchung(conn, core.zahlung_holen(conn, zid))
    z["verlauf"] = core.verlauf(conn, "zahlung", zid)
    z["zuordnungen"] = [dict(r) for r in conn.execute(
        "SELECT u.*, s.periode, s.art FROM zuordnung u JOIN sollstellung s ON s.id=u.sollstellung_id WHERE u.zahlung_id=?", (zid,))]
    z["dokumente"] = [dict(r) for r in conn.execute(
        "SELECT id,titel,dateiname,mime FROM dokument WHERE zuordnung_typ='zahlung' AND zuordnung_id=? AND ausgeblendet=0", (zid,))]
    wz = conn.execute(
        """SELECT s.periode, e.bezeichnung AS einheit, s.hausgeld_cent AS soll_hausgeld_cent,
                  s.ruecklage_cent AS soll_ruecklage_cent,
                  COALESCE(gz.hausgeld, 0) AS gezahlt_hausgeld_cent, COALESCE(gz.ruecklage, 0) AS gezahlt_ruecklage_cent
           FROM weg_zahlung z
           JOIN weg_sollstellung s ON s.id=z.weg_sollstellung_id
           JOIN weg_einheit e ON e.id=s.weg_einheit_id
           LEFT JOIN (SELECT weg_sollstellung_id, SUM(hausgeld_cent) AS hausgeld, SUM(ruecklage_cent) AS ruecklage
                      FROM weg_zahlung GROUP BY weg_sollstellung_id) gz ON gz.weg_sollstellung_id=s.id
           WHERE z.hausgeld_zahlung_id=? OR z.ruecklage_zahlung_id=? LIMIT 1""", (zid, zid)).fetchone()
    if wz:                       # 0.10.2/N2: „gezahlt X von Soll Y“ auch im Buchungsdetail einer WEG-Buchung
        z["weg"] = dict(wz)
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
def zahlung_vorschlaege(zid: int, alle: bool = False, conn=Depends(get_conn)):
    return core.vorschlaege(conn, zid, alle=alle)


@api.post("/zahlungen/{zid}/zuordnung")
def zahlung_zuordnen(zid: int, body: dict = Body(...), conn=Depends(get_conn)):
    core.zuordnen(conn, zid, body.get("zuordnungen") or [], grund=body.get("grund"))
    return zahlung_detail(zid, conn)


# --- Auswertung / Übersicht / Suche
@api.get("/auswertung/{jahr}")
def auswertung_jahr(jahr: int, conn=Depends(get_conn)):
    """Jahreswerte (0.13.0: „Selbst filtern“ entfällt — der Zeitraumfilter lebt in der Buchungsliste)."""
    return auswertung.jahreswerte(conn, jahr)


@api.get("/uebersicht")
def uebersicht(jahr: int | None = None, conn=Depends(get_conn)):
    jahre = auswertung.jahre(conn)
    if jahr is None:
        heute = config.heute().year
        jahr = heute if heute in jahre else (jahre[-1] if jahre else heute)
    mv = []
    for r in conn.execute("SELECT m.id, m.beginn, m.ende, m.faellig_tag, o.bezeichnung AS objekt FROM mietverhaeltnis m "
                          "JOIN objekt o ON o.id=m.objekt_id ORDER BY m.beginn DESC, m.id DESC"):
        a = core.abgleich(conn, r["id"])
        mv.append({"id": r["id"], "mieter": stammdaten.detail(conn, r["id"])["mieter"], "objekt": r["objekt"],
                   "beginn": r["beginn"], "ende": r["ende"], "faellig_tag": r["faellig_tag"],
                   "aktiv": stammdaten._aktiv(r["beginn"], r["ende"]),
                   "status": stammdaten.mv_status(r["beginn"], r["ende"]),
                   "warnung_cent": a["warnung_cent"], "warnung": fmt_cent(a["warnung_cent"]),
                   "rueckstand_cent": a["rueckstand_cent"], "rueckstand": fmt_cent(a["rueckstand_cent"]),
                   "naechste_erwartete": a["naechste_erwartete"]})
    return {"jahr": jahr, "jahre": jahre, "heute": config.heute().isoformat(), "werte": auswertung.jahreswerte(conn, jahr),
            "alle": auswertung.alle_jahre(conn),      # 0.13.1 (Q-1): Dashboard = Gesamtsicht alle Jahre
            "mietverhaeltnisse": mv,
            "vorgaenge": vorgaenge.fristen(conn)}


@api.get("/suche")
def suchen(q: str = "", conn=Depends(get_conn)):
    return suche.suchen(conn, q)


# --- Exporte (Finanz-Export, Vollexport)
def _zeitraum_body(body):
    return exporter.zeitraum(body.get("von"), body.get("bis"))


@api.post("/exporte/finanz")
def export_finanz(body: dict = Body(default={}), conn=Depends(get_conn)):
    von, bis = _zeitraum_body(body)
    r = exporter.finanz_export(conn, von=von, bis=bis)
    return {**r, "download": f"/api/exporte/{r['datei']}"}


@api.post("/exporte/vollexport")
def export_voll(body: dict = Body(default={}), conn=Depends(get_conn)):
    von, bis = _zeitraum_body(body)
    r = exporter.vollexport(conn, von=von, bis=bis)
    return {**r, "download": f"/api/exporte/{r['datei']}"}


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


# --- Anhänge (Kopien an Ticket-Einträgen und Buchungen)
@api.get("/anhaenge/{did}")
def anhang_lesen(did: int, inline: bool = False, conn=Depends(get_conn)):
    r = dokumente.holen(conn, did)
    p = dokumente.pfad(r)
    if not p.is_file():
        raise core.Fehler("Datei nicht gefunden")
    zeigen = inline and r["mime"] in ("image/jpeg", "image/png", "image/webp")
    return FileResponse(p, filename=r["dateiname"], media_type=r["mime"],
                        content_disposition_type="inline" if zeigen else "attachment")


@api.delete("/anhaenge/{did}")
def anhang_loeschen(did: int, body: dict = Body(...), conn=Depends(get_conn)):
    return dokumente.loeschen(conn, did, body.get("grund"))


# --- Ereignisse, Zähler, Zählerstände, Verträge (P5)
@api.get("/ereignisse")
def ereignisse_liste(mietverhaeltnis_id: int | None = None, objekt_id: int | None = None,
                     weg_id: int | None = None, conn=Depends(get_conn)):
    return ereignisse.liste(conn, mietverhaeltnis_id, objekt_id, weg_id)


@api.post("/ereignisse")
def ereignis_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return ereignisse.anlegen(conn, body)


@api.put("/ereignisse/{eid}")
def ereignis_aendern(eid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return ereignisse.aendern(conn, eid, body)


@api.delete("/ereignisse/{eid}")
def ereignis_loeschen(eid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return ereignisse.loeschen(conn, eid, body.get("grund"))


# --- Zähler, Zählerstände, Verträge (P5); Rücklagen-Pflege entfällt (0.13.0: Korrekturen über Ausgaben/Einnahmen)
@api.post("/zaehler")
def zaehler_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return zaehler.zaehler_anlegen(conn, body)


@api.put("/zaehler/{zid}")
def zaehler_aendern(zid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return zaehler.zaehler_aendern(conn, zid, body)


@api.delete("/zaehler/{zid}")
def zaehler_loeschen(zid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return zaehler.zaehler_loeschen(conn, zid, body.get("grund"))


@api.post("/zaehlerstaende")
def zaehlerstand_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return zaehler.stand_anlegen(conn, body)


@api.put("/zaehlerstaende/{sid}")
def zaehlerstand_aendern(sid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return zaehler.stand_aendern(conn, sid, body)


@api.delete("/zaehlerstaende/{sid}")
def zaehlerstand_loeschen(sid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return zaehler.stand_loeschen(conn, sid, body.get("grund"))


@api.post("/vertraege")
def vertrag_neu(body: dict = Body(...), conn=Depends(get_conn)):
    return vertraege.anlegen(conn, body)


@api.put("/vertraege/{vid}")
def vertrag_aendern(vid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return vertraege.aendern(conn, vid, body)


@api.delete("/vertraege/{vid}")
def vertrag_loeschen(vid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return vertraege.loeschen(conn, vid, body.get("grund"))


# --- Löschen mit Schranke (KONZEPT Fixpaket 23.12.2026): Vorschau und DELETE für alle Datensätze
@api.get("/loeschen/{tabelle}/{rid}")
def loeschen_vorschau(tabelle: str, rid: int, conn=Depends(get_conn)):
    return loeschen.vorschau(conn, tabelle, rid)


def _grund(body) -> str:
    return body.get("grund") if isinstance(body, dict) else ""


@api.delete("/kontakte/{kid}")
def kontakt_loeschen(kid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return loeschen.loeschen(conn, "kontakt", kid, _grund(body))


@api.delete("/objekte/{oid}")
def objekt_loeschen(oid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return loeschen.loeschen(conn, "objekt", oid, _grund(body))


@api.delete("/mietverhaeltnisse/{mid}")
def mv_loeschen(mid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return loeschen.loeschen(conn, "mietverhaeltnis", mid, _grund(body))


@api.delete("/mietanpassungen/{aid}")
def mietanpassung_loeschen(aid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return loeschen.loeschen(conn, "mietanpassung", aid, _grund(body))


@api.delete("/sollstellungen/{sid}")
def sollstellung_loeschen(sid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return loeschen.loeschen(conn, "sollstellung", sid, _grund(body))


@api.delete("/vorgaenge/{vid}")
def vorgang_loeschen(vid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return loeschen.loeschen(conn, "vorgang", vid, _grund(body))


@api.delete("/eintraege/{eid}")
def eintrag_loeschen(eid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return loeschen.loeschen(conn, "eintrag", eid, _grund(body))


@api.delete("/zahlungen/{zid}")
def zahlung_loeschen(zid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return loeschen.loeschen(conn, "zahlung", zid, _grund(body))


@api.delete("/wege/{wid}")
def weg_loeschen(wid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return loeschen.loeschen(conn, "weg", wid, _grund(body))


@api.delete("/wege/einheiten/{eid}")
def weg_einheit_loeschen(eid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return loeschen.loeschen(conn, "weg_einheit", eid, _grund(body))


# --- Betrieb / Admin (Dump, Läufe)
@api.get("/betrieb/status")
def betrieb_status():
    return betrieb.betrieb_status()


@api.post("/betrieb/lauf", status_code=202)
def betrieb_lauf(body: dict = Body(...)):
    return betrieb.manuell_starten(str(body.get("lauf", "")))


@api.get("/admin/dump")
def admin_dump_liste():
    return betrieb.dump_liste()


@api.post("/admin/dump")
def admin_dump_jetzt():
    r = betrieb.dump_jetzt()
    return {**r, "download": f"/api/admin/dump/{r['datei']}"}


@api.post("/admin/dump/einspielen")
def admin_dump_einspielen(datei: UploadFile = File(...)):
    return betrieb.dump_einspielen(datei.file)


@api.get("/admin/dump/{name}")
def admin_dump_download(name: str):
    p = betrieb.dump_pfad(name)
    return FileResponse(p, filename=name, media_type="application/vnd.sqlite3", content_disposition_type="attachment")


# --- Vorgänge (Tickets)
@api.get("/vorgaenge")
def vorgaenge_liste(status: str | None = None, kategorie: str | None = None, kontakt_id: int | None = None,
                    tag: str | None = None, q: str | None = None, offen: bool | None = None,
                    conn=Depends(get_conn)):
    return vorgaenge.liste(conn, status, kategorie, kontakt_id, tag, q, offen)


@api.get("/vorgaenge/optionen")
def vorgaenge_optionen(conn=Depends(get_conn)):
    """Kategorien (Tickets) und Arten (Einträge) aus den pflegbaren Wertelisten, alphabetisch (A-106)."""
    from . import wertelisten as wl
    alle = wl.alle(conn)
    return {"status": list(vorgaenge.STATUS),
            "kategorien": [x["text"] for x in alle["vorgang_kategorie"]],
            "arten": [x["text"] for x in alle["eintrag_art"]],
            "richtungen": list(vorgaenge.RICHTUNGEN),
            "tags": vorgaenge.tags_alle(conn)}


@api.get("/vorgaenge/fristen")
def vorgaenge_fristen(stand: str | None = None, conn=Depends(get_conn)):
    return vorgaenge.fristen(conn, date.fromisoformat(stand) if stand else None)


@api.post("/vorgaenge")
async def vorgang_neu(request: Request, conn=Depends(get_conn)):
    """JSON wie bisher; multipart/form-data mit Feldern + `datei` (mehrfach) legt Ticket und Anhänge in einem Schritt an."""
    ctype = request.headers.get("content-type", "")
    if "multipart/form-data" in ctype or "application/x-www-form-urlencoded" in ctype:
        form = await request.form()
        body = {k: form.get(k) for k in ("titel", "kategorie", "frist", "fristhinweis", "beschreibung", "tags",
                                         "status", "richtung")     # 0.13.1 (Q-9): Ticket-Richtung im Formular
                if form.get(k) not in (None, "")}
        for k in ("kontakt_id", "objekt_id"):
            if form.get(k) not in (None, ""):
                body[k] = form.get(k)
        dateien = [(f.file, f.filename or "datei") for f in form.getlist("datei") if getattr(f, "filename", None)]
        return await run_in_threadpool(vorgaenge.anlegen_mit_dateien, conn, body, dateien)
    try:
        body = await request.json()
    except ValueError:
        raise core.Fehler("JSON-Body erwartet")
    if not isinstance(body, dict):
        raise core.Fehler("JSON-Objekt erwartet")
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
def vorgang_anhang(vid: int, datei: UploadFile = File(...), eintrag_id: str = Form(""), conn=Depends(get_conn)):
    """Anhang/Foto hochladen (Zuordnung Vorgang); mit eintrag_id zusätzlich an den Eintrag hängen."""
    vorgaenge.holen(conn, vid)
    name = datei.filename or "datei"
    dok = dokumente.speichern(conn, datei.file, name, "vorgang", vid)
    if eintrag_id:
        e = vorgaenge.eintrag_holen(conn, int(eintrag_id))
        if e["vorgang_id"] != vid:
            raise core.Fehler("Eintrag gehört zu einem anderen Ticket")
        vorgaenge.anhang_zuordnen(conn, e["id"], dok["id"])
    return dok


@api.put("/eintraege/{eid}")
def eintrag_aendern(eid: int, body: dict = Body(...), conn=Depends(get_conn)):
    return vorgaenge.eintrag_aendern(conn, eid, body)


app.include_router(mcp.router)
app.include_router(api)

# PWA zuletzt (greift nur, wenn kein /api-Pfad passt)
if STATIC.is_dir():
    app.mount("/", StaticFiles(directory=STATIC, html=True), name="pwa")
