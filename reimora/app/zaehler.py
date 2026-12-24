"""Zähler am Objekt, Zählerstände am Mietverhältnis. Verbrauch wird nur angezeigt (gelesen berechnet)."""
import math
import re

from . import core
from .core import Fehler, _iso
from .db import log_aenderung, tx


def _text(v):
    return v.strip() or None if isinstance(v, str) else v


def _holen(conn, tabelle, rid, name):
    if tabelle == "zaehler":    # Einheit als Text aus werteliste (A-106)
        r = conn.execute("SELECT z.*, w.text AS einheit FROM zaehler z "
                         "JOIN werteliste w ON w.id=z.einheit_id WHERE z.id=?", (rid,)).fetchone()
    else:
        r = conn.execute(f"SELECT * FROM {tabelle} WHERE id=?", (rid,)).fetchone()
    if not r:
        raise Fehler(f"{name} nicht gefunden")
    return r


def _einheit_id(conn, einheit) -> int:
    """Einheit (Text) → id; Vorgabe kWh, fehlt sie → erster Eintrag alphabetisch (A-106)."""
    from . import wertelisten
    return wertelisten.aus_text_oder_standard(conn, "zaehler_einheit", einheit if einheit not in (None, "") else "kWh")


def zaehler_fuer_objekt(conn, oid) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT z.*, w.text AS einheit, (SELECT COUNT(*) FROM zaehlerstand s WHERE s.zaehler_id=z.id) AS staende "
        "FROM zaehler z JOIN werteliste w ON w.id=z.einheit_id WHERE z.objekt_id=? ORDER BY z.id", (oid,))]


def zaehler_anlegen(conn, body: dict, wer="App") -> dict:
    """Zähler anlegen; optional in derselben Transaktion gleich der erste Zählerstand
    (mietverhaeltnis_id + datum + wert, optional stand_notiz) — Sören 23.12.2026."""
    oid = body.get("objekt_id")
    if not oid or not conn.execute("SELECT 1 FROM objekt WHERE id=?", (oid,)).fetchone():
        raise Fehler("objekt_id: Objekt nicht gefunden")
    bez = _text(body.get("bezeichnung"))
    if not bez:
        raise Fehler("bezeichnung fehlt")
    einheit_id = _einheit_id(conn, _text(body.get("einheit")))
    nummer = _text(body.get("nummer"))
    roh = {k: body.get(k) for k in ("mietverhaeltnis_id", "datum", "wert", "stand_notiz")}
    hat_stand = any(v not in (None, "") for v in roh.values())
    with tx(conn):
        cur = conn.execute("INSERT INTO zaehler(objekt_id,bezeichnung,nummer,einheit_id,notiz) VALUES (?,?,?,?,?)",
                           (oid, bez, nummer, einheit_id, _text(body.get("notiz"))))
        zid = cur.lastrowid
        log_aenderung(conn, "zaehler", zid, wer, "angelegt")
        if hat_stand:
            if roh["mietverhaeltnis_id"] in (None, ""):
                raise Fehler("mietverhaeltnis_id fehlt (für den ersten Zählerstand)")
            mv = conn.execute("SELECT * FROM mietverhaeltnis WHERE id=?", (roh["mietverhaeltnis_id"],)).fetchone()
            if not mv:
                raise Fehler("mietverhaeltnis_id: Mietverhältnis nicht gefunden")
            if mv["objekt_id"] != oid:
                raise Fehler("Der Zähler gehört zu einem anderen Objekt als das Mietverhältnis")
            w = _stand_werte(roh["datum"], roh["wert"], roh["stand_notiz"])
            sid = conn.execute("INSERT INTO zaehlerstand(zaehler_id,mietverhaeltnis_id,datum,wert,notiz) VALUES (?,?,?,?,?)",
                               (zid, mv["id"], w["datum"], w["wert"], w["notiz"])).lastrowid
            log_aenderung(conn, "zaehlerstand", sid, wer, "angelegt", f"erster Stand beim Anlegen von Zähler {zid}")
    out = dict(_holen(conn, "zaehler", zid, "Zähler"))
    out["staende"] = conn.execute("SELECT COUNT(*) FROM zaehlerstand WHERE zaehler_id=?", (zid,)).fetchone()[0]
    return out


