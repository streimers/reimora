"""Verträge je Objekt: reine Info-Liste (keine Erinnerungen, keine Beträge).

Vertragsart ist eine pflegbare Werteliste (A-106, 0.11.0): Speicherung als art_id, Anzeige bleibt Text.
"""
from .core import Fehler, _iso
from . import suche
from .db import log_aenderung, tx

FELDER = ("art", "bezeichnung", "partner_kontakt_id", "beginn", "ende", "kuendigungsfrist", "verweis", "notiz")
_SEL = ("SELECT v.*, k.name AS partner, wa.text AS art FROM vertrag v "
        "LEFT JOIN kontakt k ON k.id=v.partner_kontakt_id LEFT JOIN werteliste wa ON wa.id=v.art_id")


def _text(v):
    return v.strip() or None if isinstance(v, str) else v


def _werte(conn, roh: dict) -> dict:
    from . import wertelisten
    w = {k: roh.get(k) for k in FELDER}
    w["art_id"] = wertelisten.id_aus_text(conn, "vertrag_art", w["art"])
    del w["art"]
    w["bezeichnung"] = _text(w["bezeichnung"])
    if not w["bezeichnung"]:
        raise Fehler("bezeichnung fehlt")
    for k in ("kuendigungsfrist", "verweis", "notiz"):
        w[k] = _text(w[k])
    w["beginn"] = _iso(w["beginn"], "beginn")
    w["ende"] = _iso(w["ende"], "ende")
    if w["beginn"] and w["ende"] and w["ende"] < w["beginn"]:
        raise Fehler("ende liegt vor beginn")
    if w["partner_kontakt_id"] in (None, ""):
        w["partner_kontakt_id"] = None
    elif not conn.execute("SELECT 1 FROM kontakt WHERE id=?", (w["partner_kontakt_id"],)).fetchone():
        raise Fehler("partner_kontakt_id: Kontakt nicht gefunden")
    return w


def _holen(conn, vid):
    r = conn.execute(_SEL + " WHERE v.id=?", (vid,)).fetchone()     # art als Text (A-106)
    if not r:
        raise Fehler("Vertrag nicht gefunden")
    return r


def detail(conn, vid) -> dict:
    r = conn.execute(_SEL + " WHERE v.id=?", (vid,)).fetchone()
    if not r:
        raise Fehler("Vertrag nicht gefunden")
    return dict(r)


def fuer_objekt(conn, oid) -> list[dict]:
    return [dict(r) for r in conn.execute(_SEL + " WHERE v.objekt_id=? ORDER BY wa.text, v.beginn, v.id", (oid,))]


def anlegen(conn, body: dict, wer="App") -> dict:
    oid = body.get("objekt_id")
    if not oid or not conn.execute("SELECT 1 FROM objekt WHERE id=?", (oid,)).fetchone():
        raise Fehler("objekt_id: Objekt nicht gefunden")
    w = _werte(conn, body)
    with tx(conn):
        cur = conn.execute(f"INSERT INTO vertrag(objekt_id,{','.join(w)}) VALUES (?,{','.join('?' * len(w))})", (oid, *w.values()))
        log_aenderung(conn, "vertrag", cur.lastrowid, wer, "angelegt")
        suche.reindex_vertrag(conn, cur.lastrowid)
    return detail(conn, cur.lastrowid)


def aendern(conn, vid, body: dict, wer="App") -> dict:
    alt = _holen(conn, vid)
    if body.get("objekt_id") not in (None, "", alt["objekt_id"]):
        raise Fehler("objekt_id lässt sich nicht ändern (löschen und neu anlegen)")
    w = _werte(conn, {k: (body[k] if k in body else alt[k]) for k in FELDER})
    neu = {k: v for k, v in w.items() if alt[k] != v}
    if neu:
        with tx(conn):
            conn.execute(f"UPDATE vertrag SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), vid))
            log_aenderung(conn, "vertrag", vid, wer, "geändert", body.get("grund"),
                          {("art" if k == "art_id" else k): alt[k] for k in neu})
            suche.reindex_vertrag(conn, vid)
    return detail(conn, vid)


def loeschen(conn, vid, grund, wer="App") -> dict:
    from . import loeschen as _l
    return _l.loeschen(conn, "vertrag", vid, grund, wer)
