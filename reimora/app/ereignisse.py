"""Ereignisse (Chronik): Einzug, Jahresabrechnung, Auszug, Sonstiges am Mietverhältnis; Jahresversammlung am Objekt.
Dokumentation, keine Tickets. Das Ereignis verweist auf Buchung (zahlung_id) und Mietanpassung (mietanpassung_id),
ändert sie aber beim Ändern/Löschen nie."""
import re
import sqlite3

from . import core, suche
from .core import Fehler, _iso
from .db import log_aenderung, tx

ARTEN_MV = ("Einzug", "Jahresabrechnung", "Auszug", "Sonstiges")
ARTEN_OBJEKT = ("Jahresversammlung",)
FELDER = ("datum", "titel", "notiz", "verweis", "jahr", "betrag_cent", "kaution_datum", "kaution_cent", "zahlung_id")
_NUR_BEI = {                      # Feld → Arten, bei denen es gesetzt sein darf
    "jahr": ("Jahresabrechnung",), "betrag_cent": ("Jahresabrechnung",),
    "kaution_datum": ("Einzug", "Auszug"), "kaution_cent": ("Einzug", "Auszug"),
    "zahlung_id": ("Jahresabrechnung", "Auszug"),
}
_LEER = (None, "")


def _ganz(v, feld):
    if isinstance(v, bool):
        raise Fehler(f"{feld}: ganze Zahl erwartet")
    if isinstance(v, int):
        return v
    if isinstance(v, str) and re.fullmatch(r"[+-]?\d+", v.strip()):
        return int(v.strip())
    raise Fehler(f"{feld}: ganze Zahl erwartet")


def _text(v):
    return v.strip() or None if isinstance(v, str) else v


def _werte(conn, art: str, roh: dict) -> dict:
    """Prüft/normalisiert die Feldwerte für `art` (vollständig, vor jeder Schreiboperation)."""
    w = {k: roh.get(k) for k in FELDER}
    for k in ("titel", "notiz", "verweis"):
        w[k] = _text(w[k])
    w["datum"] = _iso(w["datum"], "datum", pflicht=True)
    for k, arten in _NUR_BEI.items():
        if w[k] in _LEER:
            w[k] = None
        elif art not in arten:
            raise Fehler(f"{k}: nicht für Art {art!r} (nur {', '.join(arten)})")
    if w["kaution_datum"] is not None:
        w["kaution_datum"] = _iso(w["kaution_datum"], "kaution_datum")
    if w["jahr"] is not None:
        w["jahr"] = _ganz(w["jahr"], "jahr")
        if not 1990 <= w["jahr"] <= 2100:
            raise Fehler("jahr: 1990–2100")
    if art == "Jahresabrechnung" and w["jahr"] is None:
        raise Fehler("jahr fehlt (Abrechnungsjahr)")
    if w["betrag_cent"] is not None:
        w["betrag_cent"] = _ganz(w["betrag_cent"], "betrag_cent")      # Nachzahlung +, Guthaben −
    if w["kaution_cent"] is not None:
        w["kaution_cent"] = _ganz(w["kaution_cent"], "kaution_cent")
        if w["kaution_cent"] < 0:
            raise Fehler("kaution_cent: darf nicht negativ sein")
    if w["zahlung_id"] is not None:
        w["zahlung_id"] = _ganz(w["zahlung_id"], "zahlung_id")
        if not conn.execute("SELECT 1 FROM zahlung WHERE id=?", (w["zahlung_id"],)).fetchone():
            raise Fehler("zahlung_id: Buchung nicht gefunden")
    if art == "Sonstiges" and not w["titel"]:
        raise Fehler("titel fehlt (Pflicht bei Sonstiges)")
    return w


def _anpassung_pruefen(conn, mid: int, a) -> dict:
    if not isinstance(a, dict):
        raise Fehler("anpassung: Objekt {ab_monat, grundmiete?, stellplatz?, kueche?, nebenkosten_vz?, grund?} erwartet")
    ab = str(a.get("ab_monat") or "")[:7]
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", ab):
        raise Fehler("ab_monat: YYYY-MM")
    if conn.execute("SELECT 1 FROM mietanpassung WHERE mietverhaeltnis_id=? AND ab_monat=?", (mid, ab)).fetchone():
        raise Fehler(f"Für {ab} gibt es schon eine Mietanpassung")
    mv = conn.execute("SELECT * FROM mietverhaeltnis WHERE id=?", (mid,)).fetchone()
    anp = conn.execute("SELECT * FROM mietanpassung WHERE mietverhaeltnis_id=? ORDER BY ab_monat", (mid,)).fetchall()
    aktuell = core._betraege_fuer(mv, anp, ab)            # was für den Zielmonat bisher gilt
    from .stammdaten import _cent_feld
    cents = {}
    for feld, art in (("grundmiete", "Miete"), ("stellplatz", "Stellplatz"), ("kueche", "Küche"),
                      ("nebenkosten_vz", "Nebenkosten-VZ")):
        cents[feld] = _cent_feld(a, feld) if a.get(feld) not in _LEER else aktuell[art]
        if cents[feld] < 0:
            raise Fehler(f"{feld}: darf nicht negativ sein")
    return {"ab_monat": ab, **cents, "grund": _text(a.get("grund"))}


