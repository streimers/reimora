from datetime import date

import pytest

from app import auswertung, core


def ausgabe(conn, **kw):
    d = {"verwendung": "Test", "betrag": "100,00", "richtung": "Ausgabe", "steuerart": "Sofort"}
    d.update(kw)
    return core.zahlung_anlegen(conn, d)


def test_steuerjahr_ist_zuflussjahr_nicht_rechnungsjahr(conn):
    z = ausgabe(conn, datum_rechnung="2026-11-20", datum_zahlung="2027-02-03", bezahlt="ja")
    assert z["steuerjahr"] == 2027 and z["jahr"] == 2027            # Zahlung 2027 schlägt Rechnung 2026
    assert z["steuerjahr_hinweis"] is None


def test_offener_posten_ohne_steuerjahr_jahr_nach_rechnung(conn):
    z = ausgabe(conn, datum_rechnung="2026-11-20", bezahlt="nein")
    assert z["steuerjahr"] is None and z["jahr"] == 2026
    z2 = core.zahlung_aendern(conn, z["id"], {"bezahlt": "ja", "datum_zahlung": "2027-01-15"}, "bezahlt")
    assert z2["steuerjahr"] == 2027 and z2["jahr"] == 2027
    z3 = core.zahlung_aendern(conn, z["id"], {"bezahlt": "nein", "datum_zahlung": None}, "zurück")
    assert z3["steuerjahr"] is None and z3["jahr"] == 2026


def test_bezahlt_ja_braucht_datum(conn):
    with pytest.raises(core.Fehler):
        ausgabe(conn, bezahlt="ja")
    z = ausgabe(conn, bezahlt="nein")
    with pytest.raises(core.Fehler):
        core.zahlung_aendern(conn, z["id"], {"bezahlt": "ja"}, "x")


@pytest.mark.parametrize("dz,alt", [("2026-12-22", 2027), ("2026-12-31", 2027), ("2027-01-10", 2026), ("2027-01-02", 2026)])
def test_zehn_tage_fenster_warnt(conn, dz, alt):
    z = ausgabe(conn, datum_zahlung=dz)
    h = z["steuerjahr_hinweis"]
    assert h and h["alternative"] == alt and "§ 11" in h["hinweis"]
    assert z["steuerjahr"] == int(dz[:4])                            # Standard = Zahlungsjahr, nie automatisch geschoben


@pytest.mark.parametrize("dz", ["2026-12-21", "2027-01-11", "2026-06-15"])
def test_ausserhalb_fenster_keine_warnung(conn, dz):
    assert ausgabe(conn, datum_zahlung=dz)["steuerjahr_hinweis"] is None


def test_entscheidung_per_hand_im_fenster(conn):
    z = ausgabe(conn, datum_zahlung="2026-12-28", steuerjahr=2027, grund="Dauerauftrag, Fälligkeit 01.01.")
    assert z["steuerjahr_herkunft"] == "manuell"
    assert z["steuerjahr"] == 2027 and z["jahr"] == 2027
    w = auswertung.jahreswerte(conn, 2027)
    assert w["sofort_cent"] == 10000 and auswertung.jahreswerte(conn, 2026)["sofort_cent"] == 0
    z2 = core.zahlung_aendern(conn, z["id"], {"steuerjahr": 2026}, "doch Zahlungsjahr")
    assert z2["steuerjahr"] == 2026 and z2["jahr"] == 2026
    assert [r["aktion"] for r in core.verlauf(conn, "zahlung", z["id"])][0] == "geändert"   # 0.13.1 (L-08): neueste zuerst


