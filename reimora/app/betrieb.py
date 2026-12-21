"""Betrieb im Add-on: nächtlicher Dump, Einweg-Spiegel nach Drive, Drive-Eingang, Lauf-Status, Fehlermeldung, Scheduler.

Zeiten (Europe/Berlin): Dump 03:00 → danach Spiegel; Drive-Eingang 03:20. Verpasste Läufe holt der Scheduler nach.
Nie überschreiben/löschen: Dumps werden nur nach 14 Stück gekürzt (eigene Dateien), Drive wird nur beschrieben,
der Eingang legt Dateien unter neuem Namen an (name-2.pdf) und lässt Drive unangetastet.
Nicht gespiegelt: .geheim, Datenbank, Eingang (Pfadfilter hier + Test).
"""
import asyncio
import hashlib
import json
import logging
import mimetypes
import os
import sqlite3
import tempfile
import threading
import urllib.request
from datetime import date, datetime, time as dtime
from pathlib import Path

from . import config, dokumente, google
from .core import Fehler
from .db import connect, get_setting, log_aenderung, tx

log = logging.getLogger("reimora.betrieb")

DUMP_ZEIT = dtime(3, 0)
EINGANG_ZEIT = dtime(3, 20)
DUMPS_BEHALTEN = 14
SPIEGEL_ORDNER_STANDARD = "Reimora"
EINGANG_ORDNER_STANDARD = "Reimora-Eingang"
SPIEGEL_WURZELN = ("Dokumente", "Exporte", "Fotos", "Backup")      # alles andere bleibt lokal
LAEUFE = ("dump", "spiegel", "eingang")

_lock = threading.Lock()          # ein Lauf zur Zeit (auch Knopf „jetzt“ + Scheduler)
_status_lock = threading.Lock()


# ---------------------------------------------------------------- Status
def _status_pfad() -> Path:
    return config.geheim_dir() / "lauf-status.json"


def status_lesen() -> dict:
    try:
        return json.loads(_status_pfad().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"laeufe": {}}


def _json_schreiben(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, p)


