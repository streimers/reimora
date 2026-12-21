"""Dokumente: Upload mit sha256, Typprüfung (Endung + Magic Bytes), Ablage Dokumente/<sha256>.<ext>."""
import hashlib
import os
import re
import tempfile
import unicodedata
from pathlib import Path

from . import config, suche
from .core import Fehler
from .db import log_aenderung, tx

ERLAUBT = {
    ".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".heic": "image/heic", ".heif": "image/heif",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
KATEGORIEN = ("Mietvertrag", "Rechnung", "Beleg", "Kontoauszug", "Steuer", "Versicherung", "Finanzierung",
              "WEG", "Nebenkosten", "Energieausweis", "Übergabe", "Korrespondenz", "Foto", "Sonstiges")
ZUORDNUNGEN = ("vertrag", "mietverhaeltnis", "zahlung", "vorgang", "nebenkosten")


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


def speichern(conn, fileobj, dateiname, titel=None, kategorie="Sonstiges", datum=None,
              zuordnung_typ=None, zuordnung_id=None, wer="App") -> dict:
    name = sanitize_name(dateiname)
    ext = Path(name).suffix.lower()
    if ext not in ERLAUBT:
        raise Fehler(f"Dateityp {ext or '(keine Endung)'} nicht erlaubt (PDF, JPG, PNG, WebP, HEIC, xlsx)")
    if kategorie not in KATEGORIEN:
        raise Fehler(f"kategorie: {KATEGORIEN}")
    if zuordnung_typ and zuordnung_typ not in ZUORDNUNGEN:
        raise Fehler(f"zuordnung_typ: {ZUORDNUNGEN}")
    if datum:
        from .core import _iso
        datum = _iso(datum, "datum")
    ziel_dir = config.dokumente_dir()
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
                    raise Fehler("Datei größer als 25 MB")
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
    text_stand = None
    if ext == ".pdf":              # nur Textebene prüfen (kein Modell, kein OCR); Fehler dürfen den Upload nie kippen
        from . import fakten
        text_stand = fakten.text_stand_ermitteln(endgueltig)[0]
    with tx(conn):
        cur = conn.execute(
            "INSERT INTO dokument(dateipfad,dateiname,sha256,groesse,mime,titel,kategorie,datum,zuordnung_typ,zuordnung_id,text_stand) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (rel, name, sha, groesse, ERLAUBT[ext], (titel or Path(name).stem).strip(), kategorie, datum,
             zuordnung_typ, zuordnung_id, text_stand))
        log_aenderung(conn, "dokument", cur.lastrowid, wer, "hochgeladen", name)
        suche.reindex_dokument(conn, cur.lastrowid)
    return {**dict(conn.execute("SELECT * FROM dokument WHERE id=?", (cur.lastrowid,)).fetchone()), "duplikat": False}


def holen(conn, did):
    r = conn.execute("SELECT * FROM dokument WHERE id=?", (did,)).fetchone()
    if not r:
        raise Fehler("Dokument nicht gefunden")
    return r


def pfad(r) -> Path:
    p = (config.dokumente_dir() / r["dateipfad"]).resolve()
    if config.dokumente_dir().resolve() not in p.parents:
        raise Fehler("Ungültiger Dateipfad")
    return p


def liste(conn, kategorie=None, ausgeblendet=False, limit=500, offset=0, mit_gesamt=False):
    w, p = [], []
    if kategorie:
        w.append("kategorie=?"); p.append(kategorie)
    if not ausgeblendet:
        w.append("ausgeblendet=0")
    from_sql = "FROM dokument" + (" WHERE " + " AND ".join(w) if w else "")
    gesamt = conn.execute("SELECT COUNT(*) " + from_sql, p).fetchone()[0] if mit_gesamt else None
    sql = "SELECT * " + from_sql + " ORDER BY COALESCE(datum, erstellt) DESC, id DESC LIMIT ? OFFSET ?"
    daten = [dict(r) for r in conn.execute(sql, (*p, limit, offset))]
    return {"daten": daten, "gesamt": gesamt} if mit_gesamt else daten


def ausblenden(conn, did, grund, wer="App"):
    if not (grund or "").strip():
        raise Fehler("Ausblenden braucht einen Grund")
    holen(conn, did)
    with tx(conn):
        conn.execute("UPDATE dokument SET ausgeblendet=1 WHERE id=?", (did,))
        log_aenderung(conn, "dokument", did, wer, "ausgeblendet", grund)
        suche.reindex_dokument(conn, did)     # Datei bleibt im Ordner
    return dict(holen(conn, did))


def einblenden(conn, did, wer="App"):
    r = holen(conn, did)
    if r["ausgeblendet"]:
        with tx(conn):
            conn.execute("UPDATE dokument SET ausgeblendet=0 WHERE id=?", (did,))
            log_aenderung(conn, "dokument", did, wer, "eingeblendet")
            suche.reindex_dokument(conn, did)
    return dict(holen(conn, did))


def loeschen(conn, did, grund, wer="App"):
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
            eintraege = [x["eintrag_id"] for x in conn.execute(
                "SELECT eintrag_id FROM eintrag_anhang WHERE dokument_id=?", (did,))]
            for eid in eintraege:
                log_aenderung(conn, "eintrag", eid, wer, "Dokument gelöscht", grund, {"dokument_id": did})
            conn.execute("DELETE FROM eintrag_anhang WHERE dokument_id=?", (did,))
            zahlungen = [x["id"] for x in conn.execute(
                "SELECT id FROM zahlung WHERE beleg_dokument_id=?", (did,))]
            for zid in zahlungen:
                conn.execute("UPDATE zahlung SET beleg_dokument_id=NULL WHERE id=?", (zid,))
                log_aenderung(conn, "zahlung", zid, wer, "Beleg gelöscht", grund, {"beleg_dokument_id": did})
            conn.execute("DELETE FROM dokument_fakt WHERE dokument_id=?", (did,))
            log_aenderung(conn, "dokument", did, wer, "gelöscht", grund, dict(r))
            conn.execute("DELETE FROM dokument WHERE id=?", (did,))
            suche.reindex_dokument(conn, did)
    except BaseException:
        if temp and temp.exists():
            os.replace(temp, datei)
        raise
    if temp:
        temp.unlink(missing_ok=True)
    return {"ok": True, "id": did, "datei_entfernt": datei_entfernt}