def _bezug(conn, body: dict):
    mid, oid = body.get("mietverhaeltnis_id") or None, body.get("objekt_id") or None
    if (mid is None) == (oid is None):
        raise Fehler("Genau ein Bezug: mietverhaeltnis_id ODER objekt_id")
    if mid is not None:
        mid = _ganz(mid, "mietverhaeltnis_id")
        if not conn.execute("SELECT 1 FROM mietverhaeltnis WHERE id=?", (mid,)).fetchone():
            raise Fehler("mietverhaeltnis_id: Mietverhältnis nicht gefunden")
    else:
        oid = _ganz(oid, "objekt_id")
        if not conn.execute("SELECT 1 FROM objekt WHERE id=?", (oid,)).fetchone():
            raise Fehler("objekt_id: Objekt nicht gefunden")
    return mid, oid


def anlegen(conn, body: dict, wer="App") -> dict:
    art = body.get("art")
    if art not in ARTEN_MV + ARTEN_OBJEKT:
        raise Fehler(f"art: {', '.join(ARTEN_MV + ARTEN_OBJEKT)}")
    mid, oid = _bezug(conn, body)
    if art in ARTEN_OBJEKT and mid is not None:
        raise Fehler(f"{art} gehört ans Objekt (objekt_id), nicht ans Mietverhältnis")
    if art in ARTEN_MV and oid is not None:
        raise Fehler(f"{art} gehört ans Mietverhältnis (mietverhaeltnis_id), nicht ans Objekt")
    w = _werte(conn, art, body)
    anp = None
    if body.get("anpassung") not in _LEER:
        if art != "Jahresabrechnung":
            raise Fehler("anpassung: nur bei Jahresabrechnung")
        anp = _anpassung_pruefen(conn, mid, body["anpassung"])
    try:
        with tx(conn):
            cols = {"mietverhaeltnis_id": mid, "objekt_id": oid, "art": art, **w}
            cur = conn.execute(f"INSERT INTO ereignis({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", tuple(cols.values()))
            eid = cur.lastrowid
            if anp:
                c2 = conn.execute(
                    "INSERT INTO mietanpassung(mietverhaeltnis_id,ab_monat,grundmiete_cent,stellplatz_cent,kueche_cent,"
                    "nebenkosten_vz_cent,grund) VALUES (?,?,?,?,?,?,?)",
                    (mid, anp["ab_monat"], anp["grundmiete"], anp["stellplatz"], anp["kueche"], anp["nebenkosten_vz"], anp["grund"]))
                conn.execute("UPDATE ereignis SET mietanpassung_id=? WHERE id=?", (c2.lastrowid, eid))
                log_aenderung(conn, "mietverhaeltnis", mid, wer, "mietanpassung", anp["grund"],
                              {"ab_monat": anp["ab_monat"], "ereignis_id": eid})
            log_aenderung(conn, "ereignis", eid, wer, "angelegt")
            suche.reindex_ereignis(conn, eid)
    except sqlite3.IntegrityError as e:
        raise Fehler(f"Ereignis nicht gespeichert: {e}")
    out = detail(conn, eid)
    if anp:
        try:
            out["sollstellungen"] = core.sollstellungen_erzeugen(conn, mid, wer=wer)
        except Exception as e:           # Ereignis + Anpassung bleiben; Soll-Nachzug über das Sollstellen-Werkzeug wiederholbar
            out["sollstellungen_fehler"] = str(e)
    return out


def _holen(conn, eid):
    r = conn.execute("SELECT * FROM ereignis WHERE id=?", (eid,)).fetchone()
    if not r:
        raise Fehler("Ereignis nicht gefunden")
    return r


def detail(conn, eid) -> dict:
    return dict(_holen(conn, eid))


def aendern(conn, eid, body: dict, wer="App") -> dict:
    alt = _holen(conn, eid)
    for k in ("art", "mietverhaeltnis_id", "objekt_id"):
        if k in body and body[k] not in _LEER and body[k] != alt[k]:
            raise Fehler(f"{k} lässt sich nicht ändern (löschen und neu anlegen)")
    if body.get("anpassung") not in _LEER:
        raise Fehler("anpassung: nur beim Anlegen; Miete im Mietverhältnis ändern")
    roh = {k: (body[k] if k in body else alt[k]) for k in FELDER}
    w = _werte(conn, alt["art"], roh)
    neu = {k: v for k, v in w.items() if alt[k] != v}
    if neu:
        with tx(conn):
            conn.execute(f"UPDATE ereignis SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), eid))
            log_aenderung(conn, "ereignis", eid, wer, "geändert", body.get("grund"), {k: alt[k] for k in neu})
            suche.reindex_ereignis(conn, eid)
    return detail(conn, eid)


def loeschen(conn, eid, grund, wer="App") -> dict:
    alt = _holen(conn, eid)
    if not (grund or "").strip():
        raise Fehler("Löschen braucht einen Grund")
    with tx(conn):
        conn.execute("DELETE FROM ereignis WHERE id=?", (eid,))      # Buchung/Mietanpassung bleiben bestehen
        log_aenderung(conn, "ereignis", eid, wer, "gelöscht", grund.strip(), dict(alt))
        suche._del(conn, "ereignis", eid)
    return {"ok": True, "id": eid}


def liste(conn, mietverhaeltnis_id=None, objekt_id=None) -> list[dict]:
    where, par = [], []
    if mietverhaeltnis_id is not None:
        where.append("mietverhaeltnis_id=?"); par.append(mietverhaeltnis_id)
    if objekt_id is not None:
        where.append("objekt_id=?"); par.append(objekt_id)
    sql = "SELECT * FROM ereignis" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY datum DESC, id DESC"
    return [dict(r) for r in conn.execute(sql, par)]


def fuer_mietverhaeltnis(conn, mid):
    return liste(conn, mietverhaeltnis_id=mid)


def fuer_objekt(conn, oid):
    return liste(conn, objekt_id=oid)
