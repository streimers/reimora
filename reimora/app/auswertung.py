"""Jahreswerte — die einzige Stelle, die Summen rechnet (PWA, Export, Tests). Integer-Cent.

0.13.0 (UI- & Funktions-Challenge): `kostenwirksam` entfällt — Kosten = `richtung='Ausgabe'`,
Einnahmen = `richtung='Einnahme'`. Ein WEG-Topf: Erhaltungsrücklage (betragsrichtig, positiv)
+ Vorschuss WEG − Ausgaben mit Häkchen „mindert WEG-Topf“ − Einnahmen mit Häkchen; Hausgeld
zählt nicht. Steuerrelevanz von Einnahmen hängt am Flag `steuerrelevant` der Buchungskategorie
(wirkt nur auf Einnahmen): `einnahmen_cent` zählt nur steuerrelevante Einnahmen, `einnahmen_alle_cent`
alle. Anzeige-Auswahl steht weiter in der Einstellung `auswertung_anzeige` (JSON-Array)."""
import json
import sqlite3

from . import config
from .core import Fehler
from .db import get_setting, set_setting
from .money import fmt_cent

Q355 = "Commerzbank 355K"
Q100 = "Commerzbank 100K"


def _zeilen(conn, bis_jahr: int):
    return conn.execute(
        "SELECT z.*, wk.text AS kategorie, wk.schluessel AS kategorie_schluessel, wk.steuerrelevant AS kategorie_steuerrelevant "
        "FROM zahlung z JOIN werteliste wk ON wk.id=z.kategorie_id "
        "WHERE z.status='aktiv' AND z.jahr<=? ORDER BY z.jahr", (bis_jahr,)).fetchall()


def steuer_cent(betrag_cent: int, prozent) -> int:
    """Kaufmännisch gerundeter Steueranteil je Buchung; Vorzeichen bleibt."""
    p = 100 if prozent is None else int(prozent)
    if p == 100:
        return int(betrag_cent)
    b = abs(int(betrag_cent))
    v = (b * p + 50) // 100
    return v if betrag_cent >= 0 else -v


# ---------------------------------------------------------------- WEG-Topf (ein Topf, 0.13.0)
_TOPF_KAT = ("erhaltungsruecklage", "vorschuss_weg")


def weg_topf_werte(conn, jahr: int) -> dict:
    """Topf = Erhaltungsrücklage (betragsrichtig, positiv) + Vorschuss WEG − Ausgaben/Einnahmen mit
    weg_topf=1 (betragsrichtig: Ausgaben positiv, Einnahmen negativ — Storno-Paare heben sich auf,
    deshalb netto je Posten). Hausgeld zählt nicht; manuelle Bewegungen gibt es nicht mehr."""
    def summe(sql, par=()):
        return conn.execute(sql, par).fetchone()[0] or 0

    rl = ("SELECT SUM(z.betrag_cent) FROM zahlung z JOIN werteliste w ON w.id=z.kategorie_id "
          "WHERE z.status='aktiv' AND w.schluessel='erhaltungsruecklage' AND z.richtung='Ausgabe' AND z.jahr{op}?")
    vo = ("SELECT SUM(z.betrag_cent) FROM zahlung z JOIN werteliste w ON w.id=z.kategorie_id "
          "WHERE z.status='aktiv' AND w.schluessel='vorschuss_weg' AND z.richtung='Ausgabe' AND z.jahr{op}?")
    mi = ("SELECT SUM(CASE richtung WHEN 'Ausgabe' THEN betrag_cent ELSE -betrag_cent END) "
          "FROM zahlung WHERE status='aktiv' AND weg_topf=1 AND jahr{op}?")
    rl_k, rl_j = summe(rl.format(op="<="), (jahr,)), summe(rl.format(op="="), (jahr,))
    vo_k, vo_j = summe(vo.format(op="<="), (jahr,)), summe(vo.format(op="="), (jahr,))
    mi_k, mi_j = summe(mi.format(op="<="), (jahr,)), summe(mi.format(op="="), (jahr,))
    zu_j = abs(rl_j) + abs(vo_j)
    return {
        "weg_topf_cent": abs(rl_k) + abs(vo_k) - mi_k,   # Bestand kumuliert bis Ende des Jahres = der eine Topf
        "weg_topf_zufluss_jahr_cent": zu_j,              # Zufluss des Jahres (Rücklage + Vorschuss)
        "weg_topf_minderung_jahr_cent": mi_j,           # Häkchen-Zeilen des Jahres (Ausgaben und Einnahmen)
        "ruecklage_zugefuehrt_jahr_cent": abs(rl_j),     # Zuführung aus dem Hausgeld (betragsrichtig)
        "vorschuss_weg_cent": abs(vo_k),                 # Vorschuss WEG kumuliert
        "vorschuss_weg_jahr_cent": abs(vo_j),
    }


