"""Stammdaten-Logik: Mietverhältnis mit n Mietern (eigene Kontakte) + n Mitbewohnern, Soll-Zeile ändern."""
import re
import sqlite3
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from . import config, core, ereignisse, suche, vertraege, zaehler
from .core import Fehler, _iso
from .db import get_setting, log_aenderung, set_setting, tx
from .money import parse_cent

FAELLIGKEIT_STANDARD = 1     # Sören 21.12.: Soll am 1. des Monats, keine Bankarbeitstags-Logik.
                             # 0.11.0 (W0): keine Einstellung mehr — Vorbelegung neuer Mietverhältnisse; der
                             # Fälligkeitstag steht am Mietverhaeltnis (faellig_tag 1–28).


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
        kid = p.get("kontakt_id") or None
        if not kid and (p.get("name") or "").strip():
            kid = _kontakt_sicherstellen(conn, p.get("name"), "Mieter")     # WP4a: Name statt kontakt_id
        k = conn.execute("SELECT id, name FROM kontakt WHERE id=?", (kid,)).fetchone() if kid else None
        if not k:
            raise Fehler("Mieter braucht einen Kontakt (kontakt_id) oder einen Namen (name)")
        return {"rolle": "Mieter", "kontakt_id": k["id"], "name": k["name"], "verhaeltnis": p.get("verhaeltnis"),
                "einzug": _iso(p.get("einzug"), "einzug"), "auszug": _iso(p.get("auszug"), "auszug"), "notiz": p.get("notiz")}
    verh = (p.get("verhaeltnis") or "").strip()
    kid = p.get("kontakt_id") or None
    if kid:
        k = conn.execute("SELECT id, name FROM kontakt WHERE id=?", (kid,)).fetchone()
        if not k:
            raise Fehler("kontakt_id: Kontakt nicht gefunden")
        name = k["name"]                    # WP4a: Name kommt aus dem Kontakt, Payload-Name wird ignoriert
    else:
        name = (p.get("name") or "").strip()
    if not name or not verh:
        raise Fehler("Mitbewohner: Name und Verhältnis (z. B. Partner, Kind) sind Pflicht")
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
    anp = conn.execute("SELECT * FROM mietanpassung WHERE mietverhaeltnis_id=? ORDER BY ab_monat", (mv_id,)).fetchall()
    jetzt = core._betraege_fuer(mv, anp, config.heute().strftime("%Y-%m"))       # Miete, die heute gilt (inkl. Anpassungen)
    return {**dict(mv), "personen": ps, "mieter": anzeigename(ps),
            "miete_aktuell": {"grundmiete_cent": jetzt["Miete"], "stellplatz_cent": jetzt["Stellplatz"],
                              "kueche_cent": jetzt["Küche"], "nebenkosten_vz_cent": jetzt["Nebenkosten"]},
            "mieter_namen": [p["name"] for p in ps if p["rolle"] == "Mieter"],
            "anpassungen": [dict(a) for a in anp],
            "ereignisse": ereignisse.fuer_mietverhaeltnis(conn, mv_id),
            "zaehlerstaende": zaehler.staende_fuer_mv(conn, mv_id),
            "tickets": _tickets_des_mieters(conn, mv_id)}


def liste(conn):
    return [detail(conn, r["id"]) for r in conn.execute("SELECT id FROM mietverhaeltnis ORDER BY id")]