def zaehler_aendern(conn, zid, body: dict, wer="App") -> dict:
    alt = _holen(conn, "zaehler", zid, "Zähler")
    if body.get("objekt_id") not in (None, "", alt["objekt_id"]):
        raise Fehler("objekt_id lässt sich nicht ändern")
    neu = {}
    if "bezeichnung" in body:
        neu["bezeichnung"] = _text(body["bezeichnung"])
        if not neu["bezeichnung"]:
            raise Fehler("bezeichnung fehlt")
    if "nummer" in body:
        neu["nummer"] = _text(body["nummer"])
    if "einheit" in body:
        neu["einheit_id"] = _einheit_id(conn, _text(body["einheit"]))
    if "notiz" in body:
        neu["notiz"] = _text(body["notiz"])
    neu = {k: v for k, v in neu.items() if alt[k] != v}
    if neu:
        with tx(conn):
            conn.execute(f"UPDATE zaehler SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), zid))
            log_aenderung(conn, "zaehler", zid, wer, "geändert", body.get("grund"), {k: alt[k] for k in neu})
    return dict(_holen(conn, "zaehler", zid, "Zähler"))


def zaehler_loeschen(conn, zid, grund, wer="App") -> dict:
    """Löscht den Zähler samt seiner Zählerstände (Kaskade, KONZEPT Fixpaket 23.12.2026)."""
    from . import loeschen
    return loeschen.loeschen(conn, "zaehler", zid, grund, wer)


# ------------------------------------------------------------------ Zählerstände
_WERT_RE = re.compile(r"^\d+(?:,\d+)?$")
_WERT_TS_RE = re.compile(r"^\d{1,3}(?:\.\d{3})+(?:,\d+)?$")
WERT_FORMAT = "Zahl >= 0 im deutschen Format erwartet (z. B. 1500,25 oder 1.234,5)"


def _wert(v):
    """Deutsches Zahlenformat: Komma = Dezimaltrenner, Punkt = Tausenderpunkt (B2);
    Zahlen nur als Ganzzahl (int) oder Text — Float-Eingaben wie 1.5 werden abgelehnt."""
    if isinstance(v, bool) or v is None or isinstance(v, float):
        raise Fehler(f"wert: {WERT_FORMAT}")
    if isinstance(v, int):
        x = float(v)
    else:
        s = str(v).strip().replace(" ", "")
        if _WERT_TS_RE.fullmatch(s):
            s = s.replace(".", "").replace(",", ".")
        elif _WERT_RE.fullmatch(s):
            s = s.replace(",", ".")
        else:
            raise Fehler(f"wert: {WERT_FORMAT}")
        x = float(s)
    if not math.isfinite(x) or x < 0:
        raise Fehler(f"wert: {WERT_FORMAT}")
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
    from . import loeschen
    return loeschen.loeschen(conn, "zaehlerstand", sid, grund, wer)


def _verbrauch(conn, s) -> float | None:
    """Differenz zum vorherigen Stand desselben Zählers im selben Mietverhältnis ((datum, id) kleiner);
    kein Vorstand oder Rücklauf → None. Rein anzeigend."""
    v = conn.execute(
        "SELECT wert FROM zaehlerstand WHERE zaehler_id=? AND mietverhaeltnis_id=? AND (datum<? OR (datum=? AND id<?)) "
        "ORDER BY datum DESC, id DESC LIMIT 1", (s["zaehler_id"], s["mietverhaeltnis_id"], s["datum"], s["datum"], s["id"])).fetchone()
    if not v or s["wert"] < v["wert"]:
        return None
    return round(s["wert"] - v["wert"], 3)


_SEL = ("SELECT s.*, z.bezeichnung AS zaehler, z.nummer AS nummer, w.text AS einheit FROM zaehlerstand s "
"JOIN zaehler z ON z.id=s.zaehler_id JOIN werteliste w ON w.id=z.einheit_id ")


def stand_detail(conn, sid) -> dict:
    r = conn.execute(_SEL + "WHERE s.id=?", (sid,)).fetchone()
    if not r:
        raise Fehler("Zählerstand nicht gefunden")
    return {**dict(r), "verbrauch": _verbrauch(conn, r)}


def staende_fuer_mv(conn, mid) -> list[dict]:
    rows = conn.execute(_SEL + "WHERE s.mietverhaeltnis_id=? ORDER BY s.datum DESC, s.id DESC", (mid,)).fetchall()
    return [{**dict(r), "verbrauch": _verbrauch(conn, r)} for r in rows]
