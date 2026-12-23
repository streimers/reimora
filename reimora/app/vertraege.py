"""Verträge je Objekt: reine Info-Liste (keine Erinnerungen, keine Beträge)."""
from .core import Fehler, _iso
from . import suche
from .db import log_aenderung, tx

ARTEN = ("Versicherung", "Finanzierung", "Energie", "Hausverwaltung", "Sonstiges")
FELDER = ("art", "bezeichnung", "partner_kontakt_id", "beginn", "ende", "kuendigungsfrist", "verweis", "notiz")


def _text(v):
    return v.strip() or None if isinstance(v, str) else v


def _werte(conn, roh: dict) -> dict:
    w = {k: roh.get(k) for k in FELDER}
    if w["art"] not in ARTEN:
        raise Fehler(f"art: {', '.join(ARTEN)}")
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
    r = conn.execute("SELECT * FROM vertrag WHERE id=?", (vid,)).fetchone()
    if not r:
        raise Fehler("Vertrag nicht gefunden")
    return r


def detail(conn, vid) -> dict:
    r = conn.execute("SELECT v.*, k.name AS partner FROM vertrag v LEFT JOIN kontakt k ON k.id=v.partner_kontakt_id "
                     "WHERE v.id=?", (vid,)).fetchone()
    if not r:
        raise Fehler("Vertrag nicht gefunden")
    return dict(r)


def fuer_objekt(conn, oid) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT v.*, k.name AS partner FROM vertrag v LEFT JOIN kontakt k ON k.id=v.partner_kontakt_id "
        "WHERE v.objekt_id=? ORDER BY v.art, v.beginn, v.id", (oid,))]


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
            log_aenderung(conn, "vertrag", vid, wer, "geändert", body.get("grund"), {k: alt[k] for k in neu})
            suche.reindex_vertrag(conn, vid)
    return detail(conn, vid)


def loeschen(conn, vid, grund, wer="App") -> dict:
    alt = _holen(conn, vid)
    if not (grund or "").strip():
        raise Fehler("Löschen braucht einen Grund")
    with tx(conn):
        conn.execute("DELETE FROM vertrag WHERE id=?", (vid,))
        log_aenderung(conn, "vertrag", vid, wer, "gelöscht", grund.strip(), dict(alt))
        suche._del(conn, "vertrag", vid)
    return {"ok": True, "id": vid}
