"""Dritter Turnus — Kreditraten (0.14.0, PAKET-0.14.0 §2): je Kredit am Objekt ein Darlehen-Datensatz,
monatliche Sollzeilen (Soll = nur die Rate; die Aufteilung Zins/Tilgung verschiebt sich und kommt aus
der Bankbuchung) und „Kreditrate bestätigen“ (je Bestätigung bis zu zwei Ausgaben: Zinsen mit
Steuerart Finanzierung, Tilgung mit Steuerart 'keine', nur wenn > 0). Mehrere darlehen_zahlung-Zeilen
je Sollzeile sind Teilzahlungen und summieren sich — wie WEG."""
import re

from . import config, core, suche
from .core import Fehler, _flag, _iso, _month_add, _months
from .db import log_aenderung, tx
from .money import fmt_cent, parse_cent

DARLEHEN_FELDER = ("sollzins", "tilgungssatz", "zinsbindung", "laufzeit", "sondertilgung", "notiz")


def _holen(conn, did):
    r = conn.execute("SELECT * FROM darlehen WHERE id=?", (did,)).fetchone()
    if not r:
        raise Fehler("Darlehen nicht gefunden")
    return r


def _periode_pruefen(p, feld):
    """JJJJ-MM mit gültigem Monat (01–12) — `2025-13` würde sonst erst in der Monatslogik
    unkontrolliert scheitern (Luna-Review Runde 1, Befund 4)."""
    p = str(p or "")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", p):
        raise Fehler(f"{feld}: JJJJ-MM erwartet")
    return p


def _bankname(conn, d):
    if d["bank_kontakt_id"]:
        k = conn.execute("SELECT name FROM kontakt WHERE id=?", (d["bank_kontakt_id"],)).fetchone()
        if k:
            return k["name"]
    return None


def _werte(conn, body, pflicht=True):
    """Felder prüfen (Beträge als Euro-Text über _cent_feld). pflicht=True = Anlegen (alles Pflicht,
    was Pflicht ist), False = Ändern (nur angegebene Felder)."""
    from .stammdaten import _cent_feld
    w = {}
    if "bezeichnung" in body or pflicht:
        bez = (body.get("bezeichnung") or "").strip() if isinstance(body.get("bezeichnung"), str) else body.get("bezeichnung")
        if not bez:
            raise Fehler("bezeichnung fehlt")
        w["bezeichnung"] = bez
    kid = body.get("bank_kontakt_id")
    if kid not in (None, ""):
        if not conn.execute("SELECT 1 FROM kontakt WHERE id=?", (kid,)).fetchone():
            raise Fehler("bank_kontakt_id: Kontakt nicht gefunden")
        w["bank_kontakt_id"] = int(kid)
    elif "bank_kontakt_id" in body:
        w["bank_kontakt_id"] = None
    for feld in ("darlehensbetrag", "rate"):
        if feld in body or (pflicht and feld == "rate"):
            w[f"{feld}_cent"] = _cent_feld(body, feld)
    if w.get("rate_cent") is not None and w["rate_cent"] <= 0:
        raise Fehler("rate muss größer 0 sein (monatliche Gesamtrate)")
    if "beginn" in body:
        w["beginn"] = _iso(body.get("beginn"), "beginn")
    if "erste_rate" in body or pflicht:
        w["erste_rate"] = _periode_pruefen(body.get("erste_rate"), "erste_rate")
    if "faellig_tag" in body or pflicht:
        t = int(body.get("faellig_tag") if body.get("faellig_tag") not in (None, "") else 28)
        if not 1 <= t <= 31:
            raise Fehler("faellig_tag: 1–31")
        w["faellig_tag"] = t
    for feld in ("start_zins", "start_tilgung"):
        if feld in body:
            w[f"{feld}_cent"] = _cent_feld(body, feld)
            if w[f"{feld}_cent"] < 0:
                raise Fehler(f"{feld} darf nicht negativ sein")
    for k in DARLEHEN_FELDER:
        if k in body:
            v = body[k]
            w[k] = (v.strip() or None) if isinstance(v, str) else v
    return w