def anlegen(conn, w: dict, mieter: list, mitbewohner: list, wer="App") -> dict:
    """w: fertig geprüfte Spaltenwerte (ohne mieter_kontakt_id)."""
    if not mieter:
        raise Fehler("Mindestens ein Mieter (Kontakt) ist Pflicht")
    if not conn.execute("SELECT 1 FROM objekt WHERE id=?", (w.get("objekt_id"),)).fetchone():
        raise Fehler("objekt_id: Objekt nicht gefunden")
    _ueberlappung(conn, w["objekt_id"], w["beginn"], w.get("ende"))
    w.setdefault("faellig_tag", FAELLIGKEIT_STANDARD)         # W0: Vorbelegung 1; der Tag steht am Mietverhältnis
    with tx(conn):
        # WP4a: _person_pruefen legt Kontakte an → in derselben Transaktion (tx verschachtelt nicht)
        ps = [_person_pruefen(conn, p, "Mieter") for p in mieter] + [_person_pruefen(conn, p, "Mitbewohner") for p in mitbewohner]
        ids = [p["kontakt_id"] for p in ps if p["rolle"] == "Mieter"]
        if len(set(ids)) != len(ids):
            raise Fehler("Derselbe Kontakt ist mehrfach als Mieter eingetragen")
        w = {**w, "mieter_kontakt_id": ids[0]}               # Altspalte: erster Mieter (Kompatibilität)
        cur = conn.execute(f"INSERT INTO mietverhaeltnis({','.join(w)}) VALUES ({','.join('?' * len(w))})", tuple(w.values()))
        mid = cur.lastrowid
        for i, p in enumerate(ps):
            conn.execute("INSERT INTO mietverhaeltnis_person(mietverhaeltnis_id,rolle,kontakt_id,name,verhaeltnis,einzug,auszug,"
                         "notiz,sortierung) VALUES (?,?,?,?,?,?,?,?,?)",
                         (mid, p["rolle"], p["kontakt_id"], p["name"], p["verhaeltnis"], p["einzug"], p["auszug"], p["notiz"], i))
        log_aenderung(conn, "mietverhaeltnis", mid, wer, "angelegt")
        suche.reindex_mv(conn, mid)
    soll = core.sollstellungen_erzeugen(conn, mid, wer=wer)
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
            suche.reindex_mv(conn, mid)
        core.sollstellungen_erzeugen(conn, mid, wer=wer)
    return detail(conn, mid)


def person_neu(conn, mid, rolle, p: dict, wer="App") -> dict:
    if rolle not in ("Mieter", "Mitbewohner"):
        raise Fehler("rolle: Mieter|Mitbewohner")
    if not conn.execute("SELECT 1 FROM mietverhaeltnis WHERE id=?", (mid,)).fetchone():
        raise Fehler("Mietverhältnis nicht gefunden")
    with tx(conn):
        # WP4a: _person_pruefen legt Kontakte an → in derselben Transaktion (tx verschachtelt nicht)
        q = _person_pruefen(conn, p, rolle)
        if rolle == "Mieter" and conn.execute("SELECT 1 FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=? AND rolle='Mieter' "
                                              "AND kontakt_id=?", (mid, q["kontakt_id"])).fetchone():
            raise Fehler("Dieser Kontakt ist schon Mieter")
        n = conn.execute("SELECT COALESCE(MAX(sortierung),-1)+1 FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=?", (mid,)).fetchone()[0]
        cur = conn.execute("INSERT INTO mietverhaeltnis_person(mietverhaeltnis_id,rolle,kontakt_id,name,verhaeltnis,einzug,auszug,"
                           "notiz,sortierung) VALUES (?,?,?,?,?,?,?,?,?)",
                           (mid, q["rolle"], q["kontakt_id"], q["name"], q["verhaeltnis"], q["einzug"], q["auszug"], q["notiz"], n))
        log_aenderung(conn, "mietverhaeltnis", mid, wer, f"{rolle} hinzugefügt", q["name"])
        suche.reindex_mv(conn, mid)
    return detail(conn, mid)


