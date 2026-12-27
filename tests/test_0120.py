"""0.12.0 „Steuer“: Migration 013, AfA-Engine (Golden zuerst), neue Jahreswerte,
Rücklage-Verbrauch, Regel-Fixes (bezahlt-Filter, 10-Tage-Vorschlag)."""
import sqlite3

import pytest

from app import afa, auswertung, core, stammdaten
from app.core import Fehler


def ausgabe(conn, **kw):
    d = {"verwendung": "Test", "betrag": "100,00", "richtung": "Ausgabe", "steuerart": "Sofort",
         "kategorie": "Sonstiges"}
    d.update(kw)
    return core.zahlung_anlegen(conn, d)


# ---------------------------------------------------------------- S1: Migration 013
def _baue_bis(pfad, bis):
    """DB auf Schema-Stand `bis` bauen — wie migrate(), nur eben nur bis `bis`."""
    from app import db
    c = sqlite3.connect(pfad, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    for n, sql in db._migrations():
        if n > bis:
            break
        if n in db.OHNE_FK:
            c.execute("PRAGMA foreign_keys=OFF")
        c.execute("BEGIN IMMEDIATE")
        for stmt in db._split(sql):
            c.execute(stmt)
        if n in db.NACH_MIGRATION:
            db.NACH_MIGRATION[n](c)
        c.execute(f"PRAGMA user_version = {n}")
        c.execute("COMMIT")
        if n in db.OHNE_FK:
            c.execute("PRAGMA foreign_key_check").fetchall()
            c.execute("PRAGMA foreign_keys=ON")
    return c


def test_migration_013_auf_alter_db(data_dir, tmp_path):
    """DB auf Stand 12 bauen (wie 0.11.1 sie hinterlässt), dann auf 13 migrieren:
    Spalten da, CHECK erweitert, Kategorie + Schlüssel da, Fremdschlüssel sauber."""
    from app import db
    pfad = data_dir / "alt.sqlite"
    c0 = _baue_bis(pfad, 12)
    c0.execute("INSERT INTO objekt(bezeichnung) VALUES ('Alt')")
    c0.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,kategorie_id,bezahlt,steuerjahr,steuerjahr_herkunft) "
               "VALUES (2026,'Alt',1000,'Ausgabe',(SELECT id FROM werteliste WHERE liste='zahlung_kategorie' AND schluessel='sonstiges'),'ja',2026,'auto')")
    c0.close()
    c = db.connect(pfad)
    assert db.migrate(c) == 19 and c.execute("PRAGMA user_version").fetchone()[0] == 19
    cols = [r["name"] for r in c.execute("PRAGMA table_info(objekt)")]
    assert all(x in cols for x in ("bodenwert_cent", "afa_beginn", "afa_methode", "afa_wechsel_jahr"))
    ddl = c.execute("SELECT sql FROM sqlite_master WHERE name='zahlung'").fetchone()[0]
    assert "CHECK (steuerjahr_herkunft IN ('auto','manuell','regel'))" in ddl
    assert not c.execute("PRAGMA foreign_key_check").fetchall()
    assert c.execute("SELECT COUNT(*) FROM zahlung").fetchone()[0] == 1   # Neubau übernimmt alles
    wl = {r["schluessel"]: r["text"] for r in c.execute(
        "SELECT schluessel, text FROM werteliste WHERE liste='zahlung_kategorie' AND schluessel IS NOT NULL")}
    assert wl["ruecklage_verbraucht"] == "Erhaltungsrücklage verbraucht"
    assert wl["nebenkosten"] == "Nebenkosten" and wl["versicherung"] == "Versicherung"
    # dritter CHECK-Wert schreibbar
    c.execute("UPDATE zahlung SET steuerjahr_herkunft='regel' WHERE id=1")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE zahlung SET steuerjahr_herkunft='traum' WHERE id=1")
    c.close()


def test_frische_und_migrierte_db_gleicher_seed(data_dir, tmp_path):
    """Frisch migrierte DB und DB, die von v12 auf v13 kommt, haben dieselbe Werteliste."""
    from app import db
    alt = tmp_path / "alt.sqlite"
    _baue_bis(alt, 12).close()
    c1 = db.connect(alt); db.migrate(c1)
    c2 = db.connect(); db.migrate(c2)
    q = "SELECT liste, text, schluessel, gilt_fuer FROM werteliste ORDER BY liste, text"
    assert [tuple(r) for r in c1.execute(q)] == [tuple(r) for r in c2.execute(q)]
    c1.close(); c2.close()


