"""Zähler am Objekt, Zählerstände am Mietverhältnis. Verbrauch wird nur angezeigt (gelesen berechnet)."""
import math
import sqlite3

from . import core
from .core import Fehler, _iso
from .db import log_aenderung, tx


def _text(v):
    return v.strip() or None if isinstance(v, str) else v


def _holen(conn, tabelle, rid, name):
    r = conn.execute(f"SELECT * FROM {tabelle} WHERE id=?", (rid,)).fetchone()
    if not r:
        raise Fehler(f"{name} nicht gefunden")
    return r


def zaehler_fuer_objekt(conn, oid) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT z.*, (SELECT COUNT(*) FROM zaehlerstand s WHERE s.zaehler_id=z.id) AS staende "
        "FROM zaehler z WHERE objekt_id=? ORDER BY id", (oid,))]


def zaehler_anlegen(conn, body: dict, wer="App") -> dict:
    oid = body.get("objekt_id")
    if not oid or not conn.execute("SELECT 1 FROM objekt WHERE id=?", (oid,)).fetchone():
        raise Fehler("objekt_id: Objekt nicht gefunden")
    bez = _text(body.get("bezeichnung"))
    if not bez:
        raise Fehler("bezeichnung fehlt")
    einheit = _text(body.get("einheit")) or "kWh"
    with tx(conn):
        cur = conn.execute("INSERT INTO zaehler(objekt_id,bezeichnung,einheit,notiz) VALUES (?,?,?,?)",
                           (oid, bez, einheit, _text(body.get("notiz"))))
        log_aenderung(conn, "zaehler", cur.lastrowid, wer, "angelegt")
    return dict(_holen(conn, "zaehler", cur.lastrowid, "Zähler"))


