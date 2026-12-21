"""Stammdaten-Logik: Mietverhältnis mit n Mietern (eigene Kontakte) + n Mitbewohnern, Soll-Zeile ändern."""
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from . import core
from .core import Fehler, _iso
from .db import get_setting, log_aenderung, set_setting, tx
from .money import parse_cent

FAELLIGKEIT_STANDARD = 1     # Sören 21.12.: Soll am 1. des Monats, keine Bankarbeitstags-Logik


def faelligkeitstag(conn) -> int:
    return int(get_setting(conn, "faelligkeitstag", FAELLIGKEIT_STANDARD))


def faelligkeitstag_setzen(conn, tag) -> int:
    try:
        tag = int(tag)
    except (TypeError, ValueError):
        raise Fehler("faelligkeitstag: Zahl 1–28")
    if not 1 <= tag <= 28:
        raise Fehler("faelligkeitstag: 1–28")
    with tx(conn):
        set_setting(conn, "faelligkeitstag", tag)
    return tag


def vorname(name: str) -> str:
    """„Nachname, Vorname“ → Vorname; sonst erstes Wort."""
    n = (name or "").strip()
    if "," in n:
        n = n.split(",", 1)[1].strip() or n
    return n.split()[0] if n.split() else n


def anzeigename(personen) -> str:
    v = [vorname(p["name"]) for p in personen if p["rolle"] == "Mieter"]
    if not v:
        return ""
    return v[0] if len(v) == 1 else ", ".join(v[:-1]) + " und " + v[-1]


def personen(conn, mv_id):
    return [dict(r) for r in conn.execute(
        "SELECT p.*, k.email, k.telefon FROM mietverhaeltnis_person p LEFT JOIN kontakt k ON k.id=p.kontakt_id "
        "WHERE p.mietverhaeltnis_id=? ORDER BY CASE p.rolle WHEN 'Mieter' THEN 0 ELSE 1 END, p.sortierung, p.id", (mv_id,))]


def _person_pruefen(conn, p: dict, rolle: str) -> dict:
    if rolle == "Mieter":
        kid = p.get("kontakt_id")
        k = conn.execute("SELECT id, name FROM kontakt WHERE id=?", (kid,)).fetchone() if kid else None
        if not k:
            raise Fehler("Mieter braucht einen Kontakt (kontakt_id)")
        return {"rolle": "Mieter", "kontakt_id": k["id"], "name": k["name"], "verhaeltnis": p.get("verhaeltnis"),
                "einzug": _iso(p.get("einzug"), "einzug"), "auszug": _iso(p.get("auszug"), "auszug"), "notiz": p.get("notiz")}
    name = (p.get("name") or "").strip()
    verh = (p.get("verhaeltnis") or "").strip()
    if not name or not verh:
        raise Fehler("Mitbewohner: Name und Verhältnis (z. B. Partner, Kind) sind Pflicht")
    kid = p.get("kontakt_id") or None
    if kid and not conn.execute("SELECT 1 FROM kontakt WHERE id=?", (kid,)).fetchone():
        raise Fehler("kontakt_id: Kontakt nicht gefunden")
    return {"rolle": "Mitbewohner", "kontakt_id": kid, "name": name, "verhaeltnis": verh,
            "einzug": _iso(p.get("einzug"), "einzug"), "auszug": _iso(p.get("auszug"), "auszug"), "notiz": p.get("notiz")}


def _ueberlappung(conn, objekt_id, beginn, ende, ausser=None):
    """Je Objekt ein Vertrag zur selben Zeit."""
    for r in conn.execute("SELECT id, beginn, ende FROM mietverhaeltnis WHERE objekt_id=?", (objekt_id,)):
        if ausser and r["id"] == ausser:
            continue
        if beginn <= (r["ende"] or "9999-12-31") and (ende or "9999-12-31") >= r["beginn"]:
            raise Fehler(f"Für dieses Objekt läuft schon ein Mietverhältnis (#{r['id']}, {r['beginn']} bis {r['ende'] or 'offen'})")


def detail(conn, mv_id):
    mv = conn.execute("SELECT m.*, o.bezeichnung AS objekt FROM mietverhaeltnis m JOIN objekt o ON o.id=m.objekt_id "
                      "WHERE m.id=?", (mv_id,)).fetchone()
    if not mv:
        raise Fehler("Mietverhältnis nicht gefunden")
    ps = personen(conn, mv_id)
    return {**dict(mv), "personen": ps, "mieter": anzeigename(ps),
            "mieter_namen": [p["name"] for p in ps if p["rolle"] == "Mieter"]}