def test_herkunft_auto_manuell_und_grund_pflicht(conn):
    z = ausgabe(conn, datum_zahlung="2026-12-28")
    assert z["steuerjahr_herkunft"] == "auto"
    with pytest.raises(core.Fehler):
        core.zahlung_aendern(conn, z["id"], {"steuerjahr": 2027}, "")
    with pytest.raises(core.Fehler):
        ausgabe(conn, datum_zahlung="2026-12-28", steuerjahr=2027)          # ohne Grund
    z2 = core.zahlung_aendern(conn, z["id"], {"steuerjahr": 2027}, "Fälligkeit 1.1.")
    assert (z2["steuerjahr"], z2["steuerjahr_herkunft"]) == (2027, "manuell")
    a = conn.execute("SELECT grund, vorher_json FROM aenderung WHERE tabelle='zahlung' AND datensatz_id=? ORDER BY id DESC LIMIT 1",
                     (z["id"],)).fetchone()
    assert a["grund"] == "Fälligkeit 1.1." and "auto" in a["vorher_json"]
    # 0.12.0 (S4b): Handentscheidung (manuell) bleibt bei neuen Zahlungsdaten stehen — nur
    # auto/regel werden neu gerechnet; jahr folgt weiter dem Datum.
    z3 = core.zahlung_aendern(conn, z["id"], {"datum_zahlung": "2026-06-01"}, "Datum korrigiert")
    assert (z3["steuerjahr"], z3["steuerjahr_herkunft"]) == (2027, "manuell")
    z4 = core.zahlung_aendern(conn, z["id"], {"steuerjahr": 2026}, "doch Zahlungsjahr, neue Wahl")
    assert (z4["steuerjahr"], z4["steuerjahr_herkunft"]) == (2026, "manuell")
    o = ausgabe(conn, bezahlt="nein")
    assert o["steuerjahr_herkunft"] is None


def test_rechnung_30_12_zahlung_02_01_ist_steuerjahr_nach(conn):
    z = ausgabe(conn, datum_rechnung="2026-12-30", datum_zahlung="2027-01-02", bezahlt="ja")
    assert z["steuerjahr"] == 2027 and z["steuerjahr_hinweis"]["alternative"] == 2026      # Fenster warnt, Standard = Zufluss
    assert z["steuerjahr_herkunft"] == "auto"


def test_manuelles_steuerjahr_ausserhalb_fenster_abgelehnt(conn):
    with pytest.raises(core.Fehler):
        ausgabe(conn, datum_zahlung="2026-06-15", steuerjahr=2027)
    with pytest.raises(core.Fehler):
        ausgabe(conn, datum_zahlung="2026-12-28", steuerjahr=2028)
    with pytest.raises(core.Fehler):
        ausgabe(conn, bezahlt="nein", steuerjahr=2026)


def test_import_steuerjahr_gleich_blattjahr(conn, fixture_xlsx):
    from app import importer
    importer.excel_importieren(conn, fixture_xlsx, wer="t")
    abw = conn.execute("SELECT COUNT(*) FROM zahlung WHERE bezahlt='ja' AND (steuerjahr IS NULL OR steuerjahr<>jahr)").fetchone()[0]
    assert abw == 0
    assert conn.execute("SELECT COUNT(*) FROM zahlung WHERE bezahlt<>'ja' AND steuerjahr IS NOT NULL").fetchone()[0] == 0
    w = auswertung.jahreswerte(conn, 2026)
    assert (w["bezahlt_cent"], w["finanzierung_cent"], w["sofort_cent"]) == (26637902, 661715, 41187)
    assert w["afa_wohnung_kumuliert_cent"] == 43406380


def test_import_herkunft_auto(conn, fixture_xlsx):
    from app import importer
    importer.excel_importieren(conn, fixture_xlsx, wer="t")
    assert conn.execute("SELECT COUNT(*) FROM zahlung WHERE bezahlt='ja' AND steuerjahr_herkunft<>'auto'").fetchone()[0] == 0


def test_jahr_funktion_reihenfolge():
    assert core._jahr({"datum_rechnung": "2026-11-01", "datum_zahlung": "2027-01-05"}) == 2027
    assert core._jahr({"datum_rechnung": "2026-11-01"}) == 2026