# ---------------------------------------------------------------- S1: Objektfelder
def test_objekt_steuerfelder_anlegen_aendern_loeschen(conn):
    o = stammdaten.objekt_anlegen(conn, {"bezeichnung": "G24", "bodenwert": "15.710,31",
                                         "afa_beginn": "2027-01", "afa_methode": "degressiv", "afa_wechsel_jahr": 2041})
    assert (o["bodenwert_cent"], o["afa_beginn"], o["afa_methode"]) == (1571031, "2027-01", "degressiv")
    d = stammdaten.objekt_detail(conn, o["id"])["steuer"]
    assert d is not None and d["gebaeude_basis_cent"] == 0
    assert d["hinweis"] and "Bodenwert" in d["hinweis"]            # Buchungen fehlen noch
    # leere Strings löschen (NULL, nicht "")
    o2 = stammdaten.objekt_aendern(conn, o["id"], {"bodenwert": "", "afa_methode": "", "afa_wechsel_jahr": "", "grund": "Test"}, wer="t")
    assert (o2["bodenwert_cent"], o2["afa_methode"], o2["afa_wechsel_jahr"]) == (None, None, None)
    assert stammdaten.objekt_detail(conn, o["id"])["steuer"] is None   # weder Methode noch Bodenwert
    with pytest.raises(Fehler):
        stammdaten.objekt_aendern(conn, o["id"], {"afa_methode": "degressiv", "afa_beginn": ""}, wer="t")  # Beginn fehlt
    with pytest.raises(Fehler):
        stammdaten.objekt_aendern(conn, o["id"], {"afa_methode": "degressiv", "afa_beginn": "2027-01",
                                                  "afa_wechsel_jahr": 2026}, wer="t")     # vor Startjahr
    with pytest.raises(Fehler):
        stammdaten.objekt_aendern(conn, o["id"], {"afa_methode": "linear", "afa_beginn": "2027-13"}, wer="t")
    with pytest.raises(Fehler):
        stammdaten.objekt_aendern(conn, o["id"], {"bodenwert_cent": -5}, wer="t")


def test_afa_nur_an_einem_objekt(conn):
    stammdaten.objekt_anlegen(conn, {"bezeichnung": "A", "afa_beginn": "2027-01", "afa_methode": "linear"})
    with pytest.raises(Fehler, match="nur an einem Objekt"):
        stammdaten.objekt_anlegen(conn, {"bezeichnung": "B", "afa_beginn": "2028-01", "afa_methode": "linear"})
    b = stammdaten.objekt_anlegen(conn, {"bezeichnung": "B"})
    with pytest.raises(Fehler, match="nur an einem Objekt"):
        stammdaten.objekt_aendern(conn, b["id"], {"afa_methode": "degressiv", "afa_beginn": "2028-01",
                                                 "afa_wechsel_jahr": 2041}, wer="t")   # Wechseljahr sonst vor der Objekt-Prüfung


# ---------------------------------------------------------------- S2: AfA-Golden
def _goldendb(conn, basis=True):
    """Objekt mit G24-Werten: Bodenwert 15.710,31 €, Beginn 2027-01; Basis 518.879,80 € (nur wenn
    basis=True — nach dem Fixture-Import stehen die AfA-Buchungen schon da); Küchen-Buchung wird
    auf bezahlt 2027-01 gestellt (Start der Küchen-AfA)."""
    stammdaten.objekt_anlegen(conn, {"bezeichnung": "G24", "bodenwert_cent": 1571031,
                                     "afa_beginn": "2027-01", "afa_methode": "degressiv", "afa_wechsel_jahr": 2041})
    if basis:
        core.zahlung_anlegen(conn, {"verwendung": "AfA Basis", "betrag_cent": 51887980, "richtung": "Ausgabe",
                                    "kategorie": "Kaufpreis", "steuerart": "AfA Wohnung", "bezahlt": "nein",
                                    "datum_rechnung": "2026-01-05"})
    k = conn.execute("SELECT id, bezahlt FROM zahlung WHERE steuerart='AfA Küche' AND status='aktiv' "
                     "ORDER BY id LIMIT 1").fetchone()
    if k is None:
        k = core.zahlung_anlegen(conn, {"verwendung": "Küche", "betrag_cent": 900000, "richtung": "Ausgabe",
                                        "kategorie": "Küche", "steuerart": "AfA Küche", "bezahlt": "nein",
                                        "datum_rechnung": "2026-01-05"})
        kid = k["id"]
    else:
        kid = k["id"]
    if conn.execute("SELECT bezahlt FROM zahlung WHERE id=?", (kid,)).fetchone()[0] != "ja":
        core.zahlung_aendern(conn, kid, {"bezahlt": "ja", "datum_zahlung": "2027-01-15"}, "Küchenrate bezahlt")
    return kid