def liste(conn):
    return [detail(conn, r["id"]) for r in conn.execute("SELECT id FROM mietverhaeltnis ORDER BY id")]


def anlegen(conn, w: dict, mieter: list, mitbewohner: list, wer="App") -> dict:
    """w: fertig geprüfte Spaltenwerte (ohne mieter_kontakt_id)."""
    if not mieter:
        raise Fehler("Mindestens ein Mieter (Kontakt) ist Pflicht")
    if not conn.execute("SELECT 1 FROM objekt WHERE id=?", (w.get("objekt_id"),)).fetchone():
        raise Fehler("objekt_id: Objekt nicht gefunden")
    ps = [_person_pruefen(conn, p, "Mieter") for p in mieter] + [_person_pruefen(conn, p, "Mitbewohner") for p in mitbewohner]
    ids = [p["kontakt_id"] for p in ps if p["rolle"] == "Mieter"]
    if len(set(ids)) != len(ids):
        raise Fehler("Derselbe Kontakt ist mehrfach als Mieter eingetragen")
    _ueberlappung(conn, w["objekt_id"], w["beginn"], w.get("ende"))
    w = {**w, "mieter_kontakt_id": ids[0]}                    # Altspalte: erster Mieter (Kompatibilität)
    w.setdefault("faellig_tag", faelligkeitstag(conn))
    with tx(conn):
        cur = conn.execute(f"INSERT INTO mietverhaeltnis({','.join(w)}) VALUES ({','.join('?' * len(w))})", tuple(w.values()))
        mid = cur.lastrowid
        for i, p in enumerate(ps):
            conn.execute("INSERT INTO mietverhaeltnis_person(mietverhaeltnis_id,rolle,kontakt_id,name,verhaeltnis,einzug,auszug,"
                         "notiz,sortierung) VALUES (?,?,?,?,?,?,?,?,?)",
                         (mid, p["rolle"], p["kontakt_id"], p["name"], p["verhaeltnis"], p["einzug"], p["auszug"], p["notiz"], i))
        log_aenderung(conn, "mietverhaeltnis", mid, wer, "angelegt")
    soll = core.sollstellungen_erzeugen(conn, mid)
    return {**detail(conn, mid), "sollstellungen": soll}


