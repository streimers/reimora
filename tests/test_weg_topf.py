"""0.9.0: WEG-Topf, Vorschuss WEG, Erhaltungsrücklage (KONZEPT 24.12.2026)."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import auswertung, core, db, importer, ruecklage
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
    """Hausgeld 299 + 22, Vorschuss 840 (kostenwirksam=0), markierte Ausgabe 100 → Topf 1.061,00 €."""
    buche(conn, "Hausgeld Wohnung Nr.20", "299", "Hausgeld")
    buche(conn, "Hausgeld Wohnung Nr.44 (TG)", "22", "Hausgeld")
    v = buche(conn, "Vorschuss WEG", "840", "Vorschuss WEG", steuerart="keine", datum="2026-03-01")
    m = buche(conn, "WEG-Anteil Dachreparatur", "100", "Reparatur", weg_topf=True)
    return v, m


# --------------------------------------------------------------------------- Migration
def test_migration_009_spalte_tabelle_und_autoincrement(conn):
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(zahlung)")}
    assert "weg_topf" in cols
    ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name='ruecklage_bewegung'").fetchone()[0]
    assert "AUTOINCREMENT" in ddl
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 13
    # 0.11.0: art_id statt art (CHECK entfällt, FK werteliste greift); betrag_cent <> 0 bleibt
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO ruecklage_bewegung(jahr,art_id,betrag_cent) VALUES (2026,999999,100)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO ruecklage_bewegung(jahr,art_id,betrag_cent) "
                     "SELECT 2026, id, 0 FROM werteliste WHERE liste='ruecklage_art' LIMIT 1")


def test_migration_von_008_behaelt_zahlungen(data_dir):
    from conftest import baue_db
    pfad = data_dir / "alt.db"
    baue_db(pfad, 8)
    c = sqlite3.connect(pfad, isolation_level=None)
    c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung) VALUES (2026,'Alt',500,'Ausgabe')")
    c.close()
    c = db.connect(pfad)
    assert db.migrate(c) == 13
    z = c.execute("SELECT betrag_cent, weg_topf FROM zahlung").fetchone()
    assert (z["betrag_cent"], z["weg_topf"]) == (500, 0)


# --------------------------------------------------------------------------- Rechnung
def test_weg_topf_beispiel_1061(conn):
    fuelle(conn)
    w = topf_2026(conn)
    assert w["weg_topf_zufluss_jahr_cent"] == 29900 + 2200 + 84000
    assert w["weg_topf_minderung_jahr_cent"] == 10000
    assert w["weg_topf_cent"] == 106100
    assert w["anzeige"]["weg_topf"] == "1.061,00"
    assert w["vorschuss_weg_cent"] == 84000 and w["vorschuss_weg_jahr_cent"] == 84000


def test_vorschuss_ist_nicht_kostenwirksam_und_aendert_golden_summen_nicht(conn):
    vorher = topf_2026(conn)
    v, _ = fuelle(conn)
    assert v["kostenwirksam"] == 0 and v["steuerart"] == "keine"
    w = topf_2026(conn)
    # der Vorschuss fehlt in allen Kostensummen; Hausgeld (Sofort) und die markierte Reparatur (Sofort) zählen wie sonst
    assert w["gesamt_cent"] == 29900 + 2200 + 10000
    assert w["sofort_cent"] == 29900 + 2200 + 10000
    assert w["bezahlt_cent"] == w["gesamt_cent"] and w["afa_wohnung_kumuliert_cent"] == vorher["afa_wohnung_kumuliert_cent"]
    assert w["anzahl_zeilen"] == 3                       # Vorschuss-Zeile nicht dabei


def test_vorschuss_rueckzahlung_ist_einnahme_ohne_markierung(conn):
    fuelle(conn)
    r = buche(conn, "Vorschuss zurück", "840", "Vorschuss WEG", richtung="Einnahme", datum="2026-11-01")
    assert r["betrag_cent"] == -84000 and r["richtung"] == "Einnahme" and r["weg_topf"] == 0 and r["kostenwirksam"] == 0
    w = topf_2026(conn)
    assert w["weg_topf_cent"] == 106100 - 84000
    assert w["vorschuss_weg_cent"] == 0
    with pytest.raises(Fehler, match="nur bei Ausgaben"):
        buche(conn, "x", "840", "Vorschuss WEG", richtung="Einnahme", datum="2026-11-02", weg_topf=True)


def test_vorschuss_kostenwirksam_und_steuerart_werden_abgelehnt(conn):
    with pytest.raises(Fehler, match="kostenwirksam"):
        buche(conn, "V", "840", "Vorschuss WEG", steuerart="keine", kostenwirksam=1)
    with pytest.raises(Fehler, match="steuerart"):
        buche(conn, "V", "840", "Vorschuss WEG", steuerart="Sofort")
    with pytest.raises(Fehler, match="Vorschuss WEG ist Zufluss"):
        buche(conn, "V", "840", "Vorschuss WEG", steuerart="keine", weg_topf=True)
    assert conn.execute("SELECT COUNT(*) FROM zahlung").fetchone()[0] == 0
    # kostenwirksam=0 ausdrücklich ist in Ordnung
    assert buche(conn, "V", "840", "Vorschuss WEG", steuerart="keine", kostenwirksam=0)["kostenwirksam"] == 0


def test_weg_topf_nur_bei_ausgaben(conn):
    with pytest.raises(Fehler, match="nur bei Ausgaben"):
        buche(conn, "Erstattung", "50", "Hausgeld", richtung="Einnahme", weg_topf=True)
    with pytest.raises(Fehler, match="0/1"):
        buche(conn, "A", "50", "Reparatur", weg_topf="vielleicht")


def test_aendern_weg_topf_und_kategorie_vorschuss(conn):
    z = buche(conn, "Dach", "100", "Reparatur")
    assert topf_2026(conn)["weg_topf_cent"] == 0
    core.zahlung_aendern(conn, z["id"], {"weg_topf": True}, "WEG teilt Anteil mit")
    assert topf_2026(conn)["weg_topf_cent"] == -10000
    core.zahlung_aendern(conn, z["id"], {"weg_topf": 0}, "Irrtum")
    assert topf_2026(conn)["weg_topf_cent"] == 0
    assert [v["aktion"] for v in core.verlauf(conn, "zahlung", z["id"])].count("geändert") == 2
    with pytest.raises(Fehler, match="Vorschuss WEG"):
        core.zahlung_aendern(conn, z["id"], {"kategorie": "Vorschuss WEG"}, "x")
    v = buche(conn, "V", "840", "Vorschuss WEG", steuerart="keine")
    with pytest.raises(Fehler, match="Vorschuss WEG"):
        core.zahlung_aendern(conn, v["id"], {"kategorie": "Reparatur"}, "x")
    with pytest.raises(Fehler, match="steuerart"):
        core.zahlung_aendern(conn, v["id"], {"steuerart": "Sofort"}, "x")
    with pytest.raises(Fehler, match="Vorschuss WEG ist Zufluss"):
        core.zahlung_aendern(conn, v["id"], {"weg_topf": 1}, "x")
    e = buche(conn, "Erstattung", "50", "Hausgeld", richtung="Einnahme")
    with pytest.raises(Fehler, match="nur bei Ausgaben"):
        core.zahlung_aendern(conn, e["id"], {"weg_topf": 1}, "x")


def test_ausblenden_und_storno_einer_markierten_ausgabe_nimmt_sie_aus_der_minderung(conn):
    _, m = fuelle(conn)
    assert topf_2026(conn)["weg_topf_cent"] == 106100
    core.ausblenden(conn, m["id"], "doppelt erfasst")
    assert topf_2026(conn)["weg_topf_cent"] == 116100                    # Minderung weg
    core.wiederherstellen(conn, m["id"], "doch korrekt")
    assert topf_2026(conn)["weg_topf_cent"] == 106100
    s = core.storno(conn, m["id"], "WEG hat Anteil korrigiert")
    assert s["storno"]["weg_topf"] == 1                                  # Gegenbuchung führt die Markierung mit
    w = topf_2026(conn)
    assert w["weg_topf_minderung_jahr_cent"] == 0 and w["weg_topf_cent"] == 116100


def test_storno_vorschuss_hebt_zufluss_auf(conn):
    v, _ = fuelle(conn)
    core.storno(conn, v["id"], "falsch gebucht")
    w = topf_2026(conn)
    assert w["vorschuss_weg_cent"] == 0 and w["weg_topf_cent"] == 29900 + 2200 - 10000


def test_topf_kumuliert_ueber_jahre_und_jahr_je_jahr(conn):
    buche(conn, "Hausgeld 2026", "321", "Hausgeld", datum="2026-12-01")
    buche(conn, "Hausgeld 2027", "330", "Hausgeld", datum="2027-02-01")
    buche(conn, "Anteil 2027", "100", "Reparatur", datum="2027-03-01", weg_topf=1)
    w26, w27 = auswertung.jahreswerte(conn, 2026), auswertung.jahreswerte(conn, 2027)
    assert w26["weg_topf_cent"] == 32100 and w26["weg_topf_zufluss_jahr_cent"] == 32100
    assert w27["weg_topf_cent"] == 32100 + 33000 - 10000
    assert (w27["weg_topf_zufluss_jahr_cent"], w27["weg_topf_minderung_jahr_cent"]) == (33000, 10000)


# --------------------------------------------------------------------------- Erhaltungsrücklage
def test_ruecklage_split_aendert_sofort_wie_heute_und_bestand(conn):
    buche(conn, "Hausgeld Wohnung Nr.20", "299", "Hausgeld")
    buche(conn, "(davon Erhaltungsrücklage)", "-37,18", "Erhaltungsrücklage")
    w = topf_2026(conn)
    assert w["sofort_cent"] == 29900 - 3718 and w["ruecklage_cent"] == 3718
    assert w["ruecklage_zugefuehrt_jahr_cent"] == 3718 and w["ruecklage_bestand_cent"] == 3718
    assert w["weg_topf_cent"] == 29900                                   # Split ist kein zweiter Zufluss


def test_ruecklage_bestand_mit_manuellen_bewegungen(conn):
    buche(conn, "(davon Erhaltungsrücklage)", "-37,18", "Erhaltungsrücklage")
    a = ruecklage.anlegen(conn, {"jahr": 2025, "art": "Anfangsbestand", "betrag": "100,00"})
    e = ruecklage.anlegen(conn, {"jahr": 2026, "art": "Entnahme", "betrag": "-20,00", "datum": "2026-06-30", "notiz": "Dach"})
    assert (a["betrag_cent"], e["betrag_cent"], e["betrag"]) == (10000, -2000, "-20,00")
    w = topf_2026(conn)
    assert w["ruecklage_bestand_cent"] == 3718 + 10000 - 2000
    assert w["ruecklage_bewegung_jahr_cent"] == -2000
    assert auswertung.jahreswerte(conn, 2025)["ruecklage_bestand_cent"] == 10000
    ruecklage.aendern(conn, e["id"], {"betrag": "-30,00", "grund": "Betrag korrigiert"})
    assert topf_2026(conn)["ruecklage_bestand_cent"] == 3718 + 10000 - 3000
    ruecklage.loeschen(conn, a["id"], "Test")
    assert topf_2026(conn)["ruecklage_bestand_cent"] == 3718 - 3000
    verlauf = core.verlauf(conn, "ruecklage_bewegung", e["id"])
    assert [v["aktion"] for v in verlauf] == ["angelegt", "geändert"] and verlauf[1]["grund"] == "Betrag korrigiert"
    assert json.loads(core.verlauf(conn, "ruecklage_bewegung", a["id"])[-1]["vorher_json"])["betrag_cent"] == 10000
    assert conn.execute("SELECT COUNT(*) FROM aenderung WHERE tabelle='ruecklage_bewegung' AND aktion='gelöscht'").fetchone()[0] == 1


def test_ruecklage_validierung(conn):
    for body, text in (({"jahr": 2026, "art": "Quatsch", "betrag": "1"}, "art"),
                       ({"jahr": 2026, "art": "Zins", "betrag": "0"}, "nicht 0"),
                       ({"jahr": 2026, "art": "Zins"}, "betrag fehlt"),
                       ({"art": "Zins", "betrag": "1"}, "jahr"),
                       ({"jahr": 20, "art": "Zins", "betrag": "1"}, "jahr"),
                       ({"jahr": 2026, "art": "Zins", "betrag": "1", "datum": "gestern"}, "datum"),
                       ({"jahr": 2026, "art": "Zins", "betrag": "abc"}, "betrag")):
        with pytest.raises(Fehler, match=text):
            ruecklage.anlegen(conn, body)
    assert conn.execute("SELECT COUNT(*) FROM ruecklage_bewegung").fetchone()[0] == 0
    r = ruecklage.anlegen(conn, {"jahr": "2026", "art": "Zins", "betrag_cent": 125})
    with pytest.raises(Fehler, match="nicht änderbar"):
        ruecklage.aendern(conn, r["id"], {"erstellt": "x"})
    with pytest.raises(Fehler, match="nicht gefunden"):
        ruecklage.aendern(conn, 999, {"notiz": "x"})
    with pytest.raises(Fehler, match="Grund"):
        ruecklage.loeschen(conn, r["id"], "")


def test_ruecklage_ist_im_vollexport(conn, data_dir):
    from openpyxl import load_workbook
    from app import exporter
    ruecklage.anlegen(conn, {"jahr": 2026, "art": "Anfangsbestand", "betrag": "100"})
    fuelle(conn)
    r = exporter.vollexport(conn, data_dir.parent / "ex")
    wb = load_workbook(data_dir.parent / "ex" / r["datei"])
    assert [c.value for c in wb["Ruecklage"][1]][:5] == ["ID", "Jahr", "Datum", "Art", "Betrag (Zugang +, Abgang −)"]
    assert wb["Ruecklage"].cell(2, 4).value == "Anfangsbestand" and float(wb["Ruecklage"].cell(2, 5).value) == 100.0
    kopf = [c.value for c in wb["Zahlungen"][1]]
    flags = [row[kopf.index("mindert WEG-Topf")].value for row in wb["Zahlungen"].iter_rows(min_row=2)]
    assert flags.count("ja") == 1


# --------------------------------------------------------------------------- Golden (Excel-Fixture)
GOLDEN = ("bezahlt_cent", "afa_wohnung_kumuliert_cent", "finanzierung_cent", "sofort_cent", "offen_cent", "anzahl_zeilen")


def test_golden_2026_bleibt_mit_weg_topf_unveraendert(conn, fixture_xlsx):
    importer.excel_importieren(conn, fixture_xlsx)
    w0 = auswertung.jahreswerte(conn, 2026)
    assert (w0["bezahlt_cent"], w0["afa_wohnung_kumuliert_cent"], w0["finanzierung_cent"], w0["sofort_cent"]) == (
        26637902, 43406380, 661715, 41187)
    assert (w0["offen_cent"], w0["anzahl_zeilen"]) == (9381600, 34)
    # Hausgeld 299 + 22 aus dem Excel, Rücklagen-Split 41,08 € (importiert, Kategorie Erhaltungsrücklage)
    assert w0["weg_topf_zufluss_jahr_cent"] == 32100 and w0["weg_topf_cent"] == 32100
    assert w0["ruecklage_bestand_cent"] == 4108 and w0["ruecklage_cent"] == 4108
    # Der Excel-Importer erzeugt keinen Vorschuss (INFO - Vorschuss WEG ist kein Zahlungsnachweis)
    assert w0["vorschuss_weg_cent"] == 0
    assert conn.execute("SELECT COUNT(*) FROM zahlung z JOIN werteliste w ON w.id=z.kategorie_id "
                        "WHERE w.text='Vorschuss WEG' OR z.weg_topf=1").fetchone()[0] == 0
    # Vorschuss, Rückzahlung, Rücklagen-Bewegung: Golden-Schlüssel bleiben gleich
    buche(conn, "Vorschuss WEG", "840", "Vorschuss WEG", steuerart="keine", datum="2026-03-01")
    buche(conn, "Vorschuss zurück", "840", "Vorschuss WEG", richtung="Einnahme", datum="2026-11-01")
    ruecklage.anlegen(conn, {"jahr": 2026, "art": "Anfangsbestand", "betrag": "100"})
    w1 = auswertung.jahreswerte(conn, 2026)
    assert all(w1[k] == w0[k] for k in GOLDEN)
    assert w1["weg_topf_cent"] == 32100 and w1["ruecklage_bestand_cent"] == 4108 + 10000
    # Markierung an einer bestehenden Ausgabe ändert keine Golden-Summe, nur den Topf
    hausgeld = conn.execute("SELECT z.id, z.betrag_cent FROM zahlung z JOIN werteliste w ON w.id=z.kategorie_id "
                            "WHERE w.text='Hausgeld' AND z.richtung='Ausgabe' ORDER BY z.id LIMIT 1").fetchone()
    core.zahlung_aendern(conn, hausgeld["id"], {"weg_topf": 1}, "Test Markierung")
    w2 = auswertung.jahreswerte(conn, 2026)
    assert all(w2[k] == w0[k] for k in GOLDEN)
    assert w2["weg_topf_cent"] == 32100 - hausgeld["betrag_cent"]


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


def test_api_ruecklage_und_zahlung_weg_topf(client):
    r = client.post("/api/ruecklage", json={"jahr": 2026, "art": "Anfangsbestand", "betrag": "100,00"})
    assert r.status_code == 200 and r.json()["betrag_cent"] == 10000
    rid = r.json()["id"]
    assert client.post("/api/ruecklage", json={"jahr": 2026, "art": "Zins", "betrag": "0"}).status_code in (409, 422)
    assert [b["id"] for b in client.get("/api/ruecklage?jahr=2026").json()] == [rid]
    assert client.put(f"/api/ruecklage/{rid}", json={"notiz": "n", "grund": "g"}).json()["notiz"] == "n"
    z = client.post("/api/zahlungen", json={"verwendung": "Dach", "betrag": "100", "richtung": "Ausgabe", "kategorie": "Reparatur",
                                            "steuerart": "Sofort", "datum_zahlung": "2026-05-01", "weg_topf": True}).json()
    assert z["weg_topf"] == 1
    w = client.get("/api/auswertung/2026").json()
    assert w["weg_topf_cent"] == -10000 and w["ruecklage_bestand_cent"] == 10000
    assert client.get("/api/uebersicht").json()["werte"]["anzeige"]["weg_topf"] == "-100,00"
    assert client.request("DELETE", f"/api/ruecklage/{rid}", json={"grund": "Test"}).json()["geloescht"] == {"ruecklage_bewegung": 1}


def test_mcp_ruecklage_und_weg_topf(client):
    r = aufruf(client, "ruecklage_bewegung_neu", jahr=2026, art="Anfangsbestand", betrag="100,00")
    assert r["ok"] and r["betrag"] == "100,00"
    rid = r["id"]
    aufruf(client, "ruecklage_bewegung_aendern", id=rid, betrag="-20,00", art="Entnahme", grund="Dach")
    assert [b["betrag_cent"] for b in aufruf(client, "ruecklage_bewegungen", jahr=2026)["bewegungen"]] == [-2000]
    a = aufruf(client, "ausgabe_neu", verwendung="Dach", betrag="100", kategorie="Reparatur", steuerart="Sofort",
               datum_zahlung="2026-05-01", bezahlt="ja", weg_topf=True)
    assert a["id"]
    assert aufruf(client, "auswertung", jahr=2026)["weg_topf_cent"] == -10000
    aufruf(client, "zahlung_aendern", id=a["id"], weg_topf=False, grund="doch nicht")
    assert aufruf(client, "auswertung", jahr=2026)["weg_topf_cent"] == 0
    v = _mcp(client, "ruecklage_bewegung_aendern", id=rid, notiz="x")                    # grund ist Pflicht
    assert "error" in v or v["result"]["isError"] is True
    assert aufruf(client, "ruecklage_bewegung_loeschen", id=rid, grund="Test")["ok"]