def test_afa_golden_tabelle(conn):
    _goldendb(conn)
    assert afa.basis(conn) == {"gebaeude_cent": 50316949, "kueche_cent": 900000}
    r = {x["jahr"]: x for x in afa.jahresreihe(conn)}
    assert 2026 not in r                                           # vor Startjahr keine AfA
    assert r[2027]["afa_wohnung_cent"] == 2515847                 # 25.158,47 €
    assert r[2028]["afa_wohnung_cent"] == 2390055                 # 23.900,55 €
    assert r[2029]["afa_wohnung_cent"] == 2270552                 # 22.705,52 €
    assert r[2027]["afa_kueche_cent"] == 90000                    # 900,00 € (12/120 Monate)
    d = stammdaten.objekt_detail(conn, 1)["steuer"]
    assert d["afa_wechsel_jahr"] == 2041 and d["empfohlenes_wechsel_jahr"] is None   # gesetzt → kein Vorschlag mehr
    # Wechseljahr 2041: Restwert ÷ 19 Restjahre = 12.914,90 €
    stammdaten.objekt_aendern(conn, 1, {"afa_wechsel_jahr": 2041}, wer="t")
    r = {x["jahr"]: x for x in afa.jahresreihe(conn)}
    assert r[2041]["afa_wohnung_cent"] == 1291490
    assert "19 Restjahre" in r[2041]["hinweis"]


def test_afa_linear_golden_und_summe(conn):
    _goldendb(conn)
    stammdaten.objekt_aendern(conn, 1, {"afa_methode": "linear", "afa_wechsel_jahr": ""}, wer="t")   # linear: Wechseljahr leeren
    reihe = afa.jahresreihe(conn)
    assert reihe[0]["jahr"] == 2027 and reihe[0]["afa_wohnung_cent"] == 1509508    # 15.095,08 €
    assert reihe[-1]["restwert_cent"] == 0                    # bis zur vollen Absetzung
    assert sum(x["afa_wohnung_cent"] for x in reihe) == 50316949        # ± 0 Cent
    assert sum(x["afa_kueche_cent"] for x in reihe) == 900000


def test_afa_degressiv_mit_wechsel_summe_gleich_basis(conn):
    _goldendb(conn)
    stammdaten.objekt_aendern(conn, 1, {"afa_wechsel_jahr": 2041}, wer="t")
    reihe = afa.jahresreihe(conn)
    assert sum(x["afa_wohnung_cent"] for x in reihe) == 50316949
    assert reihe[-1]["restwert_cent"] == 0


def test_afa_startmonat_maerz_zehn_zwoelftel(conn):
    stammdaten.objekt_anlegen(conn, {"bezeichnung": "X", "afa_beginn": "2027-03", "afa_methode": "degressiv",
                                     "afa_wechsel_jahr": 2041})
    core.zahlung_anlegen(conn, {"verwendung": "Basis", "betrag_cent": 1200000, "richtung": "Ausgabe",
                                "kategorie": "Kaufpreis", "steuerart": "AfA Wohnung", "bezahlt": "nein",
                                "datum_rechnung": "2026-01-05"})
    reihe = afa.jahresreihe(conn)
    assert reihe[0]["jahr"] == 2027 and reihe[0]["afa_wohnung_cent"] == 50000       # 1.200.000 × 5 % × 10/12


def test_afa_kueche_startmonat_april_jahreszuordnung(conn):
    """Küche ab April: 2027 neun Monate, 2028 zwölf. Jahre laufen ab Startmonat
    (Luna-Befund 0.12.0: `vergangen // 12` zählte nach dem Startstück wieder das Startjahr)."""
    stammdaten.objekt_anlegen(conn, {"bezeichnung": "K", "bodenwert_cent": 0,
                                     "afa_beginn": "2027-01", "afa_methode": "linear"})
    k = core.zahlung_anlegen(conn, {"verwendung": "Küche", "betrag_cent": 900000, "richtung": "Ausgabe",
                                    "kategorie": "Küche", "steuerart": "AfA Küche", "bezahlt": "nein",
                                    "datum_rechnung": "2026-01-05"})
    core.zahlung_aendern(conn, k["id"], {"bezahlt": "ja", "datum_zahlung": "2027-04-15"}, "Küchenrate bezahlt")
    r = {x["jahr"]: x["afa_kueche_cent"] for x in afa.jahresreihe(conn)}
    assert r[2027] == 67500       # 900,00 € × 9/12
    assert r[2028] == 90000       # volles Jahr
    assert max(r) == 2037 and r[2037] == 22500     # Rest 3 Monate
    assert sum(r.values()) == 900000