def fuer_objekt(conn, oid):
    """Liste der Darlehen eines Objekts (Block „Finanzierung“): Bezeichnung, Bank, Rate formatiert,
    Info-Felder, offene Monate als Liste (wie detail(): [{periode, offen_cent}]) — 1.0.0: die
    Oberfläche verlinkt je offenem Monat auf die Kreditrate, eine Anzahl war dort ein Laufzeitfehler."""
    out = []
    for r in conn.execute("SELECT * FROM darlehen WHERE objekt_id=? ORDER BY id", (oid,)):
        d = dict(r)
        d["rate"] = fmt_cent(r["rate_cent"])
        d["darlehensbetrag"] = fmt_cent(r["darlehensbetrag_cent"])
        d["bank"] = _bankname(conn, r)
        zu = r["id"]
        soll_erzeugen(conn, zu)          # Roll-forward wie in liste(): laufender Monat ist sonst noch nicht angelegt
        d["offene_monate"] = soll_offen(conn, zu)
        out.append(d)
    return out


def liste(conn):
    out = []
    for r in conn.execute("SELECT * FROM darlehen ORDER BY id").fetchall():
        soll_erzeugen(conn, r["id"])   # Roll-forward beim Laden (Luna-Review Runde 1, Befund 2)
        d = dict(r)
        d["rate"] = fmt_cent(r["rate_cent"])
        d["bank"] = _bankname(conn, r)
        d["offene_monate"] = len(soll_offen(conn, r["id"]))
        out.append(d)
    return out


def detail(conn, did):
    d = dict(_holen(conn, did))
    d["rate"] = fmt_cent(d["rate_cent"])
    d["darlehensbetrag"] = fmt_cent(d["darlehensbetrag_cent"])
    d["bank"] = _bankname(conn, d)
    d["verlauf"] = core.verlauf(conn, "darlehen", did)
    heute = config.heute()
    soll_erzeugen(conn, did, heute=heute)
    zeilen = _soll_zeilen(conn, did, heute)
    d["monate"] = [{"periode": z["periode"], "faellig": z["faellig"], "rate_cent": z["rate_cent"],
                    "bezahlt": z["bezahlt"], "offen": z["offen"], "offen_cent": z["offen_cent"]} for z in zeilen]
    offen = [z for z in zeilen if z["offen"]]
    d["offene_monate"] = [{"periode": z["periode"], "offen_cent": z["offen_cent"]} for z in offen]
    return d


def neu(conn, body: dict, wer="App") -> dict:
    if not conn.execute("SELECT 1 FROM objekt WHERE id=?", (body.get("objekt_id"),)).fetchone():
        raise Fehler("objekt_id: Objekt nicht gefunden")
    w = _werte(conn, body)
    with tx(conn):
        cur = conn.execute(
            "INSERT INTO darlehen(objekt_id,bezeichnung,bank_kontakt_id,darlehensbetrag_cent,rate_cent,beginn,erste_rate,"
            "faellig_tag,start_zins_cent,start_tilgung_cent,sollzins,tilgungssatz,zinsbindung,laufzeit,sondertilgung,notiz) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (int(body["objekt_id"]), w["bezeichnung"], w.get("bank_kontakt_id"), w.get("darlehensbetrag_cent", 0),
             w["rate_cent"], w.get("beginn"), w["erste_rate"], w["faellig_tag"],
             w.get("start_zins_cent", 0), w.get("start_tilgung_cent", 0), w.get("sollzins"), w.get("tilgungssatz"),
             w.get("zinsbindung"), w.get("laufzeit"), w.get("sondertilgung"), w.get("notiz")))
        did = cur.lastrowid
        log_aenderung(conn, "darlehen", did, wer, "angelegt")
        suche.reindex_darlehen(conn, did)
    soll_erzeugen(conn, did, wer=wer)
    return detail(conn, did)