def person_aendern(conn, mid, pid, felder: dict, wer="App") -> dict:
    alt = conn.execute("SELECT * FROM mietverhaeltnis_person WHERE id=? AND mietverhaeltnis_id=?", (pid, mid)).fetchone()
    if not alt:
        raise Fehler("Person nicht gefunden")
    with tx(conn):
        # WP4a: _person_pruefen legt Kontakte an → in derselben Transaktion (tx verschachtelt nicht).
        # Ausdrücklich neuer Name ohne kontakt_id (Mieter): Kontakt über den Namen auflösen/anlegen,
        # statt die geerbte kontakt_id zu behalten (sonst bliebe der neue Name wirkungslos).
        basis = dict(alt)
        if (felder.get("name") and str(felder["name"]).strip() != (alt["name"] or "").strip()
                and not felder.get("kontakt_id") and alt["rolle"] == "Mieter"):
            basis["kontakt_id"] = None
        q = _person_pruefen(conn, {**basis, **felder}, alt["rolle"])
        conn.execute("UPDATE mietverhaeltnis_person SET kontakt_id=?, name=?, verhaeltnis=?, einzug=?, auszug=?, notiz=? WHERE id=?",
                     (q["kontakt_id"], q["name"], q["verhaeltnis"], q["einzug"], q["auszug"], q["notiz"], pid))
        log_aenderung(conn, "mietverhaeltnis", mid, wer, "Person geändert", alt["name"], dict(alt))
        _altspalte(conn, mid)
        suche.reindex_mv(conn, mid)
    return detail(conn, mid)


def person_entfernen(conn, mid, pid, grund, wer="App") -> dict:
    """0.13.1 (Q-4): Begründung optional — MCP verlangt sie weiter über das Werkzeug-Schema."""
    alt = conn.execute("SELECT * FROM mietverhaeltnis_person WHERE id=? AND mietverhaeltnis_id=?", (pid, mid)).fetchone()
    if not alt:
        raise Fehler("Person nicht gefunden")
    if alt["rolle"] == "Mieter" and conn.execute("SELECT COUNT(*) FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=? "
                                                 "AND rolle='Mieter'", (mid,)).fetchone()[0] <= 1:
        raise Fehler("Der letzte Mieter lässt sich nicht entfernen")
    with tx(conn):
        conn.execute("DELETE FROM mietverhaeltnis_person WHERE id=?", (pid,))
        log_aenderung(conn, "mietverhaeltnis", mid, wer, "Person entfernt", grund.strip(), dict(alt))
        _altspalte(conn, mid)
        suche.reindex_mv(conn, mid)
    return {"ok": True, "id": pid}


def _altspalte(conn, mid):
    r = conn.execute("SELECT kontakt_id FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=? AND rolle='Mieter' "
                     "ORDER BY sortierung, id LIMIT 1", (mid,)).fetchone()
    if r:
        conn.execute("UPDATE mietverhaeltnis SET mieter_kontakt_id=? WHERE id=?", (r["kontakt_id"], mid))