def test_afa_nachtraegliche_ak_prospektiv(conn):
    _goldendb(conn)
    core.zahlung_anlegen(conn, {"verwendung": "Schlussrechnung", "betrag_cent": 1000000, "richtung": "Ausgabe",
                                "kategorie": "Kaufpreis", "steuerart": "AfA Wohnung", "bezahlt": "nein",
                                "datum_rechnung": "2029-06-01"})
    r = {x["jahr"]: x for x in afa.jahresreihe(conn)}
    assert r[2027]["afa_wohnung_cent"] == 2515847              # frühere Jahre unverändert
    assert r[2028]["afa_wohnung_cent"] == 2390055
    assert r[2029]["afa_wohnung_cent"] == 2270552 + 50000      # Restwert + 10.000 €, wieder 5 %
    assert "AfA-Basis +10.000,00 €" in r[2029]["hinweis"] and "2029" in r[2029]["hinweis"]


def test_afa_ohne_methode_leer(conn):
    stammdaten.objekt_anlegen(conn, {"bezeichnung": "Ohne"})
    assert afa.jahresreihe(conn) == []
    assert afa.jahreswerte_fuer(conn, 2027) == {"afa_wohnung_cent": 0, "afa_kueche_cent": 0, "afa_gesamt_cent": 0}
    assert stammdaten.objekt_detail(conn, 1)["steuer"] is None


def test_bodenwert_groesser_basis_fehler(conn):
    stammdaten.objekt_anlegen(conn, {"bezeichnung": "Klein", "bodenwert_cent": 1000000,
                                     "afa_beginn": "2027-01", "afa_methode": "degressiv", "afa_wechsel_jahr": 2041})
    core.zahlung_anlegen(conn, {"verwendung": "Basis", "betrag_cent": 500000, "richtung": "Ausgabe",
                                "kategorie": "Kaufpreis", "steuerart": "AfA Wohnung", "bezahlt": "nein",
                                "datum_rechnung": "2026-01-05"})
    with pytest.raises(Fehler, match="Bodenwert"):
        afa.basis(conn)


# ---------------------------------------------------------------- S2/S7: Jahreswerte
def test_jahreswerte_2026_golden(conn, fixture_xlsx):
    from app import importer
    importer.excel_importieren(conn, fixture_xlsx)
    _goldendb(conn, basis=False)                     # AfA-Buchungen kommen aus dem Fixture
    w = auswertung.jahreswerte(conn, 2026)
    # 0.13.0: einnahmen_cent = steuerrelevante Einnahmen (Restauszahlung/Darlehensrückfluss: nein)
    assert w["einnahmen_cent"] == 0 and w["einnahmen_je_kategorie"] == []
    assert w["einnahmen_alle_cent"] == 533400        # alle Einnahmen (Restauszahlung Commerzbank)
    assert (w["afa_wohnung_cent"], w["afa_kueche_cent"], w["afa_gesamt_cent"]) == (0, 0, 0)
    assert "einkuenfte_cent" not in w                 # 0.13.0: Einkünfte entfallen
    # Golden bleibt: bezahlt/AfA kumuliert/Finanzierung/Sofort/2025; Ausgaben = alle richtung='Ausgabe'
    assert (w["bezahlt_cent"], w["afa_wohnung_kumuliert_cent"], w["finanzierung_cent"], w["sofort_cent"]) \
        == (26637902, 43406380, 661715, 41187)
    assert w["gesamt_cent"] == 35119502               # 354.861,02 + 5.334,00 − 9.000,00 (Küche aus _goldendb)
    assert auswertung.jahreswerte(conn, 2025)["bezahlt_cent"] == 17658848


def test_jahreswerte_einnahmen_2027(conn):
    _goldendb(conn)
    core.zahlung_anlegen(conn, {"verwendung": "Miete", "betrag_cent": 150000, "richtung": "Einnahme",
                                "kategorie": "Miete", "datum_zahlung": "2027-03-01", "bezahlt": "ja",
                                "mietverhaeltnis_id": None})
    w = auswertung.jahreswerte(conn, 2027)
    assert w["einnahmen_cent"] == 150000
    assert w["einnahmen_je_kategorie"] == [{"kategorie": "Miete", "anzahl_zeilen": 1, "betrag_cent": 150000}]
    assert w["einnahmen_alle_cent"] == 150000


