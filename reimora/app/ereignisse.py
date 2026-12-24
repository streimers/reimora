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
ARTEN_WEG = ("Jahresversammlung", "Verwalterwechsel", "Wirtschaftsplan", "Jahresabrechnung", "Sonderumlage", "Sonstiges")
FELDER = ("datum", "titel", "notiz", "verweis", "jahr", "betrag_cent", "kaution_datum", "kaution_cent", "zahlung_id")
_NUR_BEI = {                      # Feld → Arten, bei denen es gesetzt sein darf
    "jahr": ("Jahresabrechnung", "Sonderumlage"), "betrag_cent": ("Jahresabrechnung", "Sonderumlage"),
    "kaution_datum": ("Einzug", "Auszug"), "kaution_cent": ("Einzug", "Auszug"),
    "zahlung_id": ("Jahresabrechnung", "Auszug"),
}
# WEG-Ereignisse mit Wirkung (B4): schreiben zusätzlich am WEG, genau ein Bezug, Grund Pflicht
_WEG_FELDER = ("verwaltung_kontakt_id", "iban", "bic", "kontoinhaber")     # Verwalterwechsel
_WEG_ZUSAETZLICH = ("ab_monat", "einheiten")                               # Wirtschaftsplan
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
    """Genau ein Bezug: mietverhaeltnis_id ODER objekt_id ODER weg_id (B4)."""
    mid, oid, wid = body.get("mietverhaeltnis_id") or None, body.get("objekt_id") or None, body.get("weg_id") or None
    if sum(x is not None for x in (mid, oid, wid)) != 1:
        raise Fehler("Genau ein Bezug: mietverhaeltnis_id ODER objekt_id ODER weg_id")
    if mid is not None:
        mid = _ganz(mid, "mietverhaeltnis_id")
        if not conn.execute("SELECT 1 FROM mietverhaeltnis WHERE id=?", (mid,)).fetchone():
            raise Fehler("mietverhaeltnis_id: Mietverhältnis nicht gefunden")
    elif oid is not None:
        oid = _ganz(oid, "objekt_id")
        if not conn.execute("SELECT 1 FROM objekt WHERE id=?", (oid,)).fetchone():
            raise Fehler("objekt_id: Objekt nicht gefunden")
    else:
        wid = _ganz(wid, "weg_id")
        if not conn.execute("SELECT 1 FROM weg WHERE id=?", (wid,)).fetchone():
            raise Fehler("weg_id: WEG nicht gefunden")
    return mid, oid, wid


def _wirtschaftsplan_werte(conn, wid, body):
    """einheiten: [{einheit_id, hausgeld, ruecklage}] → [(einheit_id, hausgeld_cent, ruecklage_cent)] (B4)."""
    from .stammdaten import _cent_feld
    ab = str(body.get("ab_monat") or "")[:7]
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", ab):
        raise Fehler("ab_monat: YYYY-MM")
    werte = []
    for e in body.get("einheiten") or []:
        eid = _ganz(e.get("einheit_id"), "einheit_id")
        row = conn.execute("SELECT * FROM weg_einheit WHERE id=?", (eid,)).fetchone()
        if not row or row["weg_id"] != wid:
            raise Fehler("einheit_id gehört nicht zu diesem WEG")
        hg = _cent_feld(e, "hausgeld") if e.get("hausgeld") not in (None, "") else row["hausgeld_cent"]
        rl = _cent_feld(e, "ruecklage") if e.get("ruecklage") not in (None, "") else row["ruecklage_cent"]
        if rl < 0 or rl > hg:
            raise Fehler("ruecklage: nicht negativ und nicht höher als das Hausgeld (ist darin enthalten)")
        werte.append((eid, hg, rl))
    if not werte:
        raise Fehler("einheiten fehlen (Werte je Einheit)")
    return ab, werte