# ------------------------------------------------------------------ Soll-Zeile ändern
def soll_aendern(conn, sid, grund, betrag=None, prozent=None, wer="App", differenz=None) -> dict:
    """Einzelne Soll-Zeile ändern: neuer Betrag ODER Prozent-Änderung (z. B. −10 = 10 % Minderung) vom bisherigen Soll.
    differenz="akzeptiert" (nur bei ist_cent > 0): Soll = gezahlt (manuell=1, U-33);
    differenz="zurueck": Soll zurück auf den Vertragswert, manuell=0 (Checkbox weg).
    0.13.1 (Q-4): Begründung optional — MCP verlangt sie weiter über das Werkzeug-Schema."""
    from . import suche
    z = conn.execute("SELECT * FROM sollstellung WHERE id=?", (sid,)).fetchone()
    if not z:
        raise Fehler("Soll-Zeile nicht gefunden")
    if differenz in ("akzeptiert", "zurueck"):
        if differenz == "akzeptiert":
            ist = conn.execute("SELECT COALESCE(SUM(betrag_cent),0) FROM zuordnung WHERE sollstellung_id=?", (sid,)).fetchone()[0]
            if ist <= 0:
                raise Fehler("„Differenz akzeptieren“ nur bei schon gezahltem Teilbetrag")
            neu, manuell, aktion = ist, 1, "Soll geändert (Differenz akzeptiert)"
        else:
            mv = conn.execute("SELECT * FROM mietverhaeltnis WHERE id=?", (z["mietverhaeltnis_id"],)).fetchone()
            anp = conn.execute("SELECT * FROM mietanpassung WHERE mietverhaeltnis_id=? ORDER BY ab_monat",
                               (z["mietverhaeltnis_id"],)).fetchall()
            neu, manuell, aktion = core._betraege_fuer(mv, anp, z["periode"])[z["art"]], 0, "Soll zurückgesetzt (Vertragswert)"
        with tx(conn):
            conn.execute("UPDATE sollstellung SET soll_cent=?, manuell=? WHERE id=?", (neu, manuell, sid))
            log_aenderung(conn, "sollstellung", sid, wer, aktion, grund, {"soll_cent": z["soll_cent"], "manuell": z["manuell"]})
        suche.reindex_sollstellung(conn, sid)     # 0.13.1 (L-46): Suchindex aktuell halten
        return dict(conn.execute("SELECT * FROM sollstellung WHERE id=?", (sid,)).fetchone())
    # WP4a: Guard nur im Betrag/Prozent-Zweig — unbezahlt (keine Zuordnung) und ab dem laufenden Monat;
    # bezahlte/abgeschlossene Zeilen bleiben unverändert (Differenz-Zweige und Monatsvorgänge oben).
    zugeordnet = conn.execute("SELECT COALESCE(SUM(betrag_cent),0) FROM zuordnung WHERE sollstellung_id=?",
                              (sid,)).fetchone()[0]
    if zugeordnet != 0 or z["periode"] < config.heute().strftime("%Y-%m"):
        raise Fehler("Soll-Zeile ist bezahlt/abgeschlossen und kann nicht mehr geändert werden")
    if (betrag in (None, "")) == (prozent in (None, "")):
        raise Fehler("Entweder betrag oder prozent angeben")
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
    suche.reindex_sollstellung(conn, sid)     # 0.13.1 (L-46): Suchindex aktuell halten
    return dict(conn.execute("SELECT * FROM sollstellung WHERE id=?", (sid,)).fetchone())


# ------------------------------------------------------------------ Kontakte und Objekte
KON = ("name", "rolle", "email", "telefon", "adresse", "notiz")     # API-Feld „rolle“ bleibt Text (A-106)
OBJ = ("typ", "bezeichnung", "einheit", "adresse", "stellplatz", "keller", "notiz",
       "bodenwert_cent", "afa_beginn", "afa_methode", "afa_wechsel_jahr")   # 0.12.0: Steuer (optional)
OBJEKT_TYPEN = ("vermietet", "selbstgenutzt")
KONTAKT_SEL = ("SELECT k.*, w.text AS rolle, w.schluessel AS rolle_schluessel FROM kontakt k "
               "JOIN werteliste w ON w.id=k.rolle_id")


def _pick(body, felder):
    return {k: body[k] for k in felder if k in body}


def _text(werte: dict) -> dict:
    return {k: (v.strip() or None if isinstance(v, str) and k not in ("name", "bezeichnung") else v) for k, v in werte.items()}


def _holen(conn, tabelle, rid):
    if tabelle == "kontakt":       # Rolle als Text aus werteliste (Anzeige/Export/API bleiben Text, A-106)
        r = conn.execute(KONTAKT_SEL + " WHERE k.id=?", (rid,)).fetchone()
    else:
        r = conn.execute(f"SELECT * FROM {tabelle} WHERE id=?", (rid,)).fetchone()
    if not r:
        label = {"kontakt": "Kontakt", "objekt": "Objekt", "mietverhaeltnis": "Mietverhältnis"}.get(tabelle, tabelle)
        raise Fehler(f"{label} nicht gefunden")
    return dict(r)