def test_einnahmen_steuerrelevanz_haengt_an_kategorie(conn):
    """0.13.0: einnahmen_cent zählt nur steuerrelevante Kategorien (Flag an der Werteliste)."""
    _goldendb(conn)
    core.zahlung_anlegen(conn, {"verwendung": "Miete", "betrag_cent": 150000, "richtung": "Einnahme",
                                "kategorie": "Miete", "datum_zahlung": "2026-12-28", "bezahlt": "ja",
                                "faellig": "2027-01-03"})
    conn.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,kategorie_id,steuerart,bezahlt,"
                 "datum_zahlung,steuerjahr,steuerjahr_herkunft) "
                 "SELECT 2027,'Darlehensrückfluss',-533400,'Einnahme',id,'keine','ja','2027-06-01',2027,'auto' "
                 "FROM werteliste WHERE liste='zahlung_kategorie' AND schluessel='darlehensrueckfluss'")
    w = auswertung.jahreswerte(conn, 2027)
    assert w["einnahmen_cent"] == 150000          # 10-Tage: Miete zählt 2027; Rückfluss ist nicht steuerrelevant
    assert w["einnahmen_alle_cent"] == 150000 + 533400
    assert auswertung.jahreswerte(conn, 2026)["einnahmen_cent"] == 0
    assert all(e["kategorie"] != "Darlehensrückfluss" for e in w["einnahmen_je_kategorie"])
    # Flag umstellen (Admin/MCP) sortiert die Einnahme neu ein
    from app import wertelisten
    rid = conn.execute("SELECT id FROM werteliste WHERE liste='zahlung_kategorie' AND schluessel='darlehensrueckfluss'").fetchone()["id"]
    wertelisten.umbenennen(conn, rid, "Darlehensrückfluss", None, 1, wer="t")
    assert auswertung.jahreswerte(conn, 2027)["einnahmen_cent"] == 150000 + 533400


def test_anzeige_gruppe_steuer_und_weg_labels():
    gruppen = dict(auswertung.ANZEIGE_GRUPPEN)
    assert gruppen["Steuer"] == ("einnahmen", "finanzierung", "sofort", "afa_wohnung", "afa_kueche")
    assert gruppen["Im Jahr"][:5] == ("gesamt", "hausgeld", "bezahlt", "offen", "einnahmen_alle")   # 0.14.2: ohne_status entfällt
    assert gruppen["WEG-Topf"] == ("weg_topf_zufluss_jahr", "weg_topf_minderung_jahr", "vorschuss_weg", "weg_topf")
    assert auswertung.ANZEIGE_LABELS["einnahmen"] == "Einnahmen (steuerrelevant)"
    assert auswertung.ANZEIGE_LABELS["afa_wohnung"] == "AfA Gebäude"


# ---------------------------------------------------------------- S3: Rücklage-Verbrauch
def _ruecklage_vorbeiten(conn):
    """100 € Zuführung (Split aus Hausgeld) im Jahr 2026."""
    return core.zahlung_anlegen(conn, {"verwendung": "Rücklage", "betrag_cent": -10000, "richtung": "Ausgabe",
                                       "kategorie": "Erhaltungsrücklage", "steuerart": "Sofort",
                                       "bezahlt": "ja", "datum_zahlung": "2026-06-30"})


def test_verbrauch_erzwingt_sofort_bezahlt_ja(conn):
    _ruecklage_vorbeiten(conn)
    z = core.zahlung_anlegen(conn, {"verwendung": "WEG verbraucht", "betrag_cent": 4000, "richtung": "Ausgabe",
                                    "kategorie": "Erhaltungsrücklage verbraucht", "steuerart": "Sofort",
                                    "datum_rechnung": "2026-09-01"})
    assert (z["bezahlt"], z["steuerjahr"], z["datum_zahlung"]) == ("ja", None, None)   # 0.14.2: beglichen statt n/a
    assert z["jahr"] == 2026                              # folgt datum_rechnung
    with pytest.raises(Fehler):
        core.zahlung_anlegen(conn, {"verwendung": "x", "betrag_cent": 4000, "richtung": "Ausgabe",
                                    "kategorie": "Erhaltungsrücklage verbraucht", "steuerart": "Sofort",
                                    "datum_zahlung": "2026-09-01", "bezahlt": "ja"})
    with pytest.raises(Fehler):
        core.zahlung_anlegen(conn, {"verwendung": "x", "betrag_cent": 4000, "richtung": "Ausgabe",
                                    "kategorie": "Erhaltungsrücklage verbraucht", "steuerart": "keine"})