def webhook_senden(lauf: str, zeit: str, meldung: str) -> str:
    """POST {lauf, zeit, meldung} an die HA-Webhook-URL. Fehler nur loggen, nie werfen."""
    url = config.ha_webhook_url()
    if not url:
        return "keine URL"
    try:
        req = urllib.request.Request(url, json.dumps({"lauf": lauf, "zeit": zeit, "meldung": meldung}).encode(),
                                     {"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            erg = f"gesendet (HTTP {r.status})"
    except Exception as e:                       # noqa: BLE001 — Meldekanal darf den Lauf nie kippen
        erg = f"Fehler: {type(e).__name__}"
    log.info("HA-Webhook %s: %s", lauf, erg)
    return erg


def lauf_melden(lauf: str, ok: bool, meldung: str) -> dict:
    zeit = config.jetzt().isoformat(timespec="microseconds")
    eintrag = {"zeit": zeit, "tag": config.heute().isoformat(), "ok": ok, "meldung": meldung}
    if not ok:
        eintrag["webhook"] = webhook_senden(lauf, zeit, meldung)
    with _status_lock:
        d = status_lesen()
        d.setdefault("laeufe", {})[lauf] = eintrag
        d.update({"zeit": zeit, "lauf": lauf, "ok": ok, "meldung": meldung})
        _json_schreiben(_status_pfad(), d)
    (log.info if ok else log.error)("Lauf %s: %s — %s", lauf, "ok" if ok else "FEHLER", meldung)
    return eintrag


def betrieb_status() -> dict:
    """Für GET /api/betrieb/status: letzte Läufe + Fehlerliste (roter Hinweis in der App)."""
    d = status_lesen().get("laeufe", {})
    fehler = [{"lauf": k, "zeit": v.get("zeit"), "meldung": v.get("meldung")} for k, v in d.items() if not v.get("ok")]
    return {"laeufe": d, "fehler": fehler,
            "schalter": {"dump": config.dump_aktiv(), "spiegel": config.spiegel_aktiv() and config.google_aktiv(),
                         "eingang": config.google_aktiv()}}


# ---------------------------------------------------------------- Dump
def dump_erstellen(quelle: Path | None = None, ziel_dir: Path | None = None, tag: date | None = None) -> Path:
    """Konsistenter SQLite-Dump (Backup-API), danach integrity_check; alte Dumps über 14 Stück entfernen."""
    quelle = Path(quelle or config.db_path())
    ziel_dir = Path(ziel_dir or config.backup_dir())
    ziel_dir.mkdir(parents=True, exist_ok=True)
    name = f"reimora-{(tag or config.heute()).strftime('%Y%m%d')}.sqlite"
    ziel = ziel_dir / name
    tmp = ziel_dir / f".{name}.tmp"
    tmp.unlink(missing_ok=True)
    src = sqlite3.connect(quelle, timeout=30)
    dst = sqlite3.connect(tmp)
    try:
        src.backup(dst)
        dst.commit()
        res = dst.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        dst.close()
        src.close()
    if res != "ok":
        tmp.unlink(missing_ok=True)
        raise Fehler(f"Dump: integrity_check meldet {res[:200]}")
    os.chmod(tmp, 0o640)
    os.replace(tmp, ziel)
    alle = sorted(p for p in ziel_dir.glob("reimora-????????.sqlite") if p.is_file())
    for alt in alle[:-DUMPS_BEHALTEN]:
        alt.unlink(missing_ok=True)
    return ziel


def lauf_dump(tag: date | None = None) -> str:
    p = dump_erstellen(tag=tag)
    return f"Dump {p.name} ({p.stat().st_size // 1024} kB), integrity_check ok"


# ---------------------------------------------------------------- Spiegel
def spiegel_pfad_erlaubt(rel: str) -> bool:
    """rel = Pfad relativ zu /share/reimora (mit /). Nur die vier Wurzeln, nichts Verstecktes."""
    teile = [t for t in rel.replace("\\", "/").split("/") if t]
    if not teile or teile[0] not in SPIEGEL_WURZELN:
        return False
    return not any(t.startswith(".") or t in ("Datenbank", "Eingang") for t in teile)


def _spiegel_dateien(basis: Path) -> list[tuple[str, Path]]:
    out = []
    for wurzel in SPIEGEL_WURZELN:
        w = basis / wurzel
        if not w.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(w, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for fn in sorted(filenames):
                p = Path(dirpath) / fn
                rel = p.relative_to(basis).as_posix()
                if spiegel_pfad_erlaubt(rel) and p.is_file() and not p.is_symlink():
                    out.append((rel, p))
    return out


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while c := f.read(1 << 20):
            h.update(c)
    return h.hexdigest()


def lauf_spiegel() -> str:
    conn = connect()
    try:
        wurzel_name = get_setting(conn, "drive_spiegel_ordner", SPIEGEL_ORDNER_STANDARD)
    finally:
        conn.close()
    basis = config.data_dir()
    stand_pfad = config.geheim_dir() / "spiegel-stand.json"
    try:
        stand = json.loads(stand_pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stand = {}
    if stand.get("wurzel_name") != wurzel_name:
        stand = {"wurzel_name": wurzel_name, "ordner": {}, "dateien": {}}
    wurzel_id = stand["ordner"].get("") or google.ordner_sicherstellen(wurzel_name)
    stand["ordner"][""] = wurzel_id

    def ordner_id(rel_dir: str) -> str:
        if rel_dir in stand["ordner"]:
            return stand["ordner"][rel_dir]
        eltern, _, name = rel_dir.rpartition("/")
        fid = google.ordner_sicherstellen(name, ordner_id(eltern) if eltern else wurzel_id)
        stand["ordner"][rel_dir] = fid
        return fid

    def hochladen(p, name, rel_dir, drive_id, mime):
        try:
            return google.hochladen(p, name, ordner_id(rel_dir), drive_id, mime)
        except google.GoogleFehler as ex:
            if drive_id and "HTTP 404" in str(ex):          # in Drive entfernt → neu anlegen (nie löschen)
                return google.hochladen(p, name, ordner_id(rel_dir), None, mime)
            raise

    neu = geaendert = gleich = fehler = 0
    fehltexte = []
    for rel, p in _spiegel_dateien(basis):
        try:
            st = p.stat()
            e = stand["dateien"].get(rel)
            if e and e.get("groesse") == st.st_size and e.get("mtime") == int(st.st_mtime):
                gleich += 1
                continue
            sha = _sha(p)
            if e and e.get("sha256") == sha:
                e.update(groesse=st.st_size, mtime=int(st.st_mtime))
                gleich += 1
                continue
            rel_dir, _, name = rel.rpartition("/")
            mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
            fid = hochladen(p, name, rel_dir, e["drive_id"] if e else None, mime)
            stand["dateien"][rel] = {"drive_id": fid, "sha256": sha, "groesse": st.st_size, "mtime": int(st.st_mtime)}
            if e:
                geaendert += 1
            else:
                neu += 1
        except (google.GoogleFehler, OSError) as ex:
            fehler += 1
            if len(fehltexte) < 3:
                fehltexte.append(f"{rel}: {ex}")
    _json_schreiben(stand_pfad, stand)
    zusammen = f"Spiegel: {neu} neu, {geaendert} geändert, {gleich} unverändert"
    _json_schreiben(config.geheim_dir() / "spiegel-letzte.json",
                    {"zeit": config.jetzt().isoformat(timespec="seconds"), "text": zusammen, "neu": neu,
                     "geaendert": geaendert, "unveraendert": gleich, "fehler": fehler, "fehltexte": fehltexte})
    if fehler:
        raise Fehler(f"{zusammen}, {fehler} Fehler: " + "; ".join(fehltexte))
    return zusammen


# ---------------------------------------------------------------- Drive-Eingang
def _freier_name(d: Path, conn, name: str) -> str:
    """name.pdf → name-2.pdf, name-3.pdf …; nie überschreiben (Datei und Tabelle prüfen)."""
    stamm, ext = os.path.splitext(name)
    kandidat, n = name, 1
    while (d / kandidat).exists() or conn.execute("SELECT 1 FROM eingang WHERE dateiname=?", (kandidat,)).fetchone():
        n += 1
        kandidat = f"{stamm}-{n}{ext}"
    return kandidat


def lauf_eingang() -> str:
    conn = connect()
    try:
        ordner_name = get_setting(conn, "drive_eingang_ordner", EINGANG_ORDNER_STANDARD)
        fid = google.ordner_sicherstellen(ordner_name)
        dateien = [f for f in google.liste(f"'{fid}' in parents and trashed=false")
                   if f["mimeType"] != google.ORDNER_MIME]
        d = config.eingang_dir()
        d.mkdir(parents=True, exist_ok=True)
        neu = bekannt = uebersprungen = 0
        hinweise = []
        for f in dateien:
            if conn.execute("SELECT 1 FROM eingang WHERE drive_datei_id=?", (f["id"],)).fetchone():
                bekannt += 1
                continue
            name = dokumente.sanitize_name(f["name"])
            ext = Path(name).suffix.lower()
            if ext not in dokumente.ERLAUBT:
                uebersprungen += 1
                hinweise.append(f"{name}: Dateityp nicht erlaubt, bleibt in Drive")
                continue
            if int(f.get("size") or 0) > config.MAX_UPLOAD_BYTES:
                uebersprungen += 1
                hinweise.append(f"{name}: größer als 25 MB, bleibt in Drive")
                continue
            fd, tmp = tempfile.mkstemp(prefix=".drive-", dir=d)
            os.close(fd)
            try:
                google.herunterladen(f["id"], tmp)
                with open(tmp, "rb") as fh:
                    head = fh.read(16)
                if not dokumente._magic_ok(ext, head):
                    uebersprungen += 1
                    hinweise.append(f"{name}: Inhalt passt nicht zur Endung, bleibt in Drive")
                    continue
                sha, groesse = _sha(Path(tmp)), Path(tmp).stat().st_size
                mime = dokumente.ERLAUBT[ext]
                gleiche = conn.execute("SELECT id FROM eingang WHERE sha256=? AND drive_datei_id IS NULL", (sha,)).fetchone()
                if gleiche:                         # schon im Eingang (z. B. Upload): nur die Drive-Herkunft vermerken
                    with tx(conn):
                        conn.execute("UPDATE eingang SET drive_datei_id=? WHERE id=?", (f["id"], gleiche["id"]))
                    bekannt += 1
                    continue
                dok = conn.execute("SELECT id FROM dokument WHERE sha256=?", (sha,)).fetchone()
                if dok:                             # Dokument existiert schon: nichts anlegen, Quelle als erledigt vermerken
                    with tx(conn):
                        conn.execute("INSERT INTO eingang(dateiname,anzeigename,sha256,groesse,mime,herkunft,status,ziel,drive_datei_id) "
                                     "VALUES (?,?,?,?,?,'Ordner','erledigt',?,?)",
                                     (f"drive-{f['id']}", name, sha, groesse, mime, f"dokument:{dok['id']}", f["id"]))
                    bekannt += 1
                    continue
                ziel_name = _freier_name(d, conn, name)
                while True:                         # atomar ohne Überschreiben (link schlägt bei vorhandenem Ziel fehl)
                    try:
                        os.link(tmp, d / ziel_name)
                        break
                    except FileExistsError:
                        ziel_name = _freier_name(d, conn, ziel_name)
                os.chmod(d / ziel_name, 0o640)
                with tx(conn):
                    cur = conn.execute("INSERT INTO eingang(dateiname,anzeigename,sha256,groesse,mime,herkunft,drive_datei_id) "
                                       "VALUES (?,?,?,?,?,'Ordner',?)", (ziel_name, name, sha, groesse, mime, f["id"]))
                    log_aenderung(conn, "eingang", cur.lastrowid, "Drive", "abgeholt", name)
                neu += 1
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
        text = f"Eingang: {neu} neu, {bekannt} bekannt, {uebersprungen} übersprungen"
        if hinweise:
            text += " — " + "; ".join(hinweise[:3])
        return text
    finally:
        conn.close()


# ---------------------------------------------------------------- Läufe
def ausfuehren(lauf: str, manuell: bool = False) -> dict:
    """Einen Lauf ausführen und Status/Meldung schreiben. Fehler im Lauf werden gemeldet, nicht geworfen."""
    if lauf not in LAEUFE:
        raise Fehler(f"lauf: {LAEUFE}")
    if not _lock.acquire(blocking=False):
        raise Fehler("Es läuft gerade ein anderer Betriebslauf")
    try:
        try:
            if lauf == "dump":
                if not config.dump_aktiv() and not manuell:
                    return lauf_melden("dump", True, "übersprungen (dump_aktiv=false)")
                text = lauf_dump()
            elif lauf == "spiegel":
                if not (config.spiegel_aktiv() and config.google_aktiv()) and not manuell:
                    return lauf_melden("spiegel", True, "übersprungen (spiegel_aktiv/google_aktiv aus)")
                text = lauf_spiegel()
            else:
                if not config.google_aktiv() and not manuell:
                    return lauf_melden("eingang", True, "übersprungen (google_aktiv=false)")
                text = lauf_eingang()
            return lauf_melden(lauf, True, text)
        except Exception as e:                       # noqa: BLE001 — jeder Fehler wird gemeldet, nie verschluckt
            msg = str(e) if isinstance(e, Fehler) else f"{type(e).__name__}: {e}"
            return lauf_melden(lauf, False, msg[:500])
    finally:
        _lock.release()


def manuell_starten(lauf: str) -> dict:
    """Knopf „jetzt ausführen“: im Hintergrund (NPM-Timeout), Ergebnis steht danach im Status."""
    if lauf not in LAEUFE:
        raise Fehler(f"lauf: {LAEUFE}")
    if _lock.locked():
        raise Fehler("Es läuft gerade ein anderer Betriebslauf")

    def _t():
        try:
            ausfuehren(lauf, manuell=True)
        except Fehler:
            pass
    threading.Thread(target=_t, name=f"betrieb-{lauf}", daemon=True).start()
    return {"gestartet": lauf}


def _faellig(lauf: str, jetzt: datetime) -> bool:
    soll = EINGANG_ZEIT if lauf == "eingang" else DUMP_ZEIT
    if jetzt.time() < soll:
        return False
    return status_lesen().get("laeufe", {}).get(lauf, {}).get("tag") != jetzt.date().isoformat()


def tick(jetzt: datetime | None = None) -> list[str]:
    """Ein Scheduler-Schritt: fällige Läufe der Reihe nach (dump → spiegel → eingang). Gibt gelaufene Namen zurück."""
    jetzt = jetzt or config.jetzt()
    gelaufen = []
    for lauf in LAEUFE:
        if _faellig(lauf, jetzt):
            try:
                ausfuehren(lauf)
                gelaufen.append(lauf)
            except Fehler:
                break                                  # anderer Lauf aktiv → nächste Minute
    return gelaufen


async def scheduler():
    """Läuft als asyncio-Task im Prozess (ein Worker): alle 60 s prüfen, Läufe im Thread ausführen."""
    log.info("Scheduler gestartet (Dump 03:00 + Spiegel, Eingang 03:20, Europe/Berlin)")
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:                               # noqa: BLE001
            log.exception("Scheduler-Schritt fehlgeschlagen")
        await asyncio.sleep(60)