def _rolle_id(conn, rolle) -> int:
    """Rolle (Text, Groß/Klein egal) → id; unbekannt/leer → „Sonstiges“, fehlt sie → erster Eintrag alphabetisch."""
    text = str(rolle).strip() if rolle not in (None, "") else "Sonstiges"
    # casefold in Python statt COLLATE NOCASE: NOCASE faltet nur ASCII (Ä/ä bliebe ungleich)
    zeilen = conn.execute("SELECT id, text FROM werteliste WHERE liste='kontakt_rolle' ORDER BY id").fetchall()
    for kandidat in (text, "Sonstiges"):
        treffer = [r["id"] for r in zeilen if (r["text"] or "").casefold() == kandidat.casefold()]
        if treffer:
            return treffer[0]                     # bei mehreren Treffern der älteste (ORDER BY id)
    if not zeilen:
        raise Fehler("Werteliste Kontakt-Rolle ist leer")
    return conn.execute("SELECT id FROM werteliste WHERE liste='kontakt_rolle' ORDER BY text, id LIMIT 1").fetchone()["id"]


def _kontakt_sicherstellen(conn, name, rolle_text) -> int:
    """Kontakt per exaktem Namen (trim) finden oder anlegen; Rolle über _rolle_id.
    Läuft in der Transaktion des Aufrufers (tx verschachtelt nicht)."""
    name = (name or "").strip()
    if not name:
        raise Fehler("name fehlt (Kontakt)")
    r = conn.execute("SELECT id FROM kontakt WHERE name=? ORDER BY id LIMIT 1", (name,)).fetchone()
    if r:
        return r["id"]
    cur = conn.execute("INSERT INTO kontakt(name, rolle_id) VALUES (?,?)", (name, _rolle_id(conn, rolle_text)))
    return cur.lastrowid


def _stamm_anlegen(conn, tabelle, werte, wer, reindex):
    cols = ",".join(werte)
    with tx(conn):
        cur = conn.execute(f"INSERT INTO {tabelle}({cols}) VALUES ({','.join('?' * len(werte))})", tuple(werte.values()))
        log_aenderung(conn, tabelle, cur.lastrowid, wer, "angelegt")
        reindex(conn, cur.lastrowid)
    return _holen(conn, tabelle, cur.lastrowid)


