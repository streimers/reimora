"""Anhänge: Kopien von Fotos/Dateien an Ticket-Einträgen und Buchungs-Belege (Drive bleibt das Dokumentenhirn).

Upload mit sha256, Typprüfung (Endung + Magic Bytes), Ablage Anhaenge/<sha256>.<ext>. Die Tabelle heißt aus
Historie weiter `dokument`; Titel/Kategorie sind nur noch Anzeigehilfen (kein Katalog, kein Index, keine Fakten).
"""
import hashlib
import os
import re
import tempfile
import unicodedata
from pathlib import Path

from . import config
from .core import Fehler
from .db import log_aenderung, tx

ERLAUBT = {
    ".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".heic": "image/heic", ".heif": "image/heif",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
BILD = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")
ZUORDNUNGEN = ("mietverhaeltnis", "zahlung", "vorgang")


def sanitize_name(name: str) -> str:
    n = unicodedata.normalize("NFC", os.path.basename((name or "").replace("\\", "/")))
    n = re.sub(r"[^\w .()\-äöüÄÖÜß]", "_", n, flags=re.UNICODE).strip(" .")
    return (n or "datei")[:120]


def _magic_ok(ext: str, head: bytes) -> bool:
    if ext == ".pdf":
        return head.startswith(b"%PDF-")
    if ext in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if ext in (".heic", ".heif"):       # ISO-BMFF: 4 Byte Länge, 'ftyp', Marke
        return head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis",
                                                      b"mif1", b"msf1")
    if ext == ".xlsx":
        return head.startswith(b"PK\x03\x04")
    return False


def _kategorie(ext: str, zuordnung_typ) -> str:
    if ext in BILD:
        return "Foto"
    return "Beleg" if zuordnung_typ == "zahlung" else "Korrespondenz"


def speichern(conn, fileobj, dateiname, zuordnung_typ=None, zuordnung_id=None, wer="App") -> dict:
    name = sanitize_name(dateiname)
    ext = Path(name).suffix.lower()
    if ext not in ERLAUBT:
        raise Fehler(f"Dateityp {ext or '(keine Endung)'} nicht erlaubt (PDF, JPG, PNG, WebP, HEIC, xlsx)")
    if zuordnung_typ and zuordnung_typ not in ZUORDNUNGEN:
        raise Fehler(f"zuordnung_typ: {ZUORDNUNGEN}")
    ziel_dir = config.anhaenge_dir()
    ziel_dir.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    groesse = 0
    head = b""
    fd, tmp = tempfile.mkstemp(prefix=".upload-", dir=ziel_dir)
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := fileobj.read(1 << 20):
                if not head:
                    head = chunk[:16]
                groesse += len(chunk)
                if groesse > config.MAX_UPLOAD_BYTES:
                    raise Fehler(f"Datei größer als {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
                h.update(chunk)
                out.write(chunk)
        if groesse == 0:
            raise Fehler("Datei ist leer")
        if not _magic_ok(ext, head):
            raise Fehler("Dateiinhalt passt nicht zur Endung")
        sha = h.hexdigest()
        vorhanden = conn.execute("SELECT * FROM dokument WHERE sha256=?", (sha,)).fetchone()
        if vorhanden:
            os.unlink(tmp)
            return {**dict(vorhanden), "duplikat": True}
        rel = f"{sha}{ext}"
        endgueltig = ziel_dir / rel
        os.replace(tmp, endgueltig)
        os.chmod(endgueltig, 0o640)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    with tx(conn):
        cur = conn.execute(
            "INSERT INTO dokument(dateipfad,dateiname,sha256,groesse,mime,titel,kategorie,zuordnung_typ,zuordnung_id) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (rel, name, sha, groesse, ERLAUBT[ext], Path(name).stem, _kategorie(ext, zuordnung_typ),
             zuordnung_typ, zuordnung_id))
        log_aenderung(conn, "dokument", cur.lastrowid, wer, "hochgeladen", name)
    return {**dict(conn.execute("SELECT * FROM dokument WHERE id=?", (cur.lastrowid,)).fetchone()), "duplikat": False}


def holen(conn, did):
    r = conn.execute("SELECT * FROM dokument WHERE id=?", (did,)).fetchone()
    if not r:
        raise Fehler("Anhang nicht gefunden")
    return r


def pfad(r) -> Path:
    p = (config.anhaenge_dir() / r["dateipfad"]).resolve()
    if config.anhaenge_dir().resolve() not in p.parents:
        raise Fehler("Ungültiger Dateipfad")
    return p


def loeschen(conn, did, grund, wer="App"):
    """Anhang echt löschen (Grund Pflicht). Die Datei geht nur weg, wenn keine andere Zeile denselben sha256 nutzt."""
    if not (grund or "").strip():
        raise Fehler("Löschen braucht einen Grund")
    r = holen(conn, did)
    datei = pfad(r)
    geteilt = conn.execute("SELECT 1 FROM dokument WHERE sha256=? AND id<>? LIMIT 1", (r["sha256"], did)).fetchone()
    datei_entfernt = False
    temp = None
    if not geteilt and datei.is_file():
        fd, name = tempfile.mkstemp(prefix=".delete-", dir=datei.parent)
        os.close(fd)
        os.unlink(name)
        temp = Path(name)
        os.replace(datei, temp)
        datei_entfernt = True
    try:
        with tx(conn):
            for x in conn.execute("SELECT eintrag_id FROM eintrag_anhang WHERE dokument_id=?", (did,)).fetchall():
                log_aenderung(conn, "eintrag", x["eintrag_id"], wer, "Anhang gelöscht", grund, {"dokument_id": did})
            conn.execute("DELETE FROM eintrag_anhang WHERE dokument_id=?", (did,))
            for x in conn.execute("SELECT id FROM zahlung WHERE beleg_dokument_id=?", (did,)).fetchall():
                conn.execute("UPDATE zahlung SET beleg_dokument_id=NULL WHERE id=?", (x["id"],))
                log_aenderung(conn, "zahlung", x["id"], wer, "Beleg gelöscht", grund, {"beleg_dokument_id": did})
            log_aenderung(conn, "dokument", did, wer, "gelöscht", grund, dict(r))
            conn.execute("DELETE FROM dokument WHERE id=?", (did,))
    except BaseException:
        if temp and temp.exists():
            os.replace(temp, datei)
        raise
    if temp:
        temp.unlink(missing_ok=True)
    return {"ok": True, "id": did, "datei_entfernt": datei_entfernt}