def aendern(conn, did, body: dict, wer="App") -> dict:
    grund = (body.get("grund") or "").strip() or None
    alt = _holen(conn, did)
    w = _werte(conn, body, pflicht=False)
    neu_ = {k: v for k, v in w.items() if alt[k] != v}
    if neu_:
        with tx(conn):
            conn.execute(f"UPDATE darlehen SET {', '.join(k + '=?' for k in neu_)}, "
                         "geaendert=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (*neu_.values(), did))
            log_aenderung(conn, "darlehen", did, wer, "geändert", grund, {k: alt[k] for k in neu_})
            suche.reindex_darlehen(conn, did)
    soll_erzeugen(conn, did, wer=wer)
    return detail(conn, did)


def loeschen(conn, did, grund, wer="App"):
    from . import loeschen as _l
    res = _l.loeschen(conn, "darlehen", did, grund, wer)  # erst Löschen (Kaskade) …
    suche.reindex_darlehen(conn, did)                     # … dann Index: die Zeile ist weg, nur _del bleibt
    return res


# ---------------------------------------------------------------- Soll-Erzeugung (idempotent, wie WEG)
def soll_erzeugen(conn, did, heute=None, wer="App"):
    """Zeilen von erste_rate bis heute+1 Monat; unbezahlte, nicht manuelle Zeilen bekommen die aktuelle
    Rate; überzählige künftige Zeilen ohne Zahlung werden ausgeblendet."""
    heute = heute or config.heute()
    d = _holen(conn, did)
    von = d["erste_rate"]
    ziel = _month_add(heute.strftime("%Y-%m"), 1)
    tag = d["faellig_tag"]
    res = {"neu": 0, "angepasst": 0, "abweichung": [], "ausgeblendet": 0}
    horizon = ziel
    with tx(conn):
        for per in _months(von, ziel):
            row = conn.execute("SELECT * FROM darlehen_sollstellung WHERE darlehen_id=? AND periode=?",
                               (did, per)).fetchone()
            if row is None:
                conn.execute("INSERT INTO darlehen_sollstellung(darlehen_id,periode,rate_cent,faellig) VALUES (?,?,?,?)",
                             (did, per, d["rate_cent"], core._faellig(per, tag)))
                res["neu"] += 1
            elif row["manuell"]:
                continue
            elif row["rate_cent"] != d["rate_cent"] or row["ausgeblendet"] \
                    or row["faellig"] != core._faellig(per, tag):   # geänderter faellig_tag zieht Fälligkeiten nach (Luna-Review Runde 1, Befund 1)
                if not conn.execute("SELECT 1 FROM darlehen_zahlung WHERE darlehen_sollstellung_id=?",
                                    (row["id"],)).fetchone():
                    conn.execute("UPDATE darlehen_sollstellung SET rate_cent=?, ausgeblendet=0, faellig=? WHERE id=?",
                                 (d["rate_cent"], core._faellig(per, tag), row["id"]))
                    res["angepasst"] += 1
                else:
                    res["abweichung"].append({"periode": per, "alt": row["rate_cent"], "neu": d["rate_cent"]})
        for r in conn.execute(
                """SELECT id FROM darlehen_sollstellung WHERE darlehen_id=? AND periode>? AND manuell=0 AND ausgeblendet=0
                   AND NOT EXISTS (SELECT 1 FROM darlehen_zahlung z WHERE z.darlehen_sollstellung_id=darlehen_sollstellung.id)""",
                (did, horizon)).fetchall():
            conn.execute("UPDATE darlehen_sollstellung SET ausgeblendet=1 WHERE id=?", (r["id"],))
            res["ausgeblendet"] += 1
        # kein Verlaufsspam (Luna-Review Runde 1): nur melden, wenn sich etwas geändert hat
        if res["neu"] or res["angepasst"] or res["ausgeblendet"]:
            log_aenderung(conn, "darlehen", did, wer, "darlehen_sollstellungen_erzeugt", vorher=res)
    return res


# ---------------------------------------------------------------- Offen / Bestätigen
def _soll_zeilen(conn, did, heute=None):
    """Je Sollzeile: gezahlt = Summe (zins_cent + tilgung_cent) aller darlehen_zahlung-Zeilen
    (Teilzahlungen summieren sich); bezahlt = Rate gedeckt; offen = nicht bezahlt und fällig ≤ heute."""
    heute = heute or config.heute()
    rows = conn.execute(
        """SELECT s.*, COALESCE(gz.zins, 0) AS gezahlt_zins_cent, COALESCE(gz.tilgung, 0) AS gezahlt_tilgung_cent
           FROM darlehen_sollstellung s
           LEFT JOIN (SELECT darlehen_sollstellung_id, SUM(zins_cent) AS zins, SUM(tilgung_cent) AS tilgung
                      FROM darlehen_zahlung GROUP BY darlehen_sollstellung_id) gz ON gz.darlehen_sollstellung_id=s.id
           WHERE s.darlehen_id=? AND s.ausgeblendet=0
           ORDER BY s.periode, s.id""", (did,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["gezahlt_cent"] = d["gezahlt_zins_cent"] + d["gezahlt_tilgung_cent"]
        d["rest_cent"] = r["rate_cent"] - d["gezahlt_cent"]
        d["bezahlt"] = d["rest_cent"] <= 0
        d["offen"] = not d["bezahlt"] and r["faellig"] <= heute.isoformat()
        d["offen_cent"] = max(d["rest_cent"], 0)
        out.append(d)
    return out


def vorbelegung(conn, did):
    """Zuletzt bestätigte Aufteilung desselben Darlehens, sonst start_zins_cent/start_tilgung_cent."""
    r = conn.execute(
        """SELECT z.zins_cent, z.tilgung_cent FROM darlehen_zahlung z
           JOIN darlehen_sollstellung s ON s.id=z.darlehen_sollstellung_id
           WHERE s.darlehen_id=? AND (z.zins_cent>0 OR z.tilgung_cent>0)
           ORDER BY s.periode DESC, z.id DESC LIMIT 1""", (did,)).fetchone()
    if r:
        return {"zins_cent": r["zins_cent"], "tilgung_cent": r["tilgung_cent"]}
    d = _holen(conn, did)
    return {"zins_cent": d["start_zins_cent"], "tilgung_cent": d["start_tilgung_cent"]}


def soll_offen(conn, did, heute=None):
    heute = heute or config.heute()
    return [{"periode": z["periode"], "offen_cent": z["offen_cent"]}
            for z in _soll_zeilen(conn, did, heute) if z["offen"]]


def darlehen_monate(conn, heute=None):
    """Offene Kreditraten-Monate über alle Darlehen (Kachel „Zu bestätigen“, Offen-Filter).
    ueberfaellig rechnet der Server (faellig < heute), das Frontend übernimmt den Wert unverändert."""
    heute = heute or config.heute()
    out = []
    for d in conn.execute("SELECT * FROM darlehen ORDER BY id").fetchall():
        soll_erzeugen(conn, d["id"], heute=heute)   # Roll-forward beim Laden (Luna-Review Runde 1, Befund 2)
        for z in _soll_zeilen(conn, d["id"], heute):
            if z["offen"]:
                out.append({"darlehen_id": d["id"], "objekt_id": d["objekt_id"], "bezeichnung": d["bezeichnung"],
                            "periode": z["periode"], "offen_cent": z["offen_cent"],
                            "ueberfaellig": z["faellig"] < heute.isoformat()})
    return out


def soll_monat(conn, did, periode, heute=None):
    """Monatsansicht für „Kreditrate bestätigen“ (auch bezahlte, zur Anzeige)."""
    heute = heute or config.heute()
    periode = _periode_pruefen(periode, "periode")
    z = next((z for z in _soll_zeilen(conn, did, heute) if z["periode"] == periode), None)
    if z is None:
        raise Fehler(f"Keine Darlehen-Soll-Zeilen für {periode}")
    d = _holen(conn, did)
    return {"darlehen_id": did, "objekt_id": d["objekt_id"], "bezeichnung": d["bezeichnung"], "periode": periode,
            "rate": fmt_cent(z["rate_cent"]), "rate_cent": z["rate_cent"], "faellig": z["faellig"],
            "bezahlt": z["bezahlt"], "offen_cent": z["offen_cent"],
            "gezahlt_zins_cent": z["gezahlt_zins_cent"], "gezahlt_tilgung_cent": z["gezahlt_tilgung_cent"],
            "vorbelegung": vorbelegung(conn, did)}


def rate_bestaetigen(conn, body: dict, wer="App", heute=None):
    """Atomar: bis zu zwei Ausgaben (Zinsen Finanzierung, Tilgung 'keine', nur wenn > 0) plus eine
    darlehen_zahlung-Zeile. Summe < Rate ohne Häkchen = Teilzahlung (Monat bleibt offen); mit
    „Differenz akzeptiert“ (notiz Pflicht) wird das Soll auf gezahlt gesetzt (manuell=1)."""
    heute = heute or config.heute()
    did = int(body.get("darlehen_id"))
    d = _holen(conn, did)
    periode = _periode_pruefen(body.get("periode"), "periode")   # gültiger Monat, nicht nur Format (Luna-Review Runde 1)
    datum = _iso(body.get("datum"), "datum", pflicht=True)
    notiz = (body.get("notiz") or "").strip() or None
    akzeptiert = bool(_flag(body.get("akzeptiert"), "akzeptiert"))
    zins = int(body["zins_cent"]) if body.get("zins_cent") is not None else (
        parse_cent(body.get("zins")) if body.get("zins") not in (None, "") else None)
    tilgung = int(body["tilgung_cent"]) if body.get("tilgung_cent") is not None else (
        parse_cent(body.get("tilgung")) if body.get("tilgung") not in (None, "") else None)
    if (zins is not None and zins < 0) or (tilgung is not None and tilgung < 0):
        raise Fehler("gezahlt darf nicht negativ sein")
    zins, tilgung = zins or 0, tilgung or 0
    monat = core._monat_name(periode)
    bank = _bankname(conn, d) or "Bank"
    out = {"darlehen_id": did, "objekt_id": d["objekt_id"], "periode": periode, "buchungen": []}
    with tx(conn):
        row = conn.execute("SELECT * FROM darlehen_sollstellung WHERE darlehen_id=? AND periode=?",
                           (did, periode)).fetchone()
        if not row:
            raise Fehler(f"Keine Darlehen-Soll-Zeilen für {periode}")
        if row["ausgeblendet"]:
            raise Fehler("Soll-Zeile ist ausgeblendet")
        vor = conn.execute("SELECT COALESCE(SUM(zins_cent),0), COALESCE(SUM(tilgung_cent),0) "
                           "FROM darlehen_zahlung WHERE darlehen_sollstellung_id=?", (row["id"],)).fetchone()
        gezahlt, rest = vor[0] + vor[1], row["rate_cent"] - (vor[0] + vor[1])
        if rest <= 0:
            raise Fehler("Monat ist bereits bezahlt — Storno macht ihn wieder offen")
        if zins + tilgung > rest:
            raise Fehler(f"gezahlt übersteigt das Soll ({fmt_cent(rest)} € offen) — "
                        "„Differenz akzeptiert“ ist nur für weniger gezahlt")
        if zins + tilgung == 0:
            raise Fehler("Nichts zu buchen")
        if akzeptiert and zins + tilgung != rest:
            if not notiz:
                raise Fehler("„Differenz akzeptiert“ braucht einen Grund (Notiz)")
            conn.execute("UPDATE darlehen_sollstellung SET rate_cent=?, manuell=1 WHERE id=?",
                         (gezahlt + zins + tilgung, row["id"]))
            log_aenderung(conn, "darlehen_sollstellung", row["id"], wer, "Soll geändert (Differenz akzeptiert)",
                          notiz, {"rate_cent": row["rate_cent"]})
        z1 = z2 = None
        if zins > 0:
            z1 = core._zahlung_einfuegen(conn, {
                "richtung": "Ausgabe", "kategorie_schluessel": "zinsen", "steuerart": "Finanzierung",
                "betrag_cent": zins, "verwendung": f"Zinsen {d['bezeichnung']} {monat}",
                "bezahlt": "ja", "datum_zahlung": datum, "empfaenger": bank, "quelle": None, "notiz": notiz,
                "vorgangsbuchung": True,
            }, wer=wer, heute=heute)
            out["buchungen"].append({"art": "Zinsen", "id": z1["id"], "betrag": z1["betrag"]})
        if tilgung > 0:
            z2 = core._zahlung_einfuegen(conn, {
                "richtung": "Ausgabe", "kategorie_schluessel": "tilgung", "steuerart": "keine",
                "betrag_cent": tilgung, "verwendung": f"Tilgung {d['bezeichnung']} {monat}",
                "bezahlt": "ja", "datum_zahlung": datum, "empfaenger": bank, "quelle": None, "notiz": notiz,
                "vorgangsbuchung": True,
            }, wer=wer, heute=heute)
            out["buchungen"].append({"art": "Tilgung", "id": z2["id"], "betrag": z2["betrag"]})
        conn.execute("INSERT INTO darlehen_zahlung(darlehen_sollstellung_id, zins_zahlung_id, tilgung_zahlung_id, "
                     "zins_cent, tilgung_cent) VALUES (?,?,?,?,?)",
                     (row["id"], z1["id"] if z1 else None, z2["id"] if z2 else None, zins, tilgung))
        log_aenderung(conn, "darlehen", did, wer, "darlehen_rate_bestaetigt", notiz,
                      {"periode": periode, "datum": datum, "zins_cent": zins, "tilgung_cent": tilgung})
    out["offene_monate"] = soll_offen(conn, did, heute)
    return out