def _stamm_aendern(conn, tabelle, rid, neu, grund, wer, reindex):
    alt = _holen(conn, tabelle, rid)
    neu = {k: v for k, v in neu.items() if alt[k] != v}
    if neu:
        with tx(conn):
            conn.execute(f"UPDATE {tabelle} SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), rid))
            log_aenderung(conn, tabelle, rid, wer, "geändert", grund, {k: alt[k] for k in neu})
            reindex(conn, rid)
    return _holen(conn, tabelle, rid)


def _kontakt_nach(conn, kid):
    """Mieter-Namen im Mietverhältnis sind Kopien des Kontaktnamens → bei Umbenennung mitziehen, dann Index."""
    r = conn.execute("SELECT name FROM kontakt WHERE id=?", (kid,)).fetchone()
    if r:
        conn.execute("UPDATE mietverhaeltnis_person SET name=? WHERE kontakt_id=? AND rolle='Mieter' AND name<>?",
                     (r["name"], kid, r["name"]))
    suche.reindex_umfeld_kontakt(conn, kid)


def kontakt_anlegen(conn, body: dict, wer="App") -> dict:
    w = _text(_pick(body, KON))
    if not (w.get("name") or "").strip():
        raise Fehler("name fehlt")
    w["rolle_id"] = _rolle_id(conn, w.pop("rolle", None))     # Spaltenvorgabe „Sonstiges“
    return _stamm_anlegen(conn, "kontakt", w, wer, _kontakt_nach)


def kontakt_aendern(conn, kid: int, body: dict, wer="App") -> dict:
    neu = _text(_pick(body, KON))
    if "name" in neu and not (neu["name"] or "").strip():
        raise Fehler("name fehlt")
    if "rolle" in neu:
        if not neu["rolle"]:
            raise Fehler("rolle fehlt")
        neu["rolle_id"] = _rolle_id(conn, neu.pop("rolle"))
    return _stamm_aendern(conn, "kontakt", kid, neu, body.get("grund"), wer, _kontakt_nach)


def _steuer_normalisieren(body: dict) -> dict:
    """bodenwert (Euro-Text) → bodenwert_cent, leere Formularstrings → None (CHECK erlaubt nur
    NULL oder linear/degressiv). Liefert nur die Steuerfelder, die im body stehen."""
    out = {}
    if "bodenwert" in body and "bodenwert_cent" not in body:
        v = body["bodenwert"]
        out["bodenwert_cent"] = None if v in (None, "") else _cent_feld(body, "bodenwert")
    if "bodenwert_cent" in body:
        v = body["bodenwert_cent"]
        if v in (None, ""):
            out["bodenwert_cent"] = None
        else:
            try:
                out["bodenwert_cent"] = int(v) if not isinstance(v, str) else parse_cent(v)
            except ValueError as e:
                raise Fehler(f"bodenwert: {e}")
    if "afa_wechsel_jahr" in body:
        v = body["afa_wechsel_jahr"]
        if v in (None, ""):
            out["afa_wechsel_jahr"] = None
        else:
            try:
                out["afa_wechsel_jahr"] = int(v)
            except (TypeError, ValueError):
                raise Fehler("afa_wechsel_jahr: Jahr erwartet")
    return out


def _objekt_pruefen(conn, w: dict, alt: sqlite3.Row | None = None) -> dict:
    """Validiert die optionalen Steuerfelder (0.12.0). alt = bestehende Objektzeile: Felder,
    die im body nicht stehen, gelten mit ihrem bisherigen Wert (Wechseljahr braucht afa_beginn)."""
    if "typ" in w and w["typ"] not in OBJEKT_TYPEN:
        raise Fehler(f"typ: {OBJEKT_TYPEN}")
    ist = dict(alt) if alt is not None else {}
    beginn = w.get("afa_beginn", ist.get("afa_beginn"))
    methode = w.get("afa_methode", ist.get("afa_methode"))
    wechsel = w.get("afa_wechsel_jahr", ist.get("afa_wechsel_jahr"))
    boden = w.get("bodenwert_cent", ist.get("bodenwert_cent"))
    if boden is not None and (not isinstance(boden, int) or isinstance(boden, bool) or boden < 0):
        raise Fehler("bodenwert_cent: ganze Cent ≥ 0")
    if beginn is not None and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(beginn)):
        raise Fehler("afa_beginn: JJJJ-MM erwartet (Monat 01–12)")
    if methode is not None and methode not in ("linear", "degressiv"):
        raise Fehler("afa_methode: linear|degressiv")
    if methode and not beginn:
        raise Fehler("afa_beginn fehlt (JJJJ-MM) — AfA braucht einen Beginn")
    if methode == "degressiv" and not wechsel:      # 1.0.0 (WP5): Pflichtfeld
        raise Fehler("afa_wechsel_jahr: Pflicht bei degressiver AfA")
    if wechsel is not None:
        if methode != "degressiv":
            raise Fehler("afa_wechsel_jahr: nur bei afa_methode=degressiv")
        startjahr = int(str(beginn)[:4])
        if not startjahr <= wechsel <= startjahr + 32:
            raise Fehler(f"afa_wechsel_jahr: zwischen {startjahr} und {startjahr + 32} (Restnutzungsdauer ≥ 1 Jahr)")
    if methode:      # AfA nur an einem Objekt (zahlung trägt keine objekt_id)
        sql = "SELECT id FROM objekt WHERE afa_methode IS NOT NULL"
        par = []
        if alt is not None:
            sql += " AND id<>?"
            par.append(alt["id"])
        r = conn.execute(sql, par).fetchone()
        if r:
            raise Fehler("AfA ist nur an einem Objekt möglich")
    return w


