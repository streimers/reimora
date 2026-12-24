"""Erhaltungsrücklage: manuell gepflegte Bewegungen (Anfangsbestand, Einzahlung, Entnahme, Zins — A-106).

Die laufenden Zuführungen aus dem Hausgeld kommen weiter automatisch aus den Buchungen der Kategorie
`Erhaltungsrücklage` (auswertung.py); hier stehen nur die Ergänzungen von Hand. Vorzeichen: positiv = Zugang,
negativ = Abgang (nie 0). Ändern/Löschen mit Verlauf (aenderung), wie bei Ereignissen.
Art (Rücklagenart) ist eine pflegbare Werteliste (0.11.0): Speicherung als art_id, Anzeige bleibt Text.
"""
import re
import sqlite3

from .core import Fehler, _iso
from .db import log_aenderung, tx
from .money import fmt_cent, parse_cent

FELDER = ("jahr", "datum", "art", "betrag_cent", "notiz")
_SEL = ("SELECT b.*, wa.text AS art FROM ruecklage_bewegung b "
        "LEFT JOIN werteliste wa ON wa.id=b.art_id")


def _text(v):
    return v.strip() or None if isinstance(v, str) else v


def _jahr(v):
    if isinstance(v, bool) or v in (None, ""):
        raise Fehler("jahr fehlt")
    if isinstance(v, str) and not re.fullmatch(r"\d{4}", v.strip()):
        raise Fehler("jahr: vierstellige Zahl erwartet")
    try:
        j = int(v)
    except (TypeError, ValueError):
        raise Fehler("jahr: vierstellige Zahl erwartet")
    if not 1990 <= j <= 2100:
        raise Fehler("jahr: 1990–2100")
    return j


def _cent(roh: dict, alt=None):
    """`betrag` (Text/Euro, z. B. '-20,00') oder `betrag_cent` (ganze Cent)."""
    if roh.get("betrag_cent") not in (None, ""):
        v = roh["betrag_cent"]
        if isinstance(v, bool) or not (isinstance(v, int) or (isinstance(v, str) and re.fullmatch(r"[+-]?\d+", v.strip()))):
            raise Fehler("betrag_cent: ganze Zahl erwartet")
        c = int(v)
    elif roh.get("betrag") not in (None, ""):
        try:
            c = parse_cent(roh["betrag"])
        except ValueError as e:
            raise Fehler(f"betrag: {e}")
    elif alt is not None:
        c = alt
    else:
        raise Fehler("betrag fehlt")
    if c == 0:
        raise Fehler("Betrag darf nicht 0 sein (positiv = Zugang, negativ = Abgang)")
    return c


def _werte(conn, roh: dict, alt=None) -> dict:
    """Prüft/normalisiert vollständig (vor jeder Schreiboperation). `alt`: bestehende Zeile (Ändern)."""
    from . import wertelisten
    def wert(k):
        return roh.get(k) if (k in roh or alt is None) else alt[k]

    w = {"jahr": _jahr(wert("jahr")), "datum": _iso(wert("datum"), "datum"), "notiz": _text(wert("notiz"))}
    w["art_id"] = wertelisten.id_aus_text(conn, "ruecklage_art", wert("art"))
    w["betrag_cent"] = _cent(roh, alt["betrag_cent"] if alt is not None else None)
    return w


def _holen(conn, rid):
    r = conn.execute(_SEL + " WHERE b.id=?", (rid,)).fetchone()
    if not r:
        raise Fehler("Rücklagen-Bewegung nicht gefunden")
    return r


def _dict(r) -> dict:
    d = dict(r)
    d["betrag"] = fmt_cent(r["betrag_cent"])
    return d


def detail(conn, rid) -> dict:
    return _dict(_holen(conn, rid))


def liste(conn, jahr=None) -> list[dict]:
    sql, par = _SEL, ()
    if jahr not in (None, ""):
        sql, par = _SEL + " WHERE b.jahr=?", (int(jahr),)
    return [_dict(r) for r in conn.execute(sql + " ORDER BY b.jahr, COALESCE(b.datum, ''), b.id", par)]


def anlegen(conn, body: dict, wer="App") -> dict:
    w = _werte(conn, body)
    try:
        with tx(conn):
            cur = conn.execute(f"INSERT INTO ruecklage_bewegung({','.join(w)}) VALUES ({','.join('?' * len(w))})",
                               tuple(w.values()))
            log_aenderung(conn, "ruecklage_bewegung", cur.lastrowid, wer, "angelegt")
    except sqlite3.IntegrityError as e:
        raise Fehler(f"Bewegung nicht gespeichert: {e}")
    return detail(conn, cur.lastrowid)


def aendern(conn, rid, body: dict, wer="App") -> dict:
    alt = _holen(conn, rid)
    for k in body:
        if k not in FELDER + ("betrag", "grund", "id"):
            raise Fehler(f"Feld {k!r} ist nicht änderbar")
    w = _werte(conn, body, alt)
    neu = {k: v for k, v in w.items() if alt[k] != v}
    if neu:
        with tx(conn):
            conn.execute(f"UPDATE ruecklage_bewegung SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), rid))
            log_aenderung(conn, "ruecklage_bewegung", rid, wer, "geändert", body.get("grund"),
                          {("art" if k == "art_id" else k): alt[k] for k in neu})
    return detail(conn, rid)


def loeschen(conn, rid, grund, wer="App") -> dict:
    from . import loeschen as _l
    return _l.loeschen(conn, "ruecklage_bewegung", rid, grund, wer)