def jahreswerte(conn, jahr: int) -> dict:
    alle = _zeilen(conn, jahr)
    j = [r for r in alle if r["jahr"] == jahr]

    def s(rows, **cond):
        t = 0
        for r in rows:
            if all((r[k] == v if not isinstance(v, (tuple, list)) else r[k] in v) for k, v in cond.items()):
                t += r["betrag_cent"]
        return t

    def s_st(rows, **cond):
        t = 0
        for r in rows:
            if all((r[k] == v if not isinstance(v, (tuple, list)) else r[k] in v) for k, v in cond.items()):
                t += steuer_cent(r["betrag_cent"], r["steueranteil_prozent"])
        return t

    # Restauszahlung (Einnahme Darlehensrückfluss) bleibt über die alte D34-Logik vom 100K-Kredit
    # abgezogen (Auflage 2, NOTES-0.13.0) — sonst verschiebt sich der Kredit-Rest um 5.334 €.
    # 0.14.2: unabhängig vom Zahlungsstatus — die Bank hat den Kredit schon gemindert.
    ruecklauf = s(alle, richtung="Einnahme", kategorie_schluessel="darlehensrueckfluss")
    w = {
        "jahr": jahr,
        "gesamt_cent": s(j, richtung="Ausgabe"),               # Excel D „Gesamtkosten“: alle Ausgaben (auch Vorschuss)
        "bezahlt_cent": s(j, richtung="Ausgabe", bezahlt="ja"),   # Excel D „Gesamt bezahlt“
        "offen_cent": s(j, richtung="Ausgabe", bezahlt="nein"),   # Excel D „noch offen“ — 0.14.2: gesamt = bezahlt + offen
        "einnahmen_alle_cent": -s(j, richtung="Einnahme"),     # alle Einnahmen (Dashboard/Kachel/Aufschlüsselung)
        "hausgeld_cent": s(j, richtung="Ausgabe", kategorie_schluessel="hausgeld"),
        "afa_wohnung_jahr_cent": s_st(j, steuerart="AfA Wohnung", bezahlt="ja"),
        "afa_wohnung_kumuliert_cent": s_st(alle, steuerart="AfA Wohnung", bezahlt="ja"),   # Sollzahl, siehe lokale Notizen
        "afa_wohnung_kumuliert_inkl_offen_cent": s_st(alle, steuerart="AfA Wohnung"),      # Excel-Zelle E (zählt offene Raten mit)
        "afa_kueche_jahr_cent": s_st(j, steuerart="AfA Küche", bezahlt="ja"),
        "afa_kueche_kumuliert_cent": s_st(alle, steuerart="AfA Küche", bezahlt="ja"),
        "afa_kueche_kumuliert_inkl_offen_cent": s_st(alle, steuerart="AfA Küche"),
        "finanzierung_cent": s_st(j, steuerart="Finanzierung", bezahlt="ja"),
        "sofort_cent": s_st(j, steuerart="Sofort", bezahlt="ja"),   # 0.14.2: nur Beglichen (kein n/a mehr)
        "zinsen_cent": s_st(j, kategorie_schluessel="zinsen", bezahlt="ja"),
        "tilgung_cent": s(j, kategorie_schluessel="tilgung", bezahlt="ja"),
        "ruecklage_cent": abs(s(j, richtung="Ausgabe", kategorie_schluessel="erhaltungsruecklage", bezahlt="ja")),   # Zuführung, immer positiv
        "kredit_355_jahr_cent": s(j, richtung="Ausgabe", quelle=Q355),
        "kredit_100_jahr_cent": s(j, richtung="Ausgabe", quelle=Q100),
        "kredit_355_cent": s(alle, richtung="Ausgabe", quelle=Q355),
        # Auflage 2 (NOTES-0.13.0): die Restauszahlung (Einnahme Darlehensrückfluss) muss weiter
        # vom 100K-Kredit abgezogen werden, sonst verschiebt sich der Kredit-Rest um 5.334 €.
        "kredit_100_cent": s(alle, richtung="Ausgabe", quelle=Q100) - ruecklauf,
        "anzahl_zeilen": len(j),
        "ausgaben_zeilen": sum(1 for r in j if r["richtung"] == "Ausgabe"),
        "einnahmen_zeilen": sum(1 for r in j if r["richtung"] == "Einnahme"),
        # 0.13.0-Fix 7: Zähler der Topf-Menge (Kategorie Erhaltungsrücklage/Vorschuss WEG oder Häkchen)
        # — dieselbe Menge wie /zahlungen?topf=1, für die Unterzeile der Kachel „WEG-Rücklagen“
        "topf_zeilen": sum(1 for r in j if r["kategorie_schluessel"] in ("erhaltungsruecklage", "vorschuss_weg") or r["weg_topf"]),
    }
    # 0.13.1 (Q-7/L-41): AfA-Basis/„davon bezahlt“ entfallen aus Jahreswerten und Anzeige — AfA lebt
    # nur noch in der Tabelle am Objekt und den zwei Jahreswerten im Steuer-Abschnitt (afa_*_kumuliert_*
    # bleiben interne Rechengrößen für den Golden-Vergleich mit der Excel E38/E39).
    w["kredit_gesamt_cent"] = w["kredit_355_cent"] + w["kredit_100_cent"]
    summe = int(get_setting(conn, "kredit_summe_cent", config.KREDIT_SUMME_CENT))
    w["kredit_rest_cent"] = summe - w["kredit_gesamt_cent"]
    w["eigenkapital_cent"] = s(alle) - s(alle, quelle=Q355) - s(alle, quelle=Q100)
    w.update(weg_topf_werte(conn, jahr))
    # 0.13.0 „Steuer“: Einnahmen nach Zuflussjahr — einnahmen_cent nur steuerrelevante Kategorien,
    # einnahmen_je_kategorie genauso; einnahmen_alle_je_kategorie zählt alle Einnahmen (Kachel-Aufschlüsselung).
    # 0.15.0 (A-215): auf Python umgestellt — SQL SUM(-betrag_cent) kann nicht je Zeile kaufmännisch runden;
    # der Anteil (steueranteil_prozent) fließt je Buchung über steuer_cent ein.
    try:
        ein_steuer = conn.execute(
            "SELECT z.betrag_cent, z.steueranteil_prozent, wk.text AS kategorie "
            "FROM zahlung z JOIN werteliste wk ON wk.id=z.kategorie_id "
            "WHERE z.status='aktiv' AND z.richtung='Einnahme' AND wk.steuerrelevant=1 "
            "AND COALESCE(z.steuerjahr, CAST(substr(z.datum_zahlung,1,4) AS INTEGER))=?",
            (jahr,)).fetchall()
    except sqlite3.OperationalError:
        # Schema < 19 (Migrationstest ruft jahreswerte vor der Migration auf): Spalte fehlt,
        # alter Python-Filter über alle (z.jahr<=jahr) — Anteil greift erst mit Schema 19 (100 %).
        # dict statt sqlite3.Row: der Fallback liefert keinen steueranteil_prozent-Schlüssel.
        ein_steuer = [{"betrag_cent": r["betrag_cent"], "steueranteil_prozent": 100, "kategorie": r["kategorie"]}
                      for r in alle
                      if r["richtung"] == "Einnahme" and r["kategorie_steuerrelevant"]
                      and (r["steuerjahr"] if r["steuerjahr"] is not None
                           else (int(r["datum_zahlung"][:4]) if r["datum_zahlung"] else None)) == jahr]
    w["einnahmen_cent"] = -sum(steuer_cent(r["betrag_cent"], r["steueranteil_prozent"]) for r in ein_steuer)
    gruppen = {}
    for r in ein_steuer:
        g = gruppen.setdefault(r["kategorie"], {"kategorie": r["kategorie"], "anzahl_zeilen": 0, "betrag_cent": 0})
        g["anzahl_zeilen"] += 1
        g["betrag_cent"] += -steuer_cent(r["betrag_cent"], r["steueranteil_prozent"])
    w["einnahmen_je_kategorie"] = sorted(gruppen.values(), key=lambda g: g["kategorie"].lower())
    w["einnahmen_alle_je_kategorie"] = [
        {"kategorie": r["kategorie"], "anzahl_zeilen": r["n"], "betrag_cent": -(r["s"] or 0)}
        for r in conn.execute(
            "SELECT wk.text AS kategorie, COUNT(*) AS n, SUM(z.betrag_cent) AS s FROM zahlung z "
            "JOIN werteliste wk ON wk.id=z.kategorie_id "
            "WHERE z.status='aktiv' AND z.richtung='Einnahme' "
            f"AND COALESCE(z.steuerjahr, CAST(substr(z.datum_zahlung,1,4) AS INTEGER))=? "
            "GROUP BY wk.text ORDER BY wk.text COLLATE NOCASE", (jahr,))]
    # 0.13.1 (Q-6/L-37): feste Aufschlüsselung aller Einnahmen im Buchungsjahr (zahlung.jahr, dieselbe
    # Basis wie einnahmen_alle_cent — kein NULL-Verlust über das Zuflussjahr); die Zeilen summieren
    # zur Kachel. Sonstiges = alle übrigen Kategorien (Vorschuss WEG, Darlehensrückfluss, künftige).
    w["einnahmen_alle_aufschl"] = einnahmen_alle_aufschl(conn, jahr)
    from . import afa
    w.update(afa.jahreswerte_fuer(conn, jahr))     # afa_wohnung_cent, afa_kueche_cent, afa_gesamt_cent
    w["anzeige"] = {k[:-5]: fmt_cent(v) for k, v in w.items() if k.endswith("_cent") and isinstance(v, int)}
    return w


