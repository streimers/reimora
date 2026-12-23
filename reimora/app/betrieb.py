"""Betrieb im Add-on: Dump (nächtlich + Knopf), Dump einspielen, automatische Exporte, Lauf-Status, Fehlermeldung, Scheduler.

Zeiten (Europe/Berlin): Dump täglich 03:00; Export monatlich am 1. um 03:00 direkt nach dem Dump (Finanz-Export + Vollexport,
im Januar zusätzlich der Jahres-Finanz-Export des Vorjahres). Verpasste Läufe holt der Scheduler nach.
Die Offsite-Kopie nach Google Drive macht nicht die App, sondern ein Hermes-Cronjob (KONZEPT 22.12.).
Nie überschreiben/löschen: Dumps werden nur nach 14 Stück gekürzt (eigene Dateien), Exporte bleiben alle erhalten,
`vor-restore-*` bleibt dauerhaft liegen.
"""
import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import urllib.request
from datetime import datetime, time as dtime
from pathlib import Path

from . import config, db, exporter, suche
from .core import Fehler
from .db import connect

log = logging.getLogger("reimora.betrieb")

DUMP_ZEIT = dtime(3, 0)
EXPORT_ZEIT = dtime(3, 0)
DUMPS_BEHALTEN = 14
LAEUFE = ("dump", "export")      # Reihenfolge = Ausführungsreihenfolge im Scheduler
DUMP_NAME = re.compile(r"(reimora|vor-restore)-\d{8}-\d{6}(-\d+)?\.sqlite|reimora-\d{8}\.sqlite")
SQLITE_KOPF = b"SQLite format 3\x00"
PFLICHT_TABELLEN = {"zahlung", "objekt", "kontakt", "mietverhaeltnis", "vorgang", "eintrag", "einstellung", "aenderung", "session"}
# Altlasten aus 0.3.x (Google, Hermes, Spiegel): werden beim Start entfernt, lauf-status.json bleibt
OBSOLETE_GEHEIM = ("google_token.json", "google_pending.json", "client_secret.json", "hermes.json", "hermes-ca.crt",
                   "spiegel-stand.json", "spiegel-letzte.json")

_lock = threading.Lock()          # ein Lauf zur Zeit (Knopf „jetzt“, Scheduler, Einspielen)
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


def lauf_melden(lauf: str, ok: bool, meldung: str, jetzt: datetime | None = None) -> dict:
    jetzt = jetzt or config.jetzt()
    zeit = jetzt.isoformat(timespec="microseconds")
    eintrag = {"zeit": zeit, "tag": jetzt.date().isoformat(), "ok": ok, "meldung": meldung}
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
    """Für GET /api/betrieb/status: letzte Läufe + Fehlerliste (roter Hinweis). Nur bekannte Läufe zählen."""
    d = {k: v for k, v in status_lesen().get("laeufe", {}).items() if k in LAEUFE}
    fehler = [{"lauf": k, "zeit": v.get("zeit"), "meldung": v.get("meldung")} for k, v in d.items() if not v.get("ok")]
    return {"laeufe": d, "fehler": fehler, "schalter": {"dump": config.dump_aktiv(), "export": config.export_aktiv()}}


# ---------------------------------------------------------------- Dump
def _dump_name(praefix: str, zeit: datetime, ziel_dir: Path) -> str:
    basis = f"{praefix}-{zeit:%Y%m%d-%H%M%S}"
    name, n = f"{basis}.sqlite", 1
    while (ziel_dir / name).exists():            # nie überschreiben (zwei Dumps in derselben Sekunde)
        n += 1
        name = f"{basis}-{n}.sqlite"
    return name


def dump_erstellen(quelle: Path | None = None, ziel_dir: Path | None = None, zeit: datetime | None = None,
                   praefix: str = "reimora") -> Path:
    """Konsistenter SQLite-Dump (Backup-API), danach integrity_check; alte reimora-Dumps über 14 Stück entfernen."""
    quelle = Path(quelle or config.db_path())
    ziel_dir = Path(ziel_dir or config.backup_dir())
    ziel_dir.mkdir(parents=True, exist_ok=True)
    name = _dump_name(praefix, zeit or config.jetzt(), ziel_dir)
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
    if praefix == "reimora":
        alle = sorted(p for p in ziel_dir.glob("reimora-*.sqlite") if p.is_file())
        for alt in alle[:-DUMPS_BEHALTEN]:
            alt.unlink(missing_ok=True)
    return ziel


