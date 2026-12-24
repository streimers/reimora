"""Jahreswerte — die einzige Stelle, die Summen rechnet (PWA, Export, Tests). Integer-Cent.

A-106 (0.11.0): Kategorien vergleichen über werteliste.schluessel (Text ist pflegbar).
A-102 (W2): „Selbst filtern“ liefert Zusatzwerte je Kategorie, ohne die Jahreswerte zu ändern;
die Anzeige-Auswahl steht in einstellung „auswertung_anzeige“ (JSON-Array, fehlt/leer = Standard)."""
import json

from . import config, wertelisten
from .core import Fehler
from .db import get_setting, set_setting
from .money import fmt_cent

Q355 = "Commerzbank 355K"
Q100 = "Commerzbank 100K"


def _zeilen(conn, bis_jahr: int):
    return conn.execute(
        "SELECT z.*, wk.text AS kategorie, wk.schluessel AS kategorie_schluessel "
        "FROM zahlung z JOIN werteliste wk ON wk.id=z.kategorie_id "
        "WHERE z.status='aktiv' AND z.kostenwirksam=1 AND z.jahr<=? ORDER BY z.jahr", (bis_jahr,)).fetchall()


def weg_topf_werte(conn, jahr: int) -> dict:
    """WEG-Topf und Erhaltungsrücklage, live aus den Buchungen (keine gespeicherten Salden).

    Basis ist `status='aktiv'` (nicht `kostenwirksam=1`: Vorschuss WEG ist 0). Zufluss = Hausgeld + Vorschuss WEG
    (Schlüssel) mit Vorzeichen (Erstattung/Rückzahlung = Einnahme = negativ); Minderung = Buchungen mit
    weg_topf=1 (Ausgabe positiv)."""
    def summe(sql, par=()):
        return conn.execute(sql, par).fetchone()[0] or 0

    zufluss = ("SELECT SUM(betrag_cent) FROM zahlung z JOIN werteliste w ON w.id=z.kategorie_id "
               "WHERE z.status='aktiv' AND w.schluessel IN ('hausgeld','vorschuss_weg') AND z.jahr{op}?")
    minderung = "SELECT SUM(betrag_cent) FROM zahlung WHERE status='aktiv' AND weg_topf=1 AND jahr{op}?"
    ruecklage = ("SELECT SUM(betrag_cent) FROM zahlung z JOIN werteliste w ON w.id=z.kategorie_id "
                 "WHERE z.status='aktiv' AND w.schluessel='erhaltungsruecklage' AND z.jahr{op}?")
    verbrauch = ("SELECT SUM(betrag_cent) FROM zahlung z JOIN werteliste w ON w.id=z.kategorie_id "
                 "WHERE z.status='aktiv' AND w.schluessel='ruecklage_verbraucht' AND z.jahr{op}?")
    bewegung = "SELECT SUM(betrag_cent) FROM ruecklage_bewegung WHERE jahr{op}?"
    zu_k, zu_j = summe(zufluss.format(op="<="), (jahr,)), summe(zufluss.format(op="="), (jahr,))
    mi_k, mi_j = summe(minderung.format(op="<="), (jahr,)), summe(minderung.format(op="="), (jahr,))
    vor_k = summe("SELECT SUM(betrag_cent) FROM zahlung z JOIN werteliste w ON w.id=z.kategorie_id "
                  "WHERE z.status='aktiv' AND w.schluessel='vorschuss_weg' AND z.jahr<=?", (jahr,))
    vor_j = summe("SELECT SUM(betrag_cent) FROM zahlung z JOIN werteliste w ON w.id=z.kategorie_id "
                  "WHERE z.status='aktiv' AND w.schluessel='vorschuss_weg' AND z.jahr=?", (jahr,))
    rz_k, rz_j = -summe(ruecklage.format(op="<="), (jahr,)), -summe(ruecklage.format(op="="), (jahr,))
    rv_k, rv_j = summe(verbrauch.format(op="<="), (jahr,)), summe(verbrauch.format(op="="), (jahr,))
    rb_k, rb_j = summe(bewegung.format(op="<="), (jahr,)), summe(bewegung.format(op="="), (jahr,))
    return {
        "weg_topf_cent": zu_k - mi_k,
        "weg_topf_zufluss_jahr_cent": zu_j,
        "weg_topf_minderung_jahr_cent": mi_j,
        "vorschuss_weg_cent": vor_k,                  # Vorschuss WEG kumuliert (Rückzahlung bereits abgezogen)
        "vorschuss_weg_jahr_cent": vor_j,
        "ruecklage_zugefuehrt_jahr_cent": rz_j,       # = ruecklage_cent (Split-Anteil aus dem Hausgeld)
        "ruecklage_bewegung_jahr_cent": rb_j,         # manuelle Bewegungen des Jahres
        "ruecklage_verbraucht_jahr_cent": rv_j,       # 0.12.0: von der WEG verbraucht (kein Geldabfluss)
        "ruecklage_bestand_cent": rz_k + rb_k - rv_k,  # kumuliert; Verbrauch mindert den Bestand (darf negativ sein)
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

    # 0.12.0 (S4a): Schlüssel statt Text (A-124). bezahlt-Filter nur auf echte Zahlungen — die
    # Restauszahlung (Korrekturpost, bezahlt='n/a', kein Geldabfluss) muss weiter zählen,
    # sonst brechen Kredit-Rest/Golden H40 (10.000.000 €).
    ruecklauf = lambda rows: s(rows, kategorie_schluessel="darlehensrueckfluss", bezahlt=("ja", "n/a"))
    w = {
        "jahr": jahr,
        "gesamt_cent": s(j),                                   # Excel D „Gesamtkosten“ (alle Zeilen)
        "bezahlt_cent": s(j, bezahlt="ja"),                     # Excel D „Gesamt bezahlt“
        "offen_cent": s(j, bezahlt="nein"),                     # Excel D „noch offen“
        "afa_wohnung_jahr_cent": s(j, steuerart="AfA Wohnung", bezahlt="ja"),
        "afa_wohnung_kumuliert_cent": s(alle, steuerart="AfA Wohnung", bezahlt="ja"),   # Sollzahl, siehe lokale Notizen
        "afa_wohnung_kumuliert_inkl_offen_cent": s(alle, steuerart="AfA Wohnung"),      # Excel-Zelle E (zählt offene Raten mit)
        "afa_kueche_jahr_cent": s(j, steuerart="AfA Küche", bezahlt="ja"),
        "afa_kueche_kumuliert_cent": s(alle, steuerart="AfA Küche", bezahlt="ja"),
        "afa_kueche_kumuliert_inkl_offen_cent": s(alle, steuerart="AfA Küche"),
        "finanzierung_cent": s(j, steuerart="Finanzierung", bezahlt="ja"),
        "sofort_cent": s(j, steuerart="Sofort", bezahlt=("ja", "n/a")),   # 0.12.0: auch Rücklage-Verbrauch (n/a); inkl. negativer Rücklagen-Abzüge
        "zinsen_cent": s(j, kategorie_schluessel="zinsen", bezahlt="ja"),
        "tilgung_cent": s(j, kategorie_schluessel="tilgung", bezahlt="ja"),
        "ruecklage_cent": -s(j, kategorie_schluessel="erhaltungsruecklage", bezahlt="ja"),
        "kredit_355_jahr_cent": s(j, quelle=Q355),
        "kredit_100_jahr_cent": s(j, quelle=Q100),
        "kredit_355_cent": s(alle, quelle=Q355),
        "kredit_100_cent": s(alle, quelle=Q100) - ruecklauf(alle),   # Excel: … − D34 (Restauszahlung zählt zurück)
    }
    # Leitwert (Sören 21.12.): AfA hängt an den Anschaffungskosten, nicht am Zahlungsstand → inkl. offener Raten;
    # „davon bezahlt“ ist die Zahlungsstand-Sicht (= bisherige Sollzahl 434.063,80).
    w["afa_wohnung_leitwert_cent"] = w["afa_wohnung_kumuliert_inkl_offen_cent"]
    w["afa_wohnung_davon_bezahlt_cent"] = w["afa_wohnung_kumuliert_cent"]
    w["afa_kueche_leitwert_cent"] = w["afa_kueche_kumuliert_inkl_offen_cent"]
    w["afa_kueche_davon_bezahlt_cent"] = w["afa_kueche_kumuliert_cent"]
    w["kredit_gesamt_cent"] = w["kredit_355_cent"] + w["kredit_100_cent"]
    summe = int(get_setting(conn, "kredit_summe_cent", config.KREDIT_SUMME_CENT))
    w["kredit_rest_cent"] = summe - w["kredit_gesamt_cent"]
    w["eigenkapital_cent"] = s(alle) - s(alle, quelle=Q355) - s(alle, quelle=Q100)
    w["anzahl_zeilen"] = len(j)
    w.update(weg_topf_werte(conn, jahr))
    # 0.12.0 „Steuer“: Einnahmen nach Zuflussjahr (wie das Blatt „Einnahmen“, S6), gerechnete AfA
    # (Rechengröße, nicht mit den gebuchten afa_*_kumuliert_* verwechseln) und Einkünfte.
    from . import afa
    w["einnahmen_cent"] = conn.execute(
        "SELECT COALESCE(SUM(-betrag_cent),0) FROM zahlung "
        "WHERE status='aktiv' AND richtung='Einnahme' AND kostenwirksam=0 "
        "AND COALESCE(steuerjahr, CAST(substr(datum_zahlung,1,4) AS INTEGER))=?", (jahr,)).fetchone()[0] or 0
    w["einnahmen_je_kategorie"] = [
        {"kategorie": r["kategorie"], "anzahl_zeilen": r["n"], "betrag_cent": -(r["s"] or 0)}
        for r in conn.execute(
            "SELECT w2.text AS kategorie, COUNT(*) AS n, SUM(z.betrag_cent) AS s FROM zahlung z "
            "JOIN werteliste w2 ON w2.id=z.kategorie_id "
            "WHERE z.status='aktiv' AND z.richtung='Einnahme' AND z.kostenwirksam=0 "
            "AND COALESCE(z.steuerjahr, CAST(substr(z.datum_zahlung,1,4) AS INTEGER))=? "
            "GROUP BY w2.text ORDER BY w2.text COLLATE NOCASE", (jahr,))]
    w.update(afa.jahreswerte_fuer(conn, jahr))
    w["einkuenfte_cent"] = w["einnahmen_cent"] - w["finanzierung_cent"] - w["sofort_cent"] - w["afa_gesamt_cent"]
    w["anzeige"] = {k[:-5]: fmt_cent(v) for k, v in w.items() if k.endswith("_cent")}
    return w


def jahre(conn) -> list[int]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT jahr FROM zahlung WHERE status='aktiv' ORDER BY jahr")]


# ---------------------------------------------------------------- W2: „Selbst filtern“ (A-102, U-09)
def filter_werte(conn, jahr: int, kategorien=None, von=None, bis=None) -> dict:
    """Filter über dasselbe Jahr wie `jahreswerte` (Jahr über zahlung.jahr, nicht über das Datum);
    Zeilen mit status='aktiv' (Storno-Gegenbuchungen zählen mit, ausgeblendete nicht).
    Summen mit gespeichertem Vorzeichen (Einnahme negativ); bezahlt='n/a' zählt nur in gesamt_cent."""
    from .core import _iso
    ids = [wertelisten.id_aus_text(conn, "zahlung_kategorie", k) for k in (kategorien or [])]
    w, p = ["z.status='aktiv'", "z.jahr=?"], [int(jahr)]
    if ids:
        w.append(f"z.kategorie_id IN ({','.join('?' * len(ids))})"); p.extend(ids)
    von, bis = _iso(von, "von"), _iso(bis, "bis")
    if von and bis and von > bis:
        raise Fehler("von liegt nach bis")
    for feld, wert in (("von", von), ("bis", bis)):
        if wert:        # Datumsfilter: Zeilen ohne Datum fallen dann raus
            w.append(f"COALESCE(z.datum_zahlung, z.datum_rechnung, z.faellig) {'>=' if feld == 'von' else '<='} ?")
            p.append(wert)
    where = " AND ".join(w)
    daten = conn.execute(
        "SELECT z.*, wk.text AS kategorie FROM zahlung z JOIN werteliste wk ON wk.id=z.kategorie_id "
        f"WHERE {where}", p).fetchall()
    je = {}
    for r in daten:
        e = je.setdefault(r["kategorie"], {"kategorie": r["kategorie"], "anzahl_zeilen": 0,
                                            "gesamt_cent": 0, "bezahlt_cent": 0, "offen_cent": 0})
        e["anzahl_zeilen"] += 1
        e["gesamt_cent"] += r["betrag_cent"]
        if r["bezahlt"] == "ja":
            e["bezahlt_cent"] += r["betrag_cent"]
        elif r["bezahlt"] == "nein":
            e["offen_cent"] += r["betrag_cent"]
    return {
        "anzahl_zeilen": len(daten),
        "gesamt_cent": sum(r["betrag_cent"] for r in daten),
        "bezahlt_cent": sum(r["betrag_cent"] for r in daten if r["bezahlt"] == "ja"),
        "offen_cent": sum(r["betrag_cent"] for r in daten if r["bezahlt"] == "nein"),
        "kategorien": [r["text"] for r in conn.execute(
            "SELECT text FROM werteliste WHERE liste='zahlung_kategorie' AND id IN "
            f"({','.join('?' * len(ids))}) ORDER BY text COLLATE NOCASE", ids)] if ids else None,
        "von": von, "bis": bis,
        "je_kategorie": [je[k] for k in sorted(je, key=str.casefold)],
    }


# ---------------------------------------------------------------- W2: Anzeige-Auswahl (einstellung auswertung_anzeige)
ANZEIGE_GRUPPEN = (
    ("Weitere Jahreswerte", ("gesamt", "afa_wohnung_leitwert", "afa_wohnung_davon_bezahlt",
                             "afa_kueche_leitwert", "finanzierung", "sofort", "zinsen", "kredit_rest",
                             "eigenkapital", "tilgung", "ruecklage")),
    ("Steuer", ("einnahmen", "afa_wohnung", "afa_kueche", "afa_gesamt", "einkuenfte")),
    ("WEG-Topf und Rücklage", ("weg_topf", "weg_topf_zufluss_jahr", "weg_topf_minderung_jahr",
                               "vorschuss_weg", "ruecklage_bestand", "ruecklage_zugefuehrt_jahr",
                               "ruecklage_verbraucht_jahr", "ruecklage_bewegung_jahr")),
)
ANZEIGE_LABELS = {
    "gesamt": "Gesamtkosten", "afa_wohnung_leitwert": "AfA Basis (inkl. offener Raten)",
    "afa_wohnung_davon_bezahlt": "davon bezahlt", "afa_kueche_leitwert": "AfA Küche (inkl. offener Raten)",
    "finanzierung": "Finanzierung", "sofort": "Sofort", "zinsen": "Zinsen", "kredit_rest": "Kredit Rest",
    "eigenkapital": "Eigenkapital", "tilgung": "Tilgung", "ruecklage": "Rücklage",
    "weg_topf": "WEG-Topf (kumuliert)", "weg_topf_zufluss_jahr": "Zufluss an die WEG",
    "weg_topf_minderung_jahr": "Minderung WEG-Topf", "vorschuss_weg": "Vorschuss WEG (kumuliert)",
    "ruecklage_bestand": "Erhaltungsrücklage Bestand", "ruecklage_zugefuehrt_jahr": "Rücklage: Zuführung aus Hausgeld",
    "ruecklage_bewegung_jahr": "Rücklage: manuelle Bewegungen",
    "einnahmen": "Einnahmen", "afa_wohnung": "AfA Wohnung (berechnet)", "afa_kueche": "AfA Küche (berechnet)",
    "afa_gesamt": "AfA gesamt", "einkuenfte": "Einkünfte (Einnahmen − Werbungskosten)",
    "ruecklage_verbraucht_jahr": "Rücklage: von der WEG verbraucht",
}
_KANDIDATEN = [k for _, gruppe in ANZEIGE_GRUPPEN for k in gruppe]


def anzeige_lesen(conn) -> dict:
    """Auswahl der beiden Jahreswert-Blöcke; fehlt/leer = Standard (alles wie heute)."""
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