def test_verbrauch_zaehlt_beglichen_und_in_sofort(conn):
    _ruecklage_vorbeiten(conn)
    w0 = auswertung.jahreswerte(conn, 2026)
    assert w0["weg_topf_cent"] == 10000 and w0["sofort_cent"] == -10000   # Zuführung ist negativ (Alt-Split)
    core.zahlung_anlegen(conn, {"verwendung": "WEG verbraucht", "betrag_cent": 4000, "richtung": "Ausgabe",
                                "kategorie": "Erhaltungsrücklage verbraucht", "steuerart": "Sofort",
                                "datum_rechnung": "2026-09-01"})
    w = auswertung.jahreswerte(conn, 2026)
    assert w["weg_topf_cent"] == 10000                             # ohne Häkchen kein Extra-Mechanismus (Sören 25.12., Frage 8b)
    assert w["sofort_cent"] == -6000                        # Verbrauch ist beglichen und zählt in sofort_cent (Werbungskosten)
    assert w["bezahlt_cent"] == -6000 and w["offen_cent"] == 0   # 0.14.2: Verbrauch zählt als Beglichen
    assert w["gesamt_cent"] == w["bezahlt_cent"] + w["offen_cent"]    # gesamt = Beglichen + Unbezahlt
    assert "ohne_status_cent" not in w


def test_verbrauch_weg_topf_erlaubt_storno_stellt_wieder_her(conn):
    _ruecklage_vorbeiten(conn)
    z = core.zahlung_anlegen(conn, {"verwendung": "WEG verbraucht", "betrag_cent": 4000, "richtung": "Ausgabe",
                                    "kategorie": "Erhaltungsrücklage verbraucht", "steuerart": "Sofort",
                                    "datum_rechnung": "2026-09-01", "weg_topf": True})
    assert z["weg_topf"] == 1
    assert auswertung.jahreswerte(conn, 2026)["weg_topf_cent"] == 6000   # mindert über das Häkchen
    core.storno(conn, z["id"], "WEG-Mitteilung korrigiert")
    assert auswertung.jahreswerte(conn, 2026)["weg_topf_cent"] == 10000


def test_verbrauch_aendern_erzwingt_endzustand(conn):
    _ruecklage_vorbeiten(conn)
    z = ausgabe(conn, kategorie="Sonstiges", bezahlt="ja", datum_zahlung="2026-05-05")
    z2 = core.zahlung_aendern(conn, z["id"], {"kategorie": "Erhaltungsrücklage verbraucht", "datum_zahlung": None}, "Kategorie korrekt")
    assert (z2["steuerart"], z2["bezahlt"], z2["steuerjahr"], z2["datum_zahlung"]) == ("Sofort", "ja", None, None)
    with pytest.raises(Fehler, match="bezahlt bleibt ja"):
        core.zahlung_aendern(conn, z["id"], {"bezahlt": "nein"}, "t")
    with pytest.raises(Fehler, match="kein Zahlungsdatum"):
        core.zahlung_aendern(conn, z["id"], {"bezahlt": "ja", "datum_zahlung": "2026-05-05"}, "t")
    # Wechsel weg davon verlangt gültige Werte (bezahlt ja braucht datum_zahlung)
    with pytest.raises(Fehler):
        core.zahlung_aendern(conn, z["id"], {"kategorie": "Sonstiges", "bezahlt": "ja"}, "zurück")


# ---------------------------------------------------------------- S4a: bezahlt-Filter
def test_zinsen_tilgung_ruecklage_nur_bezahlt(conn):
    core.zahlung_anlegen(conn, {"verwendung": "Zinsen", "betrag_cent": 5000, "richtung": "Ausgabe",
                                "kategorie": "Zinsen", "steuerart": "Finanzierung", "bezahlt": "ja",
                                "datum_zahlung": "2026-06-30"})
    core.zahlung_anlegen(conn, {"verwendung": "Zinsen offen", "betrag_cent": 7000, "richtung": "Ausgabe",
                                "kategorie": "Zinsen", "steuerart": "Finanzierung", "bezahlt": "nein"})
    core.zahlung_anlegen(conn, {"verwendung": "Tilgung", "betrag_cent": 20000, "richtung": "Ausgabe",
                                "kategorie": "Tilgung", "steuerart": "Finanzierung", "bezahlt": "ja",
                                "datum_zahlung": "2026-06-30"})
    core.zahlung_anlegen(conn, {"verwendung": "Rücklage", "betrag_cent": -3000, "richtung": "Ausgabe",
                                "kategorie": "Erhaltungsrücklage", "steuerart": "Sofort", "bezahlt": "ja",
                                "datum_zahlung": "2026-06-30"})
    core.zahlung_anlegen(conn, {"verwendung": "Rücklage offen", "betrag_cent": -4000, "richtung": "Ausgabe",
                                "kategorie": "Erhaltungsrücklage", "steuerart": "Sofort", "bezahlt": "nein"})
    w = auswertung.jahreswerte(conn, 2026)
    assert w["zinsen_cent"] == 5000 and w["tilgung_cent"] == 20000 and w["ruecklage_cent"] == 3000