def objekt_anlegen(conn, body: dict, wer="App") -> dict:
    w = {**_text(_pick(body, OBJ)), **_steuer_normalisieren(body)}
    if "typ" in w and not w["typ"]:
        w.pop("typ")                         # Spaltenvorgabe „vermietet“
    _objekt_pruefen(conn, w)
    if not (w.get("bezeichnung") or "").strip():
        raise Fehler("bezeichnung fehlt")
    return _stamm_anlegen(conn, "objekt", w, wer, suche.reindex_umfeld_objekt)


def objekt_aendern(conn, oid: int, body: dict, wer="App") -> dict:
    alt = conn.execute("SELECT * FROM objekt WHERE id=?", (oid,)).fetchone()
    if not alt:
        raise Fehler("Objekt nicht gefunden")
    neu = {**_text(_pick(body, OBJ)), **_steuer_normalisieren(body)}
    _objekt_pruefen(conn, neu, alt)
    if "bezeichnung" in neu and not (neu["bezeichnung"] or "").strip():
        raise Fehler("bezeichnung fehlt")
    return _stamm_aendern(conn, "objekt", oid, neu, body.get("grund"), wer, suche.reindex_umfeld_objekt)


def _mv_kurz(conn, where, par) -> list[dict]:
    return [{"id": r["id"], "objekt": r["objekt"], "beginn": r["beginn"], "ende": r["ende"],
             "mieter": anzeigename(personen(conn, r["id"])), "aktiv": _aktiv(r["beginn"], r["ende"]),
             "status": mv_status(r["beginn"], r["ende"])}
            for r in conn.execute("SELECT DISTINCT m.id, m.beginn, m.ende, o.bezeichnung AS objekt FROM mietverhaeltnis m "
                                  "JOIN objekt o ON o.id=m.objekt_id "
                                  "LEFT JOIN mietverhaeltnis_person p ON p.mietverhaeltnis_id=m.id "
                                  f"WHERE {where} ORDER BY m.beginn DESC, m.id DESC", par)]


def mv_status(beginn, ende, heute: date | None = None) -> str:
    """Einheitlich für Listen, Detail und Dashboard (B3/U3): aktiv | künftig | beendet."""
    h = (heute or config.heute()).isoformat()
    if beginn > h:
        return "künftig"
    return "aktiv" if (not ende or ende >= h) else "beendet"


def _aktiv(beginn, ende, heute: date | None = None) -> bool:
    from . import config
    h = (heute or config.heute()).isoformat()
    return beginn <= h and (not ende or ende >= h)


def _tickets_kurz(conn, where, par) -> list[dict]:
    return [dict(r) for r in conn.execute(
        f"SELECT id, nummer, titel, status, frist, substr(erstellt,1,10) AS datum FROM vorgang WHERE {where} ORDER BY id DESC", par)]


def _tickets_des_mieters(conn, mid) -> list[dict]:
    """Tickets, deren Kontakt ein Mieter dieses Mietverhältnisses ist (ohne Doppel bei mehreren Mietern)."""
    return [dict(r) for r in conn.execute(
        "SELECT DISTINCT v.id, v.nummer, v.titel, v.status, v.frist, substr(v.erstellt,1,10) AS datum FROM vorgang v "
        "JOIN mietverhaeltnis_person p ON p.kontakt_id = v.kontakt_id AND p.rolle='Mieter' "
        "WHERE p.mietverhaeltnis_id=? ORDER BY v.id DESC", (mid,))]


def kontakt_detail(conn, kid: int) -> dict:
    k = _holen(conn, "kontakt", kid)
    k["mietverhaeltnisse"] = _mv_kurz(conn, "p.kontakt_id=?", (kid,))
    k["tickets"] = _tickets_kurz(conn, "kontakt_id=?", (kid,))
    return k


