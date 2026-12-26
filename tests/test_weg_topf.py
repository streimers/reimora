"""0.9.0/0.13.0: WEG-Topf (ein Topf), Vorschuss WEG, Erhaltungsrücklage — 0.13.0:
Kosten = richtung='Ausgabe' (kostenwirksam entfällt), Häkchen „mindert WEG-Topf“ gilt für
Ausgaben und Einnahmen, Rücklage zählt betragsrichtig positiv."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import auswertung, core, db, importer
from app.core import Fehler

PW = "test-passwort-123"
TOKEN = "mcp-test-token"


def buche(conn, verwendung, betrag, kategorie, richtung="Ausgabe", datum="2026-12-01", steuerart="Sofort", **extra):
    d = {"verwendung": verwendung, "betrag": betrag, "richtung": richtung, "kategorie": kategorie,
         "datum_zahlung": datum, "bezahlt": "ja", "steuerart": "keine" if richtung == "Einnahme" else steuerart, **extra}
    return core.zahlung_anlegen(conn, d)


def topf_2026(conn):
    return auswertung.jahreswerte(conn, 2026)


def fuelle(conn):
    """Hausgeld 299 + 22, Vorschuss 840 (normale Ausgabe, 'keine'), markierte Ausgabe 100 → Topf 740,00 €."""
    buche(conn, "Hausgeld Wohnung Nr.20", "299", "Hausgeld")
    buche(conn, "Hausgeld Wohnung Nr.44 (TG)", "22", "Hausgeld")
    v = buche(conn, "Vorschuss WEG", "840", "Vorschuss WEG", steuerart="keine", datum="2026-03-01")
    m = buche(conn, "WEG-Anteil Dachreparatur", "100", "Reparatur", weg_topf=True)
    return v, m


# --------------------------------------------------------------------------- Migration
def test_migration_009_014_spalten_und_version(conn):
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(zahlung)")}
    assert "weg_topf" in cols and "kostenwirksam" not in cols
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 18
    # 0.13.0: Tabelle und Werteliste ruecklage_art sind weg
    assert conn.execute("SELECT name FROM sqlite_master WHERE name='ruecklage_bewegung'").fetchone() is None
    assert conn.execute("SELECT COUNT(*) FROM werteliste WHERE liste='ruecklage_art'").fetchone()[0] == 0
    # Flag steuerrelevant an der Buchungskategorie (Seed: Miete ja, Darlehensrückfluss/Vorschuss/Sonstiges nein)
    st = dict(conn.execute("SELECT schluessel, steuerrelevant FROM werteliste "
                           "WHERE liste='zahlung_kategorie' AND schluessel IN "
                           "('miete','darlehensrueckfluss','vorschuss_weg','sonstiges')").fetchall())
    assert st == {"miete": 1, "darlehensrueckfluss": 0, "vorschuss_weg": 0, "sonstiges": 0}
    # gilt_fuer-Umbauten: Erhaltungsrücklage → ausgabe, Vorschuss WEG → beide
    gilt = dict(conn.execute("SELECT schluessel, gilt_fuer FROM werteliste "
                             "WHERE liste='zahlung_kategorie' AND schluessel IN "
                             "('erhaltungsruecklage','vorschuss_weg')").fetchall())
    assert gilt == {"erhaltungsruecklage": "ausgabe", "vorschuss_weg": "beide"}


def test_migration_von_008_behaelt_zahlungen(data_dir):
    from conftest import baue_db
    pfad = data_dir / "alt.db"
    baue_db(pfad, 8)
    c = sqlite3.connect(pfad, isolation_level=None)
    c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung) VALUES (2026,'Alt',500,'Ausgabe')")
    c.close()
    c = db.connect(pfad)
    assert db.migrate(c) == 18
    z = c.execute("SELECT betrag_cent, weg_topf FROM zahlung").fetchone()
    assert (z["betrag_cent"], z["weg_topf"]) == (500, 0)


# --------------------------------------------------------------------------- Rechnung
def test_weg_topf_beispiel_740(conn):
    fuelle(conn)
    w = topf_2026(conn)
    assert w["weg_topf_zufluss_jahr_cent"] == 84000            # nur Vorschuss; Hausgeld zählt nicht
    assert w["weg_topf_minderung_jahr_cent"] == 10000
    assert w["weg_topf_cent"] == 84000 - 10000
    assert w["anzeige"]["weg_topf"] == "740,00"
    assert w["vorschuss_weg_cent"] == 84000 and w["vorschuss_weg_jahr_cent"] == 84000


def test_vorschuss_ist_normale_ausgabe(conn):
    """0.13.0: Vorschuss WEG ist eine normale Ausgabe (steuerart 'keine') und zählt in Ausgaben/Eigenkapital."""
    vorher = topf_2026(conn)
    v, _ = fuelle(conn)
    assert v["steuerart"] == "keine"
    w = topf_2026(conn)
    assert w["gesamt_cent"] == 29900 + 2200 + 10000 + 84000     # alle Ausgaben, auch Vorschuss
    assert w["sofort_cent"] == 29900 + 2200 + 10000              # Vorschuss trägt keine Steuerart
    assert w["bezahlt_cent"] == w["gesamt_cent"]
    assert w["afa_wohnung_kumuliert_cent"] == vorher["afa_wohnung_kumuliert_cent"]
    assert w["anzahl_zeilen"] == 4
    assert w["eigenkapital_cent"] == 29900 + 2200 + 10000 + 84000   # Ausgaben erhöhen, Kredite sind 0


def test_vorschuss_rueckzahlung_ist_einnahme_mit_haken(conn):
    """0.13.0 (NOTES-0.13.0): Einnahme mit Kategorie vorschuss_weg und Häkchen hebt sich auf."""
    fuelle(conn)
    r = buche(conn, "Vorschuss zurück", "840", "Vorschuss WEG", richtung="Einnahme", datum="2026-11-01", weg_topf=True)
    assert r["betrag_cent"] == -84000 and r["richtung"] == "Einnahme" and r["weg_topf"] == 1
    w = topf_2026(conn)
    assert w["weg_topf_cent"] == 84000 - 10000 - 84000           # Zufluss − Minderung − Rückzahlung
    assert w["vorschuss_weg_cent"] == 84000                       # Rückzahlung ist Einnahme, keine Ausgabe
    # ohne Häkchen würde die Rückzahlung den Topf nicht mindern
    r2 = buche(conn, "Vorschuss zurück 2", "100", "Vorschuss WEG", richtung="Einnahme", datum="2026-11-02")
    assert r2["weg_topf"] == 0
    assert topf_2026(conn)["weg_topf_cent"] == 84000 - 10000 - 84000


def test_weg_topf_fuer_ausgaben_und_einnahmen(conn):
    """0.13.0: Häkchen gilt für Ausgaben und Einnahmen gleich (keine 'nur bei Ausgaben'-Sperre mehr)."""
    buche(conn, "Hausgeld", "100", "Hausgeld")
    buche(conn, "WEG-Anteil Dach", "30", "Reparatur", weg_topf=True)
    e = buche(conn, "Erstattung", "50", "Hausgeld", richtung="Einnahme", weg_topf=True)
    assert e["weg_topf"] == 1
    w = topf_2026(conn)
    assert w["weg_topf_minderung_jahr_cent"] == 3000 + 5000      # Ausgabe 30 + Einnahme 50, beide mindern
    assert w["weg_topf_cent"] == -8000
    with pytest.raises(Fehler, match="0/1"):
        buche(conn, "A", "50", "Reparatur", weg_topf="vielleicht")


def test_vorschuss_steuerart_und_haken_werden_abgelehnt(conn):
    with pytest.raises(Fehler, match="steuerart"):
        buche(conn, "V", "840", "Vorschuss WEG", steuerart="Sofort")
    with pytest.raises(Fehler, match="doppelt zählen"):
        buche(conn, "V", "840", "Vorschuss WEG", steuerart="keine", weg_topf=True)   # Ausgabe: Häkchen doppelt
    assert conn.execute("SELECT COUNT(*) FROM zahlung").fetchone()[0] == 0


def test_aendern_weg_topf_und_kategorie_vorschuss(conn):
    z = buche(conn, "Dach", "100", "Reparatur")
    assert topf_2026(conn)["weg_topf_cent"] == 0
    core.zahlung_aendern(conn, z["id"], {"weg_topf": True}, "WEG teilt Anteil mit")
    assert topf_2026(conn)["weg_topf_cent"] == -10000
    core.zahlung_aendern(conn, z["id"], {"weg_topf": 0}, "Irrtum")
    assert topf_2026(conn)["weg_topf_cent"] == 0
    assert [v["aktion"] for v in core.verlauf(conn, "zahlung", z["id"])].count("geändert") == 2
    # 0.13.0: Kategorie-Wechsel zu/von Vorschuss WEG ist erlaubt (kein kostenwirksam-Kippen mehr),
    # aber steuerart 'keine' bleibt zwingend und das Häkchen bleibt verboten
    v = core.zahlung_aendern(conn, z["id"], {"kategorie": "Vorschuss WEG", "steuerart": "keine"}, "Kategorie korrekt")
    assert v["kategorie"] == "Vorschuss WEG"
    with pytest.raises(Fehler, match="steuerart"):
        core.zahlung_aendern(conn, z["id"], {"steuerart": "Sofort"}, "x")
    with pytest.raises(Fehler, match="doppelt zählen"):
        core.zahlung_aendern(conn, z["id"], {"weg_topf": 1}, "x")
    e = buche(conn, "Erstattung", "50", "Hausgeld", richtung="Einnahme")
    assert core.zahlung_aendern(conn, e["id"], {"weg_topf": 1}, "Erstattung mindert Topf")["weg_topf"] == 1


def test_ausblenden_und_storno_einer_markierten_ausgabe(conn):
    _, m = fuelle(conn)
    assert topf_2026(conn)["weg_topf_cent"] == 74000
    core.ausblenden(conn, m["id"], "doppelt erfasst")
    assert topf_2026(conn)["weg_topf_cent"] == 84000                     # Minderung weg
    core.wiederherstellen(conn, m["id"], "doch korrekt")
    assert topf_2026(conn)["weg_topf_cent"] == 74000
    s = core.storno(conn, m["id"], "WEG hat Anteil korrigiert")
    assert s["storno"]["weg_topf"] == 1                                  # Gegenbuchung führt die Markierung mit
    w = topf_2026(conn)
    assert w["weg_topf_minderung_jahr_cent"] == 0 and w["weg_topf_cent"] == 84000   # Storno-Paar hebt sich auf


def test_storno_vorschuss_hebt_zufluss_auf(conn):
    v, _ = fuelle(conn)
    core.storno(conn, v["id"], "falsch gebucht")
    w = topf_2026(conn)
    assert w["vorschuss_weg_cent"] == 0 and w["weg_topf_cent"] == -10000


def test_topf_kumuliert_ueber_jahre_und_jahr_je_jahr(conn):
    buche(conn, "Erhaltungsrücklage 2026", "100", "Erhaltungsrücklage", steuerart="keine", datum="2026-12-01")
    buche(conn, "Vorschuss 2027", "50", "Vorschuss WEG", steuerart="keine", datum="2027-02-01")
    buche(conn, "Anteil 2027", "100", "Reparatur", datum="2027-03-01", weg_topf=1)
    w26, w27 = auswertung.jahreswerte(conn, 2026), auswertung.jahreswerte(conn, 2027)
    assert w26["weg_topf_cent"] == 10000 and w26["weg_topf_zufluss_jahr_cent"] == 10000
    assert w27["weg_topf_cent"] == 10000 + 5000 - 10000
    assert (w27["weg_topf_zufluss_jahr_cent"], w27["weg_topf_minderung_jahr_cent"]) == (5000, 10000)


def test_ruecklage_alt_negativ_zaehlt_betragsrichtig(conn):
    """Altdaten: Rücklagen-Splits sind negative Ausgaben — der Topf zählt sie positiv."""
    buche(conn, "Hausgeld Wohnung Nr.20", "299", "Hausgeld")
    buche(conn, "(davon Erhaltungsrücklage)", "-37,18", "Erhaltungsrücklage")
    w = topf_2026(conn)
    assert w["sofort_cent"] == 29900 - 3718 and w["ruecklage_cent"] == 3718    # Alt-Split trägt weiter Sofort
    assert w["ruecklage_zugefuehrt_jahr_cent"] == 3718
    assert w["weg_topf_cent"] == 3718                              # Hausgeld zählt nicht in den Topf


# --------------------------------------------------------------------------- Golden (Excel-Fixture)
GOLDEN = ("afa_wohnung_kumuliert_cent", "finanzierung_cent", "sofort_cent", "offen_cent")


def test_golden_2026_mit_weg_topf(conn, fixture_xlsx):
    importer.excel_importieren(conn, fixture_xlsx)
    w0 = auswertung.jahreswerte(conn, 2026)
    # 0.13.0: Ausgaben = alle richtung='Ausgabe' — die Restauszahlung (Einnahme) zählt nicht mehr als
    # Kostenminderung, der Vorschuss fehlt im Fixture: 354.861,02 + 5.334,00 = 360.195,02
    assert (w0["bezahlt_cent"], w0["afa_wohnung_kumuliert_cent"], w0["finanzierung_cent"], w0["sofort_cent"]) == (
        26637902, 43406380, 661715, 41187)
    assert w0["gesamt_cent"] == 36019502
    assert (w0["offen_cent"], w0["anzahl_zeilen"]) == (9381600, 34)
    # Rücklagen-Split 41,08 € (importiert, negative Ausgaben) zählt betragsrichtig in den Topf
    assert w0["weg_topf_zufluss_jahr_cent"] == 4108 and w0["weg_topf_cent"] == 4108
    assert w0["ruecklage_cent"] == 4108
    # alle Einnahmen (nur Restauszahlung, Darlehensrückfluss = nicht steuerrelevant)
    assert w0["einnahmen_alle_cent"] == 533400 and w0["einnahmen_cent"] == 0
    assert "ohne_status_cent" not in w0                        # 0.14.2: n/a entfällt — Restauszahlung ist unbezahlt
    # Vorschuss, Rückzahlung: Golden-Schlüssel bleiben gleich
    buche(conn, "Vorschuss WEG", "840", "Vorschuss WEG", steuerart="keine", datum="2026-03-01")
    buche(conn, "Vorschuss zurück", "840", "Vorschuss WEG", richtung="Einnahme", datum="2026-11-01", weg_topf=True)
    w1 = auswertung.jahreswerte(conn, 2026)
    assert all(w1[k] == w0[k] for k in GOLDEN)
    assert w1["bezahlt_cent"] == w0["bezahlt_cent"] + 84000      # 0.13.0: Vorschuss ist bezahlte Ausgabe (+840 €)
    assert w1["weg_topf_cent"] == 4108                              # 840 dazu, 840 über das Häkchen weg
    assert w1["gesamt_cent"] == w0["gesamt_cent"] + 84000           # Vorschuss ist Ausgabe
    # Markierung an einer bestehenden Ausgabe ändert keine Golden-Summe, nur den Topf
    hausgeld = conn.execute("SELECT z.id, z.betrag_cent FROM zahlung z JOIN werteliste w ON w.id=z.kategorie_id "
                            "WHERE w.text='Hausgeld' AND z.richtung='Ausgabe' ORDER BY z.id LIMIT 1").fetchone()
    core.zahlung_aendern(conn, hausgeld["id"], {"weg_topf": 1}, "Test Markierung")
    w2 = auswertung.jahreswerte(conn, 2026)
    assert all(w2[k] == w0[k] for k in GOLDEN)
    assert w2["weg_topf_cent"] == 4108 - hausgeld["betrag_cent"]


# --------------------------------------------------------------------------- API / MCP
@pytest.fixture
def client(data_dir, monkeypatch):
    monkeypatch.setenv("REIMORA_OPT_MCP_TOKEN", TOKEN)
    from app import mcp
    mcp._rate.clear()
    from app.main import app
    with TestClient(app, base_url="http://testserver") as c:
        assert c.post("/api/login", json={"passwort": PW}).status_code == 200
        yield c


def _mcp(client, name, **args):
    r = client.post("/mcp", headers={"Authorization": f"Bearer {TOKEN}"}, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    return r.json()


def aufruf(client, name, **args):
    res = _mcp(client, name, **args)
    assert "error" not in res and res["result"]["isError"] is False, res
    return json.loads(res["result"]["content"][0]["text"])


def test_ruecklage_endpunkte_weg_0130(client, conn):
    """0.13.0: /api/ruecklage ist weg; Buchungsliste kennt topf=1 und von/bis."""
    assert client.get("/api/ruecklage").status_code in (404, 405)
    z = client.post("/api/zahlungen", json={"verwendung": "Dach", "betrag": "100", "richtung": "Ausgabe",
                                            "kategorie": "Reparatur", "steuerart": "Sofort",
                                            "datum_zahlung": "2026-05-01", "weg_topf": True}).json()
    assert z["weg_topf"] == 1
    w = client.get("/api/auswertung/2026").json()
    assert w["weg_topf_cent"] == -10000
    # Topf-Menge über topf=1: Häkchen-Zeile ist dabei
    topf_liste = client.get("/api/zahlungen?jahr=2026&topf=1").json()
    assert [x["id"] for x in topf_liste] == [z["id"]]
    client.post("/api/zahlungen", json={"verwendung": "Vorschuss", "betrag": "840", "richtung": "Ausgabe",
                                        "kategorie": "Vorschuss WEG", "steuerart": "keine",
                                        "datum_zahlung": "2026-05-02"})
    assert len(client.get("/api/zahlungen?jahr=2026&topf=1").json()) == 2
    # von/bis filtert auf COALESCE(datum_zahlung, datum_rechnung, faellig)
    assert len(client.get("/api/zahlungen?von=2026-05-02").json()) == 1
    assert len(client.get("/api/zahlungen?von=2026-05-03").json()) == 0
    assert len(client.get("/api/zahlungen").json()) == 2              # ohne von/bis auch Zeilen ohne Treffer


def test_mcp_weg_topf_und_keine_ruecklage_werkzeuge(client):
    r = client.post("/mcp", headers={"Authorization": f"Bearer {TOKEN}"}, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    namen = [t["name"] for t in r.json()["result"]["tools"]]
    assert "ruecklage_bewegung_neu" not in namen and "ruecklage_bewegungen" not in namen
    a = aufruf(client, "ausgabe_neu", verwendung="Dach", betrag="100", kategorie="Reparatur", steuerart="Sofort",
               datum_zahlung="2026-05-01", bezahlt="ja", weg_topf=True)
    assert a["id"]
    assert aufruf(client, "auswertung", jahr=2026)["weg_topf_cent"] == -10000
    aufruf(client, "zahlung_aendern", id=a["id"], weg_topf=False, grund="doch nicht")
    assert aufruf(client, "auswertung", jahr=2026)["weg_topf_cent"] == 0