# ---------------------------------------------------------------- S4b: 10-Tage-Vorschlag
def test_vorschlag_beide_richtungen(conn):
    z = ausgabe(conn, kategorie="Hausgeld", faellig="2027-01-03", datum_zahlung="2026-12-28", bezahlt="ja")
    assert (z["steuerjahr"], z["steuerjahr_herkunft"], z["jahr"]) == (2027, "regel", 2027)
    assert z["steuerjahr_hinweis"]["alternative"] == 2027 and "§ 11 Abs. 1 Satz 2" in z["steuerjahr_hinweis"]["hinweis"]
    z2 = ausgabe(conn, kategorie="Versicherung", faellig="2026-12-28", datum_zahlung="2027-01-05", bezahlt="ja")
    assert (z2["steuerjahr"], z2["steuerjahr_herkunft"], z2["jahr"]) == (2026, "regel", 2026)
    a = conn.execute("SELECT grund FROM aenderung WHERE tabelle='zahlung' AND datensatz_id=? ORDER BY id DESC LIMIT 1",
                     (z["id"],)).fetchone()
    assert a["grund"] == "10-Tage-Regel (§ 11 Abs. 1 Satz 2)"


def test_vorschlag_ohne_faellig_nur_hinweis_einmalzahlung_kein_vorschlag(conn):
    z = ausgabe(conn, kategorie="Hausgeld", datum_zahlung="2026-12-28")
    assert z["steuerjahr"] == 2026 and z["steuerjahr_herkunft"] == "auto"      # Standard Zahlungsjahr
    assert z["steuerjahr_hinweis"] and "§ 11 Abs. 1 Satz 2" in z["steuerjahr_hinweis"]["hinweis"]
    # Einmalzahlung (Schlüssel nicht regelmäßig): auch mit faellig kein Vorschlag
    z2 = ausgabe(conn, kategorie="Reparatur", faellig="2027-01-03", datum_zahlung="2026-12-28", bezahlt="ja")
    assert z2["steuerjahr"] == 2026 and z2["steuerjahr_herkunft"] == "auto"
    # fällig im selben Jahr: kein Vorschlag
    z3 = ausgabe(conn, kategorie="Hausgeld", faellig="2026-12-20", datum_zahlung="2026-12-28", bezahlt="ja")
    assert z3["steuerjahr"] == 2026 and z3["steuerjahr_herkunft"] == "auto"


def test_handentscheidung_ueberschreibt_vorschlag(conn):
    z = ausgabe(conn, kategorie="Hausgeld", faellig="2027-01-03", datum_zahlung="2026-12-28", bezahlt="ja")
    assert z["steuerjahr_herkunft"] == "regel"
    z2 = core.zahlung_aendern(conn, z["id"], {"steuerjahr": 2026}, "doch Zahlungsjahr")
    assert (z2["steuerjahr"], z2["steuerjahr_herkunft"]) == (2026, "manuell")


def test_vorschlag_wird_bei_datumsaenderung_neu_gerechnet(conn):
    z = ausgabe(conn, kategorie="Hausgeld", faellig="2027-01-03", datum_zahlung="2026-12-28", bezahlt="ja")
    assert (z["steuerjahr"], z["steuerjahr_herkunft"]) == (2027, "regel")
    # Zahlungsdatum weg aus dem Fenster → Vorschlag ungültig → Zahlungsjahr, auto
    z2 = core.zahlung_aendern(conn, z["id"], {"datum_zahlung": "2026-12-15"}, "Datum korrigiert")
    assert (z2["steuerjahr"], z2["steuerjahr_herkunft"]) == (2026, "auto")
    # und wieder hinein → Vorschlag greift erneut
    z3 = core.zahlung_aendern(conn, z["id"], {"datum_zahlung": "2026-12-29"}, "Datum korrigiert")
    assert (z3["steuerjahr"], z3["steuerjahr_herkunft"]) == (2027, "regel")


# ---------------------------------------------------------------- S7/8: MCP-/API-Roundtrip, Export
def test_api_objekt_steuerfelder_null_und_leer(data_dir):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        client.post("/api/login", json={"passwort": "test-passwort-123"})
        o = client.post("/api/objekte", json={"bezeichnung": "T", "bodenwert": None, "afa_beginn": "",
                                              "afa_methode": None, "afa_wechsel_jahr": None}).json()
        assert o["bodenwert_cent"] is None and o["afa_methode"] is None
        d = client.get(f"/api/objekte/{o['id']}").json()
        assert d["steuer"] is None
        client.put(f"/api/objekte/{o['id']}", json={"bodenwert": "1.000,00", "grund": "Test"}).raise_for_status()
        d = client.get(f"/api/objekte/{o['id']}").json()
        assert d["bodenwert_cent"] == 100000 and d["steuer"]["bodenwert_cent"] == 100000
        assert d["steuer"]["gebaeude_basis_cent"] == 0            # keine AfA-Buchungen: Basis 0


