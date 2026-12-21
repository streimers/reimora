"""Eingang: Puffer für Unsortiertes. Wege: als Dokument ablegen · an Vorgang anhängen · neuer Vorgang daraus ·
liegen lassen. Import-Dateien (xlsx-Import) sind nur ansehen/herunterladen."""
import hashlib
import os
import tempfile
from pathlib import Path

from . import config, dokumente, vorgaenge
from .core import Fehler
from .db import log_aenderung, tx

BILD = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")


def _sha(p: Path) -> tuple[str, int]:
    h, n = hashlib.sha256(), 0
    with open(p, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def _herkunft(name: str) -> str:
    return "Import" if name.startswith("import-") else "Ordner"


def scannen(conn):
    """Dateien im Ordner Eingang/ registrieren, die noch nicht in der Tabelle stehen (z. B. per Netzwerkfreigabe)."""
    d = config.eingang_dir()
    if not d.is_dir():
        return
    bekannt = {r["dateiname"] for r in conn.execute("SELECT dateiname FROM eingang")}
    for p in sorted(d.iterdir()):
        if not p.is_file() or p.name.startswith(".") or p.name in bekannt:
            continue
        ext = p.suffix.lower()
        mime = dokumente.ERLAUBT.get(ext)
        if not mime:
            continue                       # unbekannte Typen bleiben unsichtbar liegen
        sha, n = _sha(p)
        with tx(conn):
            conn.execute("INSERT INTO eingang(dateiname,anzeigename,sha256,groesse,mime,herkunft) VALUES (?,?,?,?,?,?)",
                         (p.name, dokumente.sanitize_name(p.name), sha, n, mime, _herkunft(p.name)))


def hochladen(conn, fileobj, dateiname, wer="App") -> dict:
    """Datei in Eingang/ ablegen (Typ, Größe, Magic Bytes wie Dokumente); Name = <sha256-Anfang>-<Name>."""
    name = dokumente.sanitize_name(dateiname)
    ext = Path(name).suffix.lower()
    if ext not in dokumente.ERLAUBT:
        raise Fehler(f"Dateityp {ext or '(keine Endung)'} nicht erlaubt (PDF, JPG, PNG, WebP, HEIC, xlsx)")
    d = config.eingang_dir()
    d.mkdir(parents=True, exist_ok=True)
    h, n, head = hashlib.sha256(), 0, b""
    fd, tmp = tempfile.mkstemp(prefix=".upload-", dir=d)
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := fileobj.read(1 << 20):
                head = head or chunk[:16]
                n += len(chunk)
                if n > config.MAX_UPLOAD_BYTES:
                    raise Fehler("Datei größer als 25 MB")
                h.update(chunk)
                out.write(chunk)
        if n == 0:
            raise Fehler("Datei ist leer")
        if not dokumente._magic_ok(ext, head):
            raise Fehler("Dateiinhalt passt nicht zur Endung")
        sha = h.hexdigest()
        vorhanden = conn.execute("SELECT * FROM eingang WHERE sha256=? AND status='offen'", (sha,)).fetchone()
        if vorhanden:
            os.unlink(tmp)
            return {**dict(vorhanden), "duplikat": True}
        ziel_name = f"{sha[:12]}-{name}"
        n_alt = 1       # Name schon vergeben (z. B. erledigter Satz derselben Datei) → eigener Name, nie überschreiben
        while conn.execute("SELECT 1 FROM eingang WHERE dateiname=?", (ziel_name,)).fetchone() or (d / ziel_name).exists():
            n_alt += 1
            ziel_name = f"{sha[:12]}-{n_alt}-{name}"
        os.replace(tmp, d / ziel_name)
        os.chmod(d / ziel_name, 0o640)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    with tx(conn):
        cur = conn.execute("INSERT INTO eingang(dateiname,anzeigename,sha256,groesse,mime,herkunft) "
                           "VALUES (?,?,?,?,?,'Upload')", (ziel_name, name, sha, n, dokumente.ERLAUBT[ext]))
        log_aenderung(conn, "eingang", cur.lastrowid, wer, "hochgeladen", name)
    return {**dict(conn.execute("SELECT * FROM eingang WHERE id=?", (cur.lastrowid,)).fetchone()), "duplikat": False}


def liste(conn, status="offen") -> list[dict]:
    scannen(conn)
    return [dict(r) for r in conn.execute(
        "SELECT * FROM eingang WHERE status=? ORDER BY id DESC", (status,))]


def holen(conn, eid):
    r = conn.execute("SELECT * FROM eingang WHERE id=?", (eid,)).fetchone()
    if not r:
        raise Fehler("Eingang nicht gefunden")
    return r


def pfad(r) -> Path:
    d = config.eingang_dir().resolve()
    p = (d / r["dateiname"]).resolve()
    if d not in p.parents:
        raise Fehler("Ungültiger Dateipfad")
    return p


def _pruefen_offen(r):
    if r["herkunft"] == "Import":
        raise Fehler("Import-Dateien lassen sich nur ansehen und herunterladen")
    if r["status"] != "offen":
        raise Fehler("Eingang bereits bearbeitet")


def _ablegen(conn, r, titel, kategorie, datum, zuordnung_typ, zuordnung_id, wer):
    """Datei als Dokument speichern (sha256-Ablage); Eingang-Kopie erst nach Erfolg entfernen."""
    p = pfad(r)
    if not p.is_file():
        raise Fehler("Datei nicht gefunden")
    with open(p, "rb") as f:
        dok = dokumente.speichern(conn, f, r["anzeigename"], titel or None, kategorie, datum or None,
                                  zuordnung_typ, zuordnung_id, wer)
    return p, dok


def _erledigt(conn, r, p, ziel, wer):
    with tx(conn):
        conn.execute("UPDATE eingang SET status='erledigt', ziel=? WHERE id=?", (ziel, r["id"]))
        log_aenderung(conn, "eingang", r["id"], wer, "bearbeitet", ziel)
    p.unlink(missing_ok=True)       # Inhalt liegt unter gleichem sha256 in Dokumente/


def als_dokument(conn, eid, titel=None, kategorie="Sonstiges", datum=None, wer="App") -> dict:
    r = holen(conn, eid)
    _pruefen_offen(r)
    p, dok = _ablegen(conn, r, titel, kategorie, datum, None, None, wer)
    _erledigt(conn, r, p, f"dokument:{dok['id']}", wer)
    return {"dokument": dok}


def an_vorgang(conn, eid, vorgang_id, art=None, richtung=None, text=None, wer="App") -> dict:
    r = holen(conn, eid)
    _pruefen_offen(r)
    vorgaenge.holen(conn, vorgang_id)
    kat = "Foto" if Path(r["anzeigename"]).suffix.lower() in BILD else "Korrespondenz"
    p, dok = _ablegen(conn, r, None, kat, None, "vorgang", vorgang_id, wer)
    e = vorgaenge.eintrag_anlegen(conn, vorgang_id, {"art": art or "Dokument", "richtung": richtung,
                                                      "text": text or r["anzeigename"], "dokument_ids": [dok["id"]]}, wer)
    _erledigt(conn, r, p, f"vorgang:{vorgang_id}", wer)
    return {"dokument": dok, "eintrag": e}


def neuer_vorgang(conn, eid, felder: dict, wer="App") -> dict:
    r = holen(conn, eid)
    _pruefen_offen(r)
    felder = {**felder}
    felder.setdefault("titel", Path(r["anzeigename"]).stem)
    v = vorgaenge.anlegen(conn, felder, wer)
    out = an_vorgang(conn, eid, v["id"], wer=wer)
    return {"vorgang": vorgaenge.detail(conn, v["id"]), **out}