# Fix (Luna 9): Zuordnung über werteliste.schluessel statt über Anzeigetexte —
# umbenannte Kategorien bleiben korrekt zugeordnet; Schlüssel kueche/stellplatz
# kommen seit Migration 016 aus dem Seed.
_AUF_SCHLUESSEL = (("kueche", "kueche"), ("stellplatz", "stellplatz"),
                   ("nebenkosten", "nebenkosten"), ("miete", "miete"))


def einnahmen_alle_aufschl(conn, jahr: int) -> dict:
    """0.13.1 (Q-6): {kueche, stellplatz, nebenkosten, miete, sonstiges} mit betrag_cent/anzahl_zeilen
    über alle aktiven Einnahmen des Buchungsjahres; Summe der Zeilen = einnahmen_alle_cent."""
    out = {key: {"betrag_cent": 0, "anzahl_zeilen": 0} for key, _ in _AUF_SCHLUESSEL}
    out["sonstiges"] = {"betrag_cent": 0, "anzahl_zeilen": 0}
    for r in conn.execute(
            "SELECT wk.schluessel AS schluessel, COUNT(*) AS n, SUM(z.betrag_cent) AS s FROM zahlung z "
            "JOIN werteliste wk ON wk.id=z.kategorie_id "
            "WHERE z.status='aktiv' AND z.richtung='Einnahme' AND z.jahr=? GROUP BY wk.schluessel", (jahr,)):
        key = dict(_AUF_SCHLUESSEL).get(r["schluessel"], "sonstiges")
        out[key]["betrag_cent"] += -(r["s"] or 0)
        out[key]["anzahl_zeilen"] += r["n"]
    return out