def anlegen(conn, body: dict, wer="App") -> dict:
    art = body.get("art")
    arten = ARTEN_MV + ARTEN_OBJEKT + ARTEN_WEG
    if art not in arten:
        raise Fehler(f"art: {', '.join(sorted(set(arten)))}")
    mid, oid, wid = _bezug(conn, body)
    if art in ("Jahresversammlung",) and wid is None and mid is not None:
        raise Fehler(f"{art} gehört ans Objekt oder an den WEG, nicht ans Mietverhältnis")
    if art in ("Verwalterwechsel", "Wirtschaftsplan", "Sonderumlage") and wid is None:
        raise Fehler(f"{art} gehört an den WEG-Eintrag (weg_id)")
    if art == "Jahresabrechnung":
        # 0.10.4/N3: Jahresabrechnung gibt es am Mietverhältnis UND am WEG (ARTEN_WEG), nicht am Objekt
        if oid is not None:
            raise Fehler("Jahresabrechnung gehört ans Mietverhältnis oder an den WEG")
    elif art in ARTEN_MV and (oid is not None or wid is not None):
        raise Fehler(f"{art} gehört ans Mietverhältnis (mietverhaeltnis_id)")
    if art in ARTEN_WEG and art not in ARTEN_MV and art != "Jahresversammlung" and mid is not None:
        raise Fehler(f"{art} gehört an den WEG-Eintrag (weg_id)")
    w = _werte(conn, art, body)
    anp = None
    if body.get("anpassung") not in _LEER:
        if art != "Jahresabrechnung":
            raise Fehler("anpassung: nur bei Jahresabrechnung")
        if mid is None:
            raise Fehler("anpassung: nur bei Jahresabrechnung am Mietverhältnis (nicht am WEG)")
        anp = _anpassung_pruefen(conn, mid, body["anpassung"])
    # B4: Wirkungen vorbereiten (vor der Transaktion), ausführen innerhalb derselben Transaktion wie das Ereignis
    wirkung = None
    if art in ("Verwalterwechsel", "Wirtschaftsplan"):
        grund = (body.get("grund") or body.get("notiz") or "").strip()
        if not grund:
            raise Fehler(f"{art} braucht einen Grund (Art/Notiz — Wirkungen im Änderungsverlauf)")
        if art == "Verwalterwechsel":
            wirkung = {"art": "verwalter", "felder": {k: body[k] for k in _WEG_FELDER if body.get(k) not in _LEER},
                       "grund": grund}
            if not wirkung["felder"]:
                raise Fehler("Verwalterwechsel ohne Wirkung — verwaltung_kontakt_id/iban/bic/kontoinhaber fehlen")
        else:
            ab, werte = _wirtschaftsplan_werte(conn, wid, body)
            wirkung = {"art": "plan", "ab_monat": ab, "werte": werte, "grund": grund}
    try:
        with tx(conn):
            cols = {"mietverhaeltnis_id": mid, "objekt_id": oid, "weg_id": wid, "art": art, **w}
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
            if wirkung:
                alt = conn.execute("SELECT * FROM weg WHERE id=?", (wid,)).fetchone()
                if wirkung["art"] == "verwalter":
                    felder = dict(wirkung["felder"])
                    if "verwaltung_kontakt_id" in felder:
                        felder["verwaltung_kontakt_id"] = _ganz(felder["verwaltung_kontakt_id"], "verwaltung_kontakt_id")
                        if not conn.execute("SELECT 1 FROM kontakt WHERE id=?", (felder["verwaltung_kontakt_id"],)).fetchone():
                            raise Fehler("verwaltung_kontakt_id: Kontakt nicht gefunden")
                    conn.execute(f"UPDATE weg SET {', '.join(k + '=?' for k in felder)}, "
                                 "geaendert=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (*felder.values(), wid))
                    log_aenderung(conn, "weg", wid, wer, "Verwalterwechsel", wirkung["grund"],
                                  {k: alt[k] for k in felder})
                else:
                    angepasst, abweichung = 0, []
                    for eid_e, hg, rl in wirkung["werte"]:
                        e = conn.execute("SELECT * FROM weg_einheit WHERE id=?", (eid_e,)).fetchone()
                        conn.execute("UPDATE weg_einheit SET hausgeld_cent=?, ruecklage_cent=? WHERE id=?", (hg, rl, eid_e))
                        log_aenderung(conn, "weg", wid, wer, "Wirtschaftsplan", wirkung["grund"],
                                      {"einheit": e["bezeichnung"], "hausgeld_cent": e["hausgeld_cent"],
                                       "ruecklage_cent": e["ruecklage_cent"], "ab_monat": wirkung["ab_monat"]})
                        for r in conn.execute("SELECT * FROM weg_sollstellung WHERE weg_einheit_id=? AND periode>=? "
                                              "AND manuell=0 AND ausgeblendet=0", (eid_e, wirkung["ab_monat"])).fetchall():
                            if not conn.execute("SELECT 1 FROM weg_zahlung WHERE weg_sollstellung_id=?", (r["id"],)).fetchone():
                                conn.execute("UPDATE weg_sollstellung SET hausgeld_cent=?, ruecklage_cent=? WHERE id=?",
                                             (hg, rl, r["id"]))
                                angepasst += 1
                            elif (r["hausgeld_cent"], r["ruecklage_cent"]) != (hg, rl):
                                abweichung.append({"einheit": e["bezeichnung"], "periode": r["periode"]})
                suche.reindex_weg(conn, wid)
    except sqlite3.IntegrityError as e:
        raise Fehler(f"Ereignis nicht gespeichert: {e}")
    out = detail(conn, eid)
    if anp:
        try:
            out["sollstellungen"] = core.sollstellungen_erzeugen(conn, mid, wer=wer)
        except Exception as e:           # Ereignis + Anpassung bleiben; Soll-Nachzug über das Sollstellen-Werkzeug wiederholbar
            out["sollstellungen_fehler"] = str(e)
    if wirkung and wirkung["art"] == "plan":
        out["wirkung"] = {"ab_monat": wirkung["ab_monat"], "angepasst": angepasst, "abweichung": abweichung}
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
    for k in ("art", "mietverhaeltnis_id", "objekt_id", "weg_id"):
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
    from . import loeschen as _l
    return _l.loeschen(conn, "ereignis", eid, grund, wer)


def liste(conn, mietverhaeltnis_id=None, objekt_id=None, weg_id=None) -> list[dict]:
    where, par = [], []
    if mietverhaeltnis_id is not None:
        where.append("mietverhaeltnis_id=?"); par.append(mietverhaeltnis_id)
    if objekt_id is not None:
        where.append("objekt_id=?"); par.append(objekt_id)
    if weg_id is not None:
        where.append("weg_id=?"); par.append(weg_id)
    sql = "SELECT * FROM ereignis" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY datum DESC, id DESC"
    return [dict(r) for r in conn.execute(sql, par)]


def fuer_mietverhaeltnis(conn, mid):
    return liste(conn, mietverhaeltnis_id=mid)


def fuer_objekt(conn, oid):
    return liste(conn, objekt_id=oid)


def fuer_weg(conn, wid):
    return liste(conn, weg_id=wid)