def objekt_detail(conn, oid: int) -> dict:
    from . import afa, darlehen
    o = _holen(conn, "objekt", oid)
    o["steuer"] = afa.steuer_detail(conn, o)     # None ohne afa_methode und bodenwert_cent
    o["mietverhaeltnisse"] = _mv_kurz(conn, "m.objekt_id=?", (oid,))
    o["tickets"] = _tickets_kurz(conn, "objekt_id=?", (oid,))
    o["ereignisse"] = ereignisse.fuer_objekt(conn, oid)
    o["zaehler"] = zaehler.zaehler_fuer_objekt(conn, oid)
    o["vertraege"] = vertraege.fuer_objekt(conn, oid)
    o["darlehen"] = darlehen.fuer_objekt(conn, oid)
    return o


# ------------------------------------------------------------------ Mietverhältnis aus Rohdaten, Mietanpassung
def _cent_feld(body, feld, default=0):
    v = body.get(feld)
    if v in (None, ""):
        return default
    try:
        return parse_cent(v)
    except ValueError as e:
        raise Fehler(f"{feld}: {e}")


def mv_werte(body: dict) -> dict:
    w = _pick(body, ("objekt_id", "kaution_anlage", "notiz"))
    w["beginn"] = _iso(body.get("beginn"), "beginn", pflicht=True)
    w["ende"] = _iso(body.get("ende"), "ende")
    for f in ("grundmiete", "stellplatz", "kueche", "nebenkosten_vz", "kaution"):
        w[f"{f}_cent"] = _cent_feld(body, f)
    if body.get("faellig_tag"):
        w["faellig_tag"] = int(body["faellig_tag"])
    return w


def mv_neu(conn, body: dict, wer="App") -> dict:
    """mieter: [{kontakt_id}], mitbewohner: [{name, verhaeltnis, …}]; Altform mieter_kontakt_id wird akzeptiert."""
    mieter = body.get("mieter") or ([{"kontakt_id": body["mieter_kontakt_id"]}] if body.get("mieter_kontakt_id") else [])
    return anlegen(conn, mv_werte(body), mieter, body.get("mitbewohner") or [], wer=wer)


def mietanpassung_neu(conn, mid: int, body: dict, wer="App") -> dict:
    mv = conn.execute("SELECT * FROM mietverhaeltnis WHERE id=?", (mid,)).fetchone()
    if not mv:
        raise Fehler("Mietverhältnis nicht gefunden")
    ab = (body.get("ab_monat") or "")[:7]
    if not re.fullmatch(r"\d{4}-\d{2}", ab):
        raise Fehler("ab_monat: YYYY-MM")
    anp = conn.execute("SELECT * FROM mietanpassung WHERE mietverhaeltnis_id=? ORDER BY ab_monat", (mid,)).fetchall()
    basis = core._betraege_fuer(mv, anp, ab)     # WP4a: Basis ist die letzte Anpassung, nicht der Ursprungswert
    with tx(conn):
        try:
            conn.execute(
                "INSERT INTO mietanpassung(mietverhaeltnis_id,ab_monat,grundmiete_cent,stellplatz_cent,kueche_cent,"
                "nebenkosten_vz_cent,grund) VALUES (?,?,?,?,?,?,?)",
                (mid, ab,
                 _cent_feld(body, "grundmiete") if "grundmiete" in body else basis["Miete"],
                 _cent_feld(body, "stellplatz") if "stellplatz" in body else basis["Stellplatz"],
                 _cent_feld(body, "kueche") if "kueche" in body else basis["Küche"],
                 _cent_feld(body, "nebenkosten_vz") if "nebenkosten_vz" in body else basis["Nebenkosten"],
                 body.get("grund")))
        except sqlite3.IntegrityError:                 # B1: klare Meldung statt roher Fehler
            raise Fehler(f"Für {ab} gibt es schon eine Mietanpassung")
        log_aenderung(conn, "mietverhaeltnis", mid, wer, "mietanpassung", body.get("grund"), {"ab_monat": ab})
    return core.sollstellungen_erzeugen(conn, mid, wer=wer)