def zaehler_aendern(conn, zid, body: dict, wer="App") -> dict:
    alt = _holen(conn, "zaehler", zid, "Zähler")
    if body.get("objekt_id") not in (None, "", alt["objekt_id"]):
        raise Fehler("objekt_id lässt sich nicht ändern")
    neu = {}
    if "bezeichnung" in body:
        neu["bezeichnung"] = _text(body["bezeichnung"])
        if not neu["bezeichnung"]:
            raise Fehler("bezeichnung fehlt")
    if "einheit" in body:
        neu["einheit"] = _text(body["einheit"]) or "kWh"
    if "notiz" in body:
        neu["notiz"] = _text(body["notiz"])
    neu = {k: v for k, v in neu.items() if alt[k] != v}
    if neu:
        with tx(conn):
            conn.execute(f"UPDATE zaehler SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), zid))
            log_aenderung(conn, "zaehler", zid, wer, "geändert", body.get("grund"), {k: alt[k] for k in neu})
    return dict(_holen(conn, "zaehler", zid, "Zähler"))


def zaehler_loeschen(conn, zid, grund, wer="App") -> dict:
    alt = _holen(conn, "zaehler", zid, "Zähler")
    if not (grund or "").strip():
        raise Fehler("Löschen braucht einen Grund")
    n = conn.execute("SELECT COUNT(*) FROM zaehlerstand WHERE zaehler_id=?", (zid,)).fetchone()[0]
    if n:
        raise Fehler(f"Zähler hat noch {n} Zählerstand/-stände — erst diese löschen")
    with tx(conn):
        conn.execute("DELETE FROM zaehler WHERE id=?", (zid,))
        log_aenderung(conn, "zaehler", zid, wer, "gelöscht", grund.strip(), dict(alt))
    return {"ok": True, "id": zid}


# ------------------------------------------------------------------ Zählerstände
def _wert(v):
    if isinstance(v, bool):
        raise Fehler("wert: Zahl erwartet")
    try:
        x = float(str(v).strip().replace(",", ".")) if not isinstance(v, (int, float)) else float(v)
    except ValueError:
        raise Fehler("wert: Zahl erwartet")
    if not math.isfinite(x) or x < 0:
        raise Fehler("wert: Zahl >= 0 erwartet")
    return x


def _stand_werte(datum, wert, notiz):
    return {"datum": _iso(datum, "datum", pflicht=True), "wert": _wert(wert), "notiz": _text(notiz)}


def stand_anlegen(conn, body: dict, wer="App") -> dict:
    z = conn.execute("SELECT * FROM zaehler WHERE id=?", (body.get("zaehler_id"),)).fetchone()
    if not z:
        raise Fehler("zaehler_id: Zähler nicht gefunden")
    mv = conn.execute("SELECT * FROM mietverhaeltnis WHERE id=?", (body.get("mietverhaeltnis_id"),)).fetchone()
    if not mv:
        raise Fehler("mietverhaeltnis_id: Mietverhältnis nicht gefunden")
    if z["objekt_id"] != mv["objekt_id"]:
        raise Fehler("Der Zähler gehört zu einem anderen Objekt als das Mietverhältnis")
    w = _stand_werte(body.get("datum"), body.get("wert"), body.get("notiz"))
    with tx(conn):
        cur = conn.execute("INSERT INTO zaehlerstand(zaehler_id,mietverhaeltnis_id,datum,wert,notiz) VALUES (?,?,?,?,?)",
                           (z["id"], mv["id"], w["datum"], w["wert"], w["notiz"]))
        log_aenderung(conn, "zaehlerstand", cur.lastrowid, wer, "angelegt")
    return stand_detail(conn, cur.lastrowid)


def stand_aendern(conn, sid, body: dict, wer="App") -> dict:
    alt = _holen(conn, "zaehlerstand", sid, "Zählerstand")
    for k in ("zaehler_id", "mietverhaeltnis_id"):
        if body.get(k) not in (None, "", alt[k]):
            raise Fehler(f"{k} lässt sich nicht ändern (löschen und neu anlegen)")
    w = _stand_werte(body.get("datum", alt["datum"]), body.get("wert", alt["wert"]), body.get("notiz", alt["notiz"]))
    neu = {k: v for k, v in w.items() if alt[k] != v}
    if neu:
        with tx(conn):
            conn.execute(f"UPDATE zaehlerstand SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), sid))
            log_aenderung(conn, "zaehlerstand", sid, wer, "geändert", body.get("grund"), {k: alt[k] for k in neu})
    return stand_detail(conn, sid)


def stand_loeschen(conn, sid, grund, wer="App") -> dict:
    alt = _holen(conn, "zaehlerstand", sid, "Zählerstand")
    if not (grund or "").strip():
        raise Fehler("Löschen braucht einen Grund")
    with tx(conn):
        conn.execute("DELETE FROM zaehlerstand WHERE id=?", (sid,))
        log_aenderung(conn, "zaehlerstand", sid, wer, "gelöscht", grund.strip(), dict(alt))
    return {"ok": True, "id": sid}


def _verbrauch(conn, s) -> float | None:
    """Differenz zum vorherigen Stand desselben Zählers im selben Mietverhältnis ((datum, id) kleiner);
    kein Vorstand oder Rücklauf → None. Rein anzeigend."""
    v = conn.execute(
        "SELECT wert FROM zaehlerstand WHERE zaehler_id=? AND mietverhaeltnis_id=? AND (datum<? OR (datum=? AND id<?)) "
        "ORDER BY datum DESC, id DESC LIMIT 1", (s["zaehler_id"], s["mietverhaeltnis_id"], s["datum"], s["datum"], s["id"])).fetchone()
    if not v or s["wert"] < v["wert"]:
        return None
    return round(s["wert"] - v["wert"], 3)


_SEL = ("SELECT s.*, z.bezeichnung AS zaehler, z.einheit AS einheit FROM zaehlerstand s "
"JOIN zaehler z ON z.id=s.zaehler_id ")


def stand_detail(conn, sid) -> dict:
    r = conn.execute(_SEL + "WHERE s.id=?", (sid,)).fetchone()
    if not r:
        raise Fehler("Zählerstand nicht gefunden")
    return {**dict(r), "verbrauch": _verbrauch(conn, r)}


def staende_fuer_mv(conn, mid) -> list[dict]:
    rows = conn.execute(_SEL + "WHERE s.mietverhaeltnis_id=? ORDER BY s.datum DESC, s.id DESC", (mid,)).fetchall()
    return [{**dict(r), "verbrauch": _verbrauch(conn, r)} for r in rows]
