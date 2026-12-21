"""Jahreswerte — die einzige Stelle, die Summen rechnet (PWA, Export, Tests). Integer-Cent."""
from . import config
from .db import get_setting
from .money import fmt_cent

Q355 = "Commerzbank 355K"
Q100 = "Commerzbank 100K"


def _zeilen(conn, bis_jahr: int):
    return conn.execute(
        "SELECT * FROM zahlung WHERE status='aktiv' AND kostenwirksam=1 AND jahr<=? ORDER BY jahr", (bis_jahr,)).fetchall()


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
    w["anzeige"] = {k[:-5]: fmt_cent(v) for k, v in w.items() if k.endswith("_cent")}
    return w


def jahre(conn) -> list[int]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT jahr FROM zahlung WHERE status='aktiv' ORDER BY jahr")]