def aendern(conn, mid, felder: dict, wer="App") -> dict:
    mv = conn.execute("SELECT * FROM mietverhaeltnis WHERE id=?", (mid,)).fetchone()
    if not mv:
        raise Fehler("Mietverhältnis nicht gefunden")
    neu = {}
    for k in ("beginn", "ende"):
        if k in felder:
            neu[k] = _iso(felder[k], k, pflicht=(k == "beginn"))
    for k in ("kaution_anlage", "notiz"):
        if k in felder:
            neu[k] = felder[k]
    if "kaution" in felder:
        neu["kaution_cent"] = parse_cent(felder["kaution"]) if felder["kaution"] not in (None, "") else 0
    if "faellig_tag" in felder:
        t = int(felder["faellig_tag"])
        if not 1 <= t <= 28:
            raise Fehler("faellig_tag: 1–28")
        neu["faellig_tag"] = t
    vorher = {k: mv[k] for k in neu if mv[k] != neu[k]}
    neu = {k: neu[k] for k in vorher}
    if neu:
        _ueberlappung(conn, mv["objekt_id"], neu.get("beginn", mv["beginn"]), neu.get("ende", mv["ende"]), ausser=mid)
        with tx(conn):
            conn.execute(f"UPDATE mietverhaeltnis SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), mid))
            log_aenderung(conn, "mietverhaeltnis", mid, wer, "geändert", felder.get("grund"), vorher)
        core.sollstellungen_erzeugen(conn, mid)
    return detail(conn, mid)


def person_neu(conn, mid, rolle, p: dict, wer="App") -> dict:
    if rolle not in ("Mieter", "Mitbewohner"):
        raise Fehler("rolle: Mieter|Mitbewohner")
    if not conn.execute("SELECT 1 FROM mietverhaeltnis WHERE id=?", (mid,)).fetchone():
        raise Fehler("Mietverhältnis nicht gefunden")
    q = _person_pruefen(conn, p, rolle)
    if rolle == "Mieter" and conn.execute("SELECT 1 FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=? AND rolle='Mieter' "
                                          "AND kontakt_id=?", (mid, q["kontakt_id"])).fetchone():
        raise Fehler("Dieser Kontakt ist schon Mieter")
    with tx(conn):
        n = conn.execute("SELECT COALESCE(MAX(sortierung),-1)+1 FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=?", (mid,)).fetchone()[0]
        cur = conn.execute("INSERT INTO mietverhaeltnis_person(mietverhaeltnis_id,rolle,kontakt_id,name,verhaeltnis,einzug,auszug,"
                           "notiz,sortierung) VALUES (?,?,?,?,?,?,?,?,?)",
                           (mid, q["rolle"], q["kontakt_id"], q["name"], q["verhaeltnis"], q["einzug"], q["auszug"], q["notiz"], n))
        log_aenderung(conn, "mietverhaeltnis", mid, wer, f"{rolle} hinzugefügt", q["name"])
    return detail(conn, mid)


def person_aendern(conn, mid, pid, felder: dict, wer="App") -> dict:
    alt = conn.execute("SELECT * FROM mietverhaeltnis_person WHERE id=? AND mietverhaeltnis_id=?", (pid, mid)).fetchone()
    if not alt:
        raise Fehler("Person nicht gefunden")
    q = _person_pruefen(conn, {**dict(alt), **felder}, alt["rolle"])
    with tx(conn):
        conn.execute("UPDATE mietverhaeltnis_person SET kontakt_id=?, name=?, verhaeltnis=?, einzug=?, auszug=?, notiz=? WHERE id=?",
                     (q["kontakt_id"], q["name"], q["verhaeltnis"], q["einzug"], q["auszug"], q["notiz"], pid))
        log_aenderung(conn, "mietverhaeltnis", mid, wer, "Person geändert", alt["name"], dict(alt))
        _altspalte(conn, mid)
    return detail(conn, mid)


def person_entfernen(conn, mid, pid, grund, wer="App") -> dict:
    alt = conn.execute("SELECT * FROM mietverhaeltnis_person WHERE id=? AND mietverhaeltnis_id=?", (pid, mid)).fetchone()
    if not alt:
        raise Fehler("Person nicht gefunden")
    if not (grund or "").strip():
        raise Fehler("Entfernen braucht einen Grund")
    if alt["rolle"] == "Mieter" and conn.execute("SELECT COUNT(*) FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=? "
                                                 "AND rolle='Mieter'", (mid,)).fetchone()[0] <= 1:
        raise Fehler("Der letzte Mieter lässt sich nicht entfernen")
    with tx(conn):
        conn.execute("DELETE FROM mietverhaeltnis_person WHERE id=?", (pid,))
        log_aenderung(conn, "mietverhaeltnis", mid, wer, "Person entfernt", grund, dict(alt))
        _altspalte(conn, mid)
    return detail(conn, mid)


def _altspalte(conn, mid):
    r = conn.execute("SELECT kontakt_id FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=? AND rolle='Mieter' "
                     "ORDER BY sortierung, id LIMIT 1", (mid,)).fetchone()
    if r:
        conn.execute("UPDATE mietverhaeltnis SET mieter_kontakt_id=? WHERE id=?", (r["kontakt_id"], mid))


# ------------------------------------------------------------------ Soll-Zeile ändern
def soll_aendern(conn, sid, grund, betrag=None, prozent=None, wer="App") -> dict:
    """Einzelne Soll-Zeile ändern: neuer Betrag ODER Prozent-Änderung (z. B. −10 = 10 % Minderung) vom bisherigen Soll."""
    if not (grund or "").strip():
        raise Fehler("Änderung braucht einen Grund")
    if (betrag in (None, "")) == (prozent in (None, "")):
        raise Fehler("Entweder betrag oder prozent angeben")
    z = conn.execute("SELECT * FROM sollstellung WHERE id=?", (sid,)).fetchone()
    if not z:
        raise Fehler("Soll-Zeile nicht gefunden")
    if betrag not in (None, ""):
        try:
            neu = parse_cent(betrag)
        except ValueError as e:
            raise Fehler(f"betrag: {e}")
    else:
        try:
            p = Decimal(str(prozent).replace(",", "."))
        except Exception:
            raise Fehler("prozent: Zahl erwartet")
        neu = int((Decimal(z["soll_cent"]) * (Decimal(100) + p) / Decimal(100)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if neu < 0:
        raise Fehler("Soll darf nicht negativ sein")
    with tx(conn):
        conn.execute("UPDATE sollstellung SET soll_cent=?, manuell=1 WHERE id=?", (neu, sid))
        log_aenderung(conn, "sollstellung", sid, wer, "Soll geändert", grund,
                      {"soll_cent": z["soll_cent"], "prozent": prozent})
    return dict(conn.execute("SELECT * FROM sollstellung WHERE id=?", (sid,)).fetchone())
