"""Jahreswerte — die einzige Stelle, die Summen rechnet (PWA, Export, Tests). Integer-Cent."""
from . import config
from .db import get_setting
from .money import fmt_cent

Q355 = "Commerzbank 355K"
Q100 = "Commerzbank 100K"


def _zeilen(conn, bis_jahr: int):
    return conn.execute(
        "SELECT * FROM zahlung WHERE status='aktiv' AND kostenwirksam=1 AND jahr<=? ORDER BY jahr", (bis_jahr,)).fetchall()


def weg_topf_werte(conn, jahr: int) -> dict:
    """WEG-Topf und Erhaltungsrücklage, live aus den Buchungen (keine gespeicherten Salden).

    Basis ist `status='aktiv'` (nicht `kostenwirksam=1`: Vorschuss WEG ist 0). Zufluss = Hausgeld + Vorschuss WEG mit
    Vorzeichen (Erstattung/Rückzahlung = Einnahme = negativ); Minderung = Buchungen mit weg_topf=1 (Ausgabe positiv)."""
    def summe(sql, par=()):
        return conn.execute(sql, par).fetchone()[0] or 0

    kat = ("Hausgeld", "Vorschuss WEG")
    zufluss = "SELECT SUM(betrag_cent) FROM zahlung WHERE status='aktiv' AND kategorie IN (?,?) AND jahr{op}?"
    minderung = "SELECT SUM(betrag_cent) FROM zahlung WHERE status='aktiv' AND weg_topf=1 AND jahr{op}?"
    ruecklage = "SELECT SUM(betrag_cent) FROM zahlung WHERE status='aktiv' AND kategorie='Erhaltungsrücklage' AND jahr{op}?"
    bewegung = "SELECT SUM(betrag_cent) FROM ruecklage_bewegung WHERE jahr{op}?"
    zu_k, zu_j = summe(zufluss.format(op="<="), (*kat, jahr)), summe(zufluss.format(op="="), (*kat, jahr))
    mi_k, mi_j = summe(minderung.format(op="<="), (jahr,)), summe(minderung.format(op="="), (jahr,))
    vor_k = summe("SELECT SUM(betrag_cent) FROM zahlung WHERE status='aktiv' AND kategorie='Vorschuss WEG' AND jahr<=?", (jahr,))
    vor_j = summe("SELECT SUM(betrag_cent) FROM zahlung WHERE status='aktiv' AND kategorie='Vorschuss WEG' AND jahr=?", (jahr,))
    rz_k, rz_j = -summe(ruecklage.format(op="<="), (jahr,)), -summe(ruecklage.format(op="="), (jahr,))
    rb_k, rb_j = summe(bewegung.format(op="<="), (jahr,)), summe(bewegung.format(op="="), (jahr,))
    return {
        "weg_topf_cent": zu_k - mi_k,
        "weg_topf_zufluss_jahr_cent": zu_j,
        "weg_topf_minderung_jahr_cent": mi_j,
        "vorschuss_weg_cent": vor_k,                  # Vorschuss WEG kumuliert (Rückzahlung bereits abgezogen)
        "vorschuss_weg_jahr_cent": vor_j,
        "ruecklage_zugefuehrt_jahr_cent": rz_j,       # = ruecklage_cent (Split-Anteil aus dem Hausgeld)
        "ruecklage_bewegung_jahr_cent": rb_j,         # manuelle Bewegungen des Jahres
        "ruecklage_bestand_cent": rz_k + rb_k,        # kumuliert: Zuführungen aus Buchungen + manuelle Bewegungen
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

    ruecklauf = lambda rows: s(rows, kategorie="Darlehensrückfluss")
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
        "sofort_cent": s(j, steuerart="Sofort", bezahlt="ja"),  # inkl. negativer Rücklagen-Abzüge
        "zinsen_cent": s(j, kategorie="Zinsen"),
        "tilgung_cent": s(j, kategorie="Tilgung"),
        "ruecklage_cent": -s(j, kategorie="Erhaltungsrücklage"),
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
    w["anzeige"] = {k[:-5]: fmt_cent(v) for k, v in w.items() if k.endswith("_cent")}
    return w


def jahre(conn) -> list[int]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT jahr FROM zahlung WHERE status='aktiv' ORDER BY jahr")]