def test_mcp_objekt_steuerfelder(conn):
    from app import mcp
    r = mcp._dispatch("objekt_neu", {"bezeichnung": "M", "bodenwert": "2.500,00"}, conn)
    d = mcp._dispatch("objekt_detail", {"id": r["id"]}, conn)
    assert d["steuer"]["bodenwert_cent"] == 250000
    assert d["steuer"]["reihe"] == []                                # reine Angabe, keine AfA-Methode
    r2 = mcp._dispatch("objekt_neu", {"bezeichnung": "M2", "afa_beginn": "2027-01", "afa_methode": "linear"}, conn)
    d2 = mcp._dispatch("objekt_detail", {"id": r2["id"]}, conn)
    assert d2["steuer"]["reihe"] == [{"jahr": 2027, "afa_wohnung_cent": 0, "afa_kueche_cent": 0,
                                      "restwert_cent": 0, "hinweis": None}]      # Basis 0: eine Nullzeile
    assert d2["steuer"]["empfohlenes_wechsel_jahr"] is None


def test_export_blatt_einnahmen_und_steuerblock(conn, tmp_path, fixture_xlsx):
    from app import exporter, importer
    importer.excel_importieren(conn, fixture_xlsx)
    _goldendb(conn, basis=False)
    # 10-Tage-Fall: Miete fällig 03.01.2027, gezahlt 28.12.2026 → Blattfilter 2027, nicht 2026
    core.zahlung_anlegen(conn, {"verwendung": "Miete", "betrag_cent": 150000, "richtung": "Einnahme",
                                "kategorie": "Miete", "datum_zahlung": "2026-12-28", "bezahlt": "ja",
                                "faellig": "2027-01-03"})
    # Blatt-Filter 2027: die 10-Tage-Miete (steuerjahr 2027) steht drin, trotz datum_zahlung 2026
    p = exporter.excel_exportieren(conn, ziel_dir=tmp_path, von="2027-01-01", bis="2027-12-31")
    from openpyxl import load_workbook
    wb = load_workbook(p)
    ws = wb["Einnahmen"]
    zeilen = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[2] == "Miete"]
    assert len(zeilen) == 1 and zeilen[0][0].year == 2026           # Spalte Datum Zahlung bleibt datum_zahlung
    p26 = exporter.excel_exportieren(conn, ziel_dir=tmp_path, von="2026-01-01", bis="2026-12-31")
    wb26 = load_workbook(p26)
    ws26e = wb26["Einnahmen"]
    assert not [r for r in ws26e.iter_rows(min_row=2, values_only=True) if r[2] == "Miete"]
    # Steuerblock im Jahresblatt (AfA 2027 ≠ 0, 2026: Finanzierung/Sofort ≠ 0)
    for jahr in (2026, 2027):
        w = auswertung.jahreswerte(conn, jahr)
        assert (w["einnahmen_cent"] or w["afa_gesamt_cent"] or w["finanzierung_cent"] or w["sofort_cent"]) != 0
    ws27 = wb["2027"]
    texte = [c.value for row in ws27.iter_rows(values_only=False) for c in row if c.value]
    assert any("Steuer 2027:" == t for t in texte)
    assert "Einnahmen (steuerrelevant)" in texte and "AfA Gebäude" in texte and "Einkünfte" not in texte
    ws26 = wb26["2026"]
    # 2026 hat Finanzierung/Sofort ≠ 0 → Block erscheint; Sofort-Zelle centgenau
    assert any("Steuer 2026:" == c.value for row in ws26.iter_rows(values_only=False) for c in row)
    w26 = auswertung.jahreswerte(conn, 2026)
    zelle = {c.coordinate: c.value for row in ws26.iter_rows(values_only=False) for c in row if c.column == 3}
    sof_row = [int(coord[1:]) for coord, v in zelle.items() if v == "Sofort"][0]
    assert ws26.cell(sof_row, 4).value == 41187 / 100                   # 411,87 €
    # Excel-Spiegel unverändert: Import-Stoppzeile
    assert any(c.value == "Gesamt bezahlt:" for row in ws26.iter_rows(values_only=False) for c in row)