def alle_jahre(conn) -> dict:
    """0.13.1 (Q-1): Dashboard = Gesamtsicht über alle Jahre — Ausgaben nach Zahlungsstatus der
    aktiven Buchungen; Storno-Paare heben sich netto auf (beide Zeilen zählen mit entgegengesetztem
    Vorzeichen). Einnahmen zählen nicht (Q-10: „Unbezahlt“ = nur angelegte Ausgaben)."""
    def s(sql):
        return conn.execute(sql).fetchone()[0] or 0
    return {
        "bezahlt_cent": s("SELECT COALESCE(SUM(betrag_cent),0) FROM zahlung "
                          "WHERE status='aktiv' AND richtung='Ausgabe' AND bezahlt='ja'"),
        "offen_cent": s("SELECT COALESCE(SUM(betrag_cent),0) FROM zahlung "
                        "WHERE status='aktiv' AND richtung='Ausgabe' AND bezahlt='nein'"),
    }


def jahre(conn) -> list[int]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT jahr FROM zahlung WHERE status='aktiv' ORDER BY jahr")]


# ---------------------------------------------------------------- Anzeige-Auswahl (einstellung auswertung_anzeige)
ANZEIGE_GRUPPEN = (
    # 0.14.2: ohne_status entfällt — bezahlt kennt nur ja/nein, gesamt = bezahlt + offen
    ("Im Jahr", ("gesamt", "hausgeld", "bezahlt", "offen", "einnahmen_alle",
                 "finanzierung", "sofort", "zinsen", "tilgung")),
    ("Kumuliert bis", ("kredit_rest", "eigenkapital")),
    ("Steuer", ("einnahmen", "finanzierung", "sofort", "afa_wohnung", "afa_kueche")),
    ("WEG-Topf", ("weg_topf_zufluss_jahr", "weg_topf_minderung_jahr", "vorschuss_weg", "weg_topf")),
)
ANZEIGE_LABELS = {
    # 0.13.1 (Q-5/L-01): Statusbegriffe global — Beglichen/Unbezahlt statt „Ausgaben bezahlt/unbezahlt“
    "gesamt": "Ausgaben gesamt", "hausgeld": "Hausgeld", "bezahlt": "Beglichen",
    "offen": "Unbezahlt", "einnahmen_alle": "Einnahmen",
    "finanzierung": "Finanzierung", "sofort": "Sofort", "zinsen": "Zinsen", "tilgung": "Tilgung",
    "kredit_rest": "Kredit Rest", "eigenkapital": "Eigenkapital",
    "einnahmen": "Einnahmen (steuerrelevant)", "afa_wohnung": "AfA Gebäude", "afa_kueche": "AfA Küche",
    "weg_topf_zufluss_jahr": "Zufluss (Rücklage + Vorschuss)", "weg_topf_minderung_jahr": "Minderung (Häkchen)",
    "vorschuss_weg": "Vorschuss WEG (kumuliert)", "weg_topf": "WEG-Topf (Bestand)",
}
_KANDIDATEN = [k for _, gruppe in ANZEIGE_GRUPPEN for k in gruppe]


def anzeige_lesen(conn) -> dict:
    """Auswahl der Jahreswert-Blöcke; fehlt/leer = Standard (alles wie heute)."""
    roh = get_setting(conn, "auswertung_anzeige", "")
    try:
        auswahl = json.loads(roh) if roh else []
    except ValueError:
        auswahl = []
    return {"gruppen": [{"name": name, "kandidaten": [{"schluessel": k, "label": ANZEIGE_LABELS[k]}
                                                      for k in gruppe]}
                         for name, gruppe in ANZEIGE_GRUPPEN],
            "auswahl": [k for k in (auswahl or []) if k in _KANDIDATEN]}


def anzeige_setzen(conn, auswahl) -> dict:
    if not isinstance(auswahl, list):
        raise Fehler("auswahl: Liste der Anzeige-Schlüssel erwartet")
    unbekannt = [k for k in auswahl if k not in _KANDIDATEN]
    if unbekannt:
        raise Fehler(f"unbekannter Anzeige-Schlüssel: {unbekannt[0]} (erlaubt: {', '.join(_KANDIDATEN)})")
    from .db import tx
    with tx(conn):
        set_setting(conn, "auswertung_anzeige", json.dumps(auswahl, ensure_ascii=False))
    return anzeige_lesen(conn)