def dump_jetzt() -> dict:
    """Knopf „Dump jetzt“ (synchron; die Datenbank ist klein)."""
    if not _lock.acquire(blocking=False):
        raise Fehler("Es läuft gerade ein anderer Betriebslauf")
    try:
        p = dump_erstellen()
    finally:
        _lock.release()
    return {"datei": p.name, "groesse": p.stat().st_size}


def dump_liste() -> list[dict]:
    d = config.backup_dir()
    if not d.is_dir():
        return []
    out = [{"datei": p.name, "groesse": p.stat().st_size,
            "zeit": datetime.fromtimestamp(p.stat().st_mtime, config.TZ).isoformat(timespec="seconds"),
            "download": f"/api/admin/dump/{p.name}"}
           for p in d.glob("*.sqlite") if p.is_file() and DUMP_NAME.fullmatch(p.name)]
    return sorted(out, key=lambda x: (x["zeit"], x["datei"]), reverse=True)


def dump_pfad(name: str) -> Path:
    """Nur Dateien aus Backup/ mit bekanntem Namensmuster (kein Pfad, kein Punkt-Präfix)."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name or "") or not DUMP_NAME.fullmatch(name):
        raise Fehler("Dump nicht gefunden")
    p = config.backup_dir() / name
    if not p.is_file():
        raise Fehler("Dump nicht gefunden")
    return p


def lauf_dump(jetzt: datetime | None = None) -> str:
    p = dump_erstellen(zeit=jetzt)
    return f"Dump {p.name} ({p.stat().st_size // 1024} kB), integrity_check ok"


def _dump_pruefen(pfad: Path) -> tuple[int, dict]:
    """Prüft eine hochgeladene Datei; gibt (user_version, Zeilen je Kerntabelle) zurück oder wirft Fehler."""
    with open(pfad, "rb") as f:
        if f.read(16) != SQLITE_KOPF:
            raise Fehler("Das ist keine SQLite-Datei")
    try:
        c = sqlite3.connect(pfad, timeout=10)
    except sqlite3.Error as e:
        raise Fehler(f"Datei nicht lesbar: {e}") from None
    try:
        try:
            res = c.execute("PRAGMA integrity_check").fetchone()[0]
            tabellen = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            version = c.execute("PRAGMA user_version").fetchone()[0]
        except sqlite3.Error as e:
            raise Fehler(f"Datei nicht lesbar: {e}") from None
        if res != "ok":
            raise Fehler(f"integrity_check meldet {res[:200]}")
        fehlt = sorted(PFLICHT_TABELLEN - tabellen)
        if fehlt:
            raise Fehler("Kein Reimora-Dump (Tabellen fehlen: " + ", ".join(fehlt) + ")")
        neueste = db.neueste_version()
        if version < 2 or version > neueste:
            raise Fehler(f"Schema-Version {version} wird nicht unterstützt (erlaubt 2 bis {neueste}); "
                         + ("der Dump stammt von einer neueren Version" if version > neueste else "zu alt"))
        zeilen = {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                  for t in ("zahlung", "objekt", "kontakt", "mietverhaeltnis", "vorgang", "eintrag")}
        return version, zeilen
    finally:
        c.close()


def dump_einspielen(fileobj, wer: str = "App") -> dict:
    """Hochgeladenen Dump prüfen, Ist-Stand als Backup/vor-restore-*.sqlite sichern, dann einspielen.

    Die Datenbankdatei wird nicht ausgetauscht, sondern per SQLite-Backup-API überschrieben (offene Verbindungen bleiben
    gültig). Sitzungen des Ist-Stands werden danach wieder eingetragen, ältere Dumps werden migriert."""
    if not _lock.acquire(blocking=False):
        raise Fehler("Es läuft gerade ein anderer Betriebslauf")
    tmp = None
    try:
        d = config.backup_dir()
        d.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".einspielen-", suffix=".sqlite", dir=d)
        tmp = Path(name)
        n = 0
        with os.fdopen(fd, "wb") as out:
            while chunk := fileobj.read(1 << 20):
                n += len(chunk)
                if n > config.MAX_DUMP_BYTES:
                    raise Fehler(f"Datei größer als {config.MAX_DUMP_BYTES // (1024 * 1024)} MB")
                out.write(chunk)
        if n == 0:
            raise Fehler("Datei ist leer")
        version, zeilen = _dump_pruefen(tmp)
        sicherung = dump_erstellen(praefix="vor-restore")
        live = connect()
        try:
            sessions = [tuple(r) for r in live.execute("SELECT token_hash, erstellt, zuletzt, laeuft_ab FROM session")]
        finally:
            live.close()
        src = sqlite3.connect(tmp)
        dst = sqlite3.connect(config.db_path(), timeout=30)
        try:
            src.backup(dst)
        except sqlite3.Error as e:
            raise Fehler(f"Einspielen fehlgeschlagen, Ist-Stand unverändert ({e}); Sicherung: {sicherung.name}") from None
        finally:
            src.close()
            dst.close()
        c = connect()
        try:
            neu = db.migrate(c)
            c.execute("BEGIN IMMEDIATE")
            c.execute("DELETE FROM session")
            c.executemany("INSERT OR REPLACE INTO session(token_hash,erstellt,zuletzt,laeuft_ab) VALUES (?,?,?,?)", sessions)
            suche.rebuild(c)
            c.execute("COMMIT")
        finally:
            c.close()
        altlasten_bereinigen()
        meldung = (f"Dump eingespielt (Schema v{version}" + (f", migriert auf v{neu}" if neu != version else "") + "); "
                   f"vorher gesichert als {sicherung.name}")
        log.warning("%s (%s)", meldung, wer)
        return {"ok": True, "meldung": meldung, "sicherung": sicherung.name, "version": neu, "zeilen": zeilen}
    finally:
        if tmp:
            for suffix in ("", "-wal", "-shm", "-journal"):
                Path(str(tmp) + suffix).unlink(missing_ok=True)
        _lock.release()


# ---------------------------------------------------------------- Altlasten (Umbau 1)
def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while c := f.read(1 << 20):
            h.update(c)
    return h.hexdigest()


def altlasten_bereinigen() -> dict:
    """Entfernt, was Umbau 1 nicht mehr kennt: Dokumente/ und Eingang/ (nur Dateien ohne passende dokument-Zeile per sha256),
    leeres Fotos/, Google-/Hermes-/Spiegel-Reste in .geheim/ und unbekannte Läufe im Status. Idempotent; Fehler werden nur geloggt."""
    erg = {"dateien": 0, "behalten": 0, "ordner": [], "geheim": [], "laeufe": []}
    basis = config.data_dir()
    conn = connect()
    try:
        bekannt = {r[0] for r in conn.execute("SELECT sha256 FROM dokument")}
    finally:
        conn.close()
    for ordner in ("Dokumente", "Eingang"):
        d = basis / ordner
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            try:
                if p.is_file() and not p.is_symlink():
                    if _sha(p) in bekannt:
                        erg["behalten"] += 1
                    else:
                        p.unlink()
                        erg["dateien"] += 1
            except OSError as e:
                log.warning("Altlast %s nicht entfernt: %s", p, e)
        for sub in sorted((x for x in d.rglob("*") if x.is_dir()), reverse=True):
            try:
                sub.rmdir()
            except OSError:
                pass
        try:
            d.rmdir()
            erg["ordner"].append(ordner)
        except OSError:
            log.warning("Ordner %s bleibt (nicht leer)", d)
    try:
        (basis / "Fotos").rmdir()
        erg["ordner"].append("Fotos")
    except OSError:
        pass
    g = config.geheim_dir()
    for name in OBSOLETE_GEHEIM:
        try:
            (g / name).unlink()
            erg["geheim"].append(name)
        except FileNotFoundError:
            pass
        except OSError as e:
            log.warning("%s nicht entfernt: %s", name, e)
    with _status_lock:
        st = status_lesen()
        alt = [k for k in st.get("laeufe", {}) if k not in LAEUFE]
        if alt:
            for k in alt:
                del st["laeufe"][k]
            if st.get("lauf") not in LAEUFE:
                for k in ("zeit", "lauf", "ok", "meldung"):
                    st.pop(k, None)
            _json_schreiben(_status_pfad(), st)
            erg["laeufe"] = alt
    if erg["dateien"] or erg["ordner"] or erg["geheim"] or erg["laeufe"]:
        log.info("Altlasten bereinigt: %s", erg)
    return erg


# ---------------------------------------------------------------- Export-Lauf
def lauf_export(jetzt: datetime | None = None, monat: bool = True) -> str:
    """Finanz-Export + Vollexport (alles); im Januar zusätzlich der Jahres-Finanz-Export des Vorjahres."""
    jetzt = jetzt or config.jetzt()
    conn = connect()
    try:
        teile = [exporter.finanz_export(conn, name=exporter.dateiname("Finanz-export", jetzt, monat=monat)),
                 exporter.vollexport(conn, name=exporter.dateiname("Vollexport", jetzt, monat=monat))]
        if jetzt.month == 1 and monat:
            j = jetzt.year - 1
            teile.append(exporter.finanz_export(conn, name=exporter.dateiname("Finanz-export", zusatz=f"{j}-jahresabschluss"),
                                                von=f"{j}-01-01", bis=f"{j}-12-31"))
    finally:
        conn.close()
    return "Export: " + ", ".join(f"{t['datei']} ({t['groesse'] // 1024} kB, {t['zeilen']} Zeilen)" for t in teile)


# ---------------------------------------------------------------- Läufe
def ausfuehren(lauf: str, manuell: bool = False, jetzt: datetime | None = None) -> dict:
    """Einen Lauf ausführen und Status/Meldung schreiben. Fehler im Lauf werden gemeldet, nicht geworfen."""
    if lauf not in LAEUFE:
        raise Fehler(f"lauf: {LAEUFE}")
    if not _lock.acquire(blocking=False):
        raise Fehler("Es läuft gerade ein anderer Betriebslauf")
    try:
        try:
            if lauf == "dump":
                if not config.dump_aktiv() and not manuell:
                    return lauf_melden("dump", True, "übersprungen (dump_aktiv=false)", jetzt)
                text = lauf_dump(jetzt)
            else:
                if not config.export_aktiv() and not manuell:
                    return lauf_melden("export", True, "übersprungen (export_aktiv=false)", jetzt)
                text = lauf_export(jetzt, monat=not manuell)
            return lauf_melden(lauf, True, text, jetzt)
        except Exception as e:                       # noqa: BLE001 — jeder Fehler wird gemeldet, nie verschluckt
            msg = str(e) if isinstance(e, Fehler) else f"{type(e).__name__}: {e}"
            return lauf_melden(lauf, False, msg[:500], jetzt)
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
    letzter = status_lesen().get("laeufe", {}).get(lauf, {}).get("tag") or ""
    if lauf == "dump":
        return jetzt.time() >= DUMP_ZEIT and letzter != jetzt.date().isoformat()
    # export: einmal je Monat, am 1. ab 03:00; ein verpasster Monat wird nachgeholt, sobald ein Lauf bekannt ist
    # (ohne bisherigen Lauf, z. B. nach dem Update, wartet er auf den nächsten 1.)
    if letzter[:7] == jetzt.strftime("%Y-%m"):
        return False
    if not letzter:
        return jetzt.day == 1 and jetzt.time() >= EXPORT_ZEIT
    return jetzt.day > 1 or jetzt.time() >= EXPORT_ZEIT


def tick(jetzt: datetime | None = None) -> list[str]:
    """Ein Scheduler-Schritt: fällige Läufe der Reihe nach (dump → export). Gibt gelaufene Namen zurück."""
    jetzt = jetzt or config.jetzt()
    gelaufen = []
    for lauf in LAEUFE:
        if _faellig(lauf, jetzt):
            try:
                ausfuehren(lauf, jetzt=jetzt)
                gelaufen.append(lauf)
            except Fehler:
                break                                  # anderer Lauf aktiv → nächste Minute
    return gelaufen


async def scheduler():
    """Läuft als asyncio-Task im Prozess (ein Worker): alle 60 s prüfen, Läufe im Thread ausführen."""
    log.info("Scheduler gestartet (Dump täglich 03:00, Export am 1. des Monats 03:00, Europe/Berlin)")
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:                               # noqa: BLE001
            log.exception("Scheduler-Schritt fehlgeschlagen")
        await asyncio.sleep(60)
