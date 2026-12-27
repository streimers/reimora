"""Umbau 1: Migration 005 (Bereinigung), Finanz-Export und Vollexport (Inhalt, Filter, Lesbarkeit, API)."""
import io
import sqlite3

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import auswertung, config, db, exporter, importer, suche
from app.core import Fehler
from conftest import baue_db

PW = "test-passwort-123"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


# ---------------------------------------------------------------- Migration 005
def zaehle(c, *tabellen):
    return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tabellen}


def test_migration_005_zaehlproben_und_fts_neu_aufgebaut(data_dir):
    baue_db(config.db_path(), bis=4, mit_testdaten=True)
    c = db.connect()
    assert c.execute("PRAGMA user_version").fetchone()[0] == 4
    vorher = zaehle(c, "dokument", "dokument_fakt", "eingang", "eintrag_anhang", "zahlung", "vorgang", "eintrag")
    assert vorher == {"dokument": 2, "dokument_fakt": 1, "eingang": 1, "eintrag_anhang": 1, "zahlung": 2, "vorgang": 1, "eintrag": 1}
    assert db.migrate(c) == 19 and c.execute("PRAGMA user_version").fetchone()[0] == 19
    nachher = zaehle(c, "dokument", "eintrag_anhang", "zahlung", "vorgang", "eintrag")
    assert nachher == {"dokument": 0, "eintrag_anhang": 0, "zahlung": 2, "vorgang": 1, "eintrag": 1}       # Buchungen/Tickets bleiben
    assert not c.execute("SELECT name FROM sqlite_master WHERE name IN ('dokument_fakt','eingang','idx_fakt_dokument','idx_eingang_drive')").fetchall()
    assert c.execute("SELECT beleg_dokument_id FROM zahlung WHERE id=1").fetchone()[0] is None
    # 012 loescht die Einstellung faelligkeitstag (W0); die uebrige Testeinstellung bleibt
    # 012 (0.11.0) nimmt die Einstellung faelligkeitstag mit weg (W0); hier war sie die einzige
    assert c.execute("SELECT COUNT(*) FROM einstellung WHERE key='faelligkeitstag'").fetchone()[0] == 0
    assert [r[0] for r in c.execute("SELECT tabelle FROM aenderung")] == ["zahlung"]                       # Verlauf zu Entferntem weg
    # FTS: keine Geistertreffer, Rest per Python neu gebaut (Buchungen, Tickets, Einträge)
    assert suche.suchen(c, "Geisterwort") == [] and suche.suchen(c, "Mietvertrag") == []
    assert [x["typ"] for x in suche.suchen(c, "Handwerker")] == ["zahlung"]
    assert {x["typ"] for x in suche.suchen(c, "Wasserfleck")} == {"vorgang", "eintrag"}                  # Eintrag trägt den Ticket-Titel
    assert [x["typ"] for x in suche.suchen(c, "Foto")] == ["eintrag"]
    assert db.migrate(c) == 19                                                                              # idempotent
    c.close()


def test_migration_von_v2_ueber_alle_stufen(data_dir):
    c = db.connect()
    for n, sql in db._migrations()[:2]:
        c.execute("BEGIN IMMEDIATE")
        for stmt in db._split(sql):
            c.execute(stmt)
        c.execute(f"PRAGMA user_version = {n}")
        c.execute("COMMIT")
    c.execute("INSERT INTO dokument(dateipfad,dateiname,sha256,groesse,mime,titel) VALUES ('a.pdf','a.pdf','s',1,'application/pdf','Alt')")
    c.execute("INSERT INTO eingang(dateiname,anzeigename,sha256,groesse,mime,herkunft) VALUES ('e.pdf','e.pdf','s2',1,'application/pdf','Upload')")
    c.execute("INSERT INTO objekt(bezeichnung) VALUES ('Bleibt')")
    assert [n for n, _ in db._migrations()] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19] and db.migrate(c) == 19 == db.neueste_version()
    assert zaehle(c, "dokument", "objekt") == {"dokument": 0, "objekt": 1}
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    c.close()


def test_frische_datenbank_hat_keine_entfernten_tabellen(conn):
    namen = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not namen & {"dokument_fakt", "eingang"}
    assert {"dokument", "eintrag_anhang", "zahlung", "vorgang", "eintrag", "mcp_aufruf"} <= namen
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 19


# ---------------------------------------------------------------- Testdaten über die API
@pytest.fixture
def c(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        assert cl.post("/api/login", json={"passwort": PW}).status_code == 200
        yield cl


def seed(c):
    o = c.post("/api/objekte", json={"bezeichnung": "Whg 12", "einheit": "WE 12"}).json()
    k = c.post("/api/kontakte", json={"name": "Max Mieter", "rolle": "Mieter", "notiz": "=SUMME(A1)"}).json()
    mv = c.post("/api/mietverhaeltnisse", json={"objekt_id": o["id"], "mieter_kontakt_id": k["id"], "beginn": "2026-11-01",
                                                "grundmiete": "1200", "nebenkosten_vz": "180"}).json()
    c.post("/api/mieteingaenge", json={"datum": "2026-12-03", "betrag": "1380", "mietverhaeltnis_id": mv["id"]})
    a1 = c.post("/api/ausgaben", json={"verwendung": "Heizung Dezember", "betrag": "123,45", "kategorie": "Reparatur", "steuerart": "Sofort",
                                       "datum_rechnung": "2026-12-05", "datum_zahlung": "2026-12-20", "bezahlt": "ja"}).json()
    c.post("/api/ausgaben", json={"verwendung": "Schornsteinfeger Januar", "betrag": "50", "kategorie": "Reparatur", "steuerart": "Sofort",
                                  "datum_rechnung": "2027-01-10", "datum_zahlung": "2027-01-12", "bezahlt": "ja"})
    v = c.post("/api/vorgaenge", json={"titel": "Heizung kalt", "tags": "heizung", "kontakt_id": k["id"]}).json()
    e = c.post(f"/api/vorgaenge/{v['id']}/eintraege", json={"text": "Foto vom Thermostat", "art": "vor Ort"}).json()
    anh = c.post(f"/api/vorgaenge/{v['id']}/anhang", files={"datei": ("thermostat.jpg", io.BytesIO(JPG))}, data={"eintrag_id": str(e["id"])}).json()
    beleg = c.post(f"/api/zahlungen/{a1['id']}/beleg", files={"datei": ("rechnung.pdf", io.BytesIO(PDF))}).json()
    return {"objekt": o, "kontakt": k, "mv": mv, "vorgang": v, "eintrag": e, "anhang": anh, "beleg": beleg, "ausgabe": a1}


SHEETS = ["Übersicht", "Zahlungen", "Mietverhältnisse", "Personen", "Mietanpassungen", "Sollstellungen", "Zuordnungen", "Objekte",
          "Kontakte", "Tickets", "Ticket-Einträge", "Anhänge", "Ereignisse", "Zaehler", "Zaehlerstaende", "Vertraege", "Änderungsverlauf",
          "WEG", "WEG-Einheiten", "WEG-Sollstellungen", "Einstellungen",
          "Darlehen", "Darlehen-Sollstellungen", "Darlehen-Zahlungen"]


def zeilen(ws):
    return [[cell.value for cell in row] for row in ws.iter_rows(min_row=2)]


# ---------------------------------------------------------------- Vollexport
def test_vollexport_blaetter_inhalt_und_lesbarkeit(c, data_dir):
    s = seed(c)
    conn = db.connect()
    try:
        r = exporter.vollexport(conn, tmp := data_dir.parent / "ex")
    finally:
        conn.close()
    wb = load_workbook(tmp / r["datei"])
    assert wb.sheetnames == SHEETS and r["datei"].startswith("Reimora-Vollexport-") and r["groesse"] > 0
    # je Tabellenblatt: Kopf fett, Autofilter, Kopfzeile eingefroren, keine Formeln
    for ws in wb.worksheets[1:]:
        assert all(cell.font.bold for cell in ws[1] if cell.value is not None), ws.title
        assert ws.freeze_panes == "A2" and ws.auto_filter.ref and ws.column_dimensions["A"].width >= 4, ws.title
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                assert cell.data_type != "f", (ws.title, cell.coordinate)
    z = wb["Zahlungen"]
    kopf = [x.value for x in z[1]]
    col = {name: i for i, name in enumerate(kopf)}
    rows = zeilen(z)
    heizung = [r for r in rows if r[col["Verwendung"]] == "Heizung Dezember"][0]
    assert str(heizung[col["Betrag"]]) == "123.45" and z.cell(2, col["Betrag"] + 1).number_format == "#,##0.00 €"
    d = [row[col["Datum Zahlung"]] for row in rows if row[col["Verwendung"]] == "Heizung Dezember"][0]
    assert d.year == 2026 and d.month == 12 and d.day == 20
    idx = [i for i, r_ in enumerate(rows) if r_[col["Verwendung"]] == "Heizung Dezember"][0]
    assert z.cell(idx + 2, col["Datum Zahlung"] + 1).number_format == "DD.MM.YYYY"
    assert heizung[col["Beleg-Anhang-ID"]] == s["beleg"]["id"] and heizung[col["Richtung"]] == "Ausgabe"
    miete = [r_ for r_ in rows if r_[col["Richtung"]] == "Einnahme"][0]
    assert float(miete[col["Betrag"]]) == -1380.0                                                          # Kostensicht, in der Übersicht erklärt
    # Stammdaten und Tickets
    assert [(r_[1], r_[2]) for r_ in zeilen(wb["Objekte"])] == [("vermietet", "Whg 12")]
    kont = zeilen(wb["Kontakte"])[0]
    assert kont[1] == "Max Mieter" and kont[6] == "=SUMME(A1)"                                         # bleibt Text, keine Formel
    assert wb["Kontakte"].cell(2, 7).data_type == "s"
    t = zeilen(wb["Tickets"])[0]
    assert t[2] == "Heizung kalt" and t[7] == "Max Mieter" and t[9] == "heizung" and t[1].startswith("2026-")
    e = zeilen(wb["Ticket-Einträge"])[0]
    assert e[2] == t[1] and e[7] == "Foto vom Thermostat" and e[8] == 1
    # Anhänge: Verweisliste (Ticket-Nr., Eintrag, Dateiname, Art, Größe, Datum), keine Dateien
    anh = {r_[5]: r_ for r_ in zeilen(wb["Anhänge"])}
    assert set(anh) == {"thermostat.jpg", "rechnung.pdf"}
    a = anh["thermostat.jpg"]
    assert a[1] == t[1] and a[2] == s["eintrag"]["id"] and a[6] == "Foto" and a[8] == len(JPG) and a[9] is not None and len(a[10]) == 64
    assert anh["rechnung.pdf"][4] == s["ausgabe"]["id"] and anh["rechnung.pdf"][6] == "Beleg"
    # Übersicht: Zeilenzahlen stimmen mit den Blättern überein, Jahreswerte aus auswertung
    u = wb["Übersicht"]
    zaehl = {u.cell(r_, 1).value: u.cell(r_, 2).value for r_ in range(7, 7 + len(SHEETS) - 1)}
    for name in SHEETS[1:]:
        assert zaehl[name] == len(zeilen(wb[name])), name
    texte = [u.cell(r_, 1).value for r_ in range(1, u.max_row + 1)]
    assert "Mieteingang im Zeitraum (aktive Einnahmen)" in texte
    # keine Geheimnisse
    alles = " ".join(str(cell.value) for ws in wb.worksheets for row in ws.iter_rows() for cell in row if cell.value is not None).lower()
    for tabu in ("mcp_token", "access_password", "token_hash", PW):
        assert tabu not in alles


def test_vollexport_zeitraum_filtert_datierte_zeilen_stammdaten_bleiben(c, data_dir):
    seed(c)
    conn = db.connect()
    try:
        alle = exporter.vollexport(conn, data_dir.parent / "ex")
        dez = exporter.vollexport(conn, data_dir.parent / "ex", von="2026-12-01", bis="2026-12-31", name="dez.xlsx")
        jan = exporter.vollexport(conn, data_dir.parent / "ex", von="2027-01-01", name="jan.xlsx")
    finally:
        conn.close()
    ex = data_dir.parent / "ex"
    def verw(name):
        return [r_[7] for r_ in zeilen(load_workbook(ex / name)["Zahlungen"])]
    assert "Schornsteinfeger Januar" in verw(alle["datei"]) and "Heizung Dezember" in verw(alle["datei"])
    assert "Heizung Dezember" in verw("dez.xlsx") and "Schornsteinfeger Januar" not in verw("dez.xlsx")
    assert verw("jan.xlsx") == ["Schornsteinfeger Januar"]
    assert dez["zeilen"] < alle["zeilen"] and jan["zeilen"] < dez["zeilen"] + 5
    wj = load_workbook(ex / "jan.xlsx")
    assert len(zeilen(wj["Objekte"])) == 1 and len(zeilen(wj["Kontakte"])) == 1 and len(zeilen(wj["Mietverhältnisse"])) == 1   # Stammdaten ungefiltert
    assert wj["Übersicht"]["B3"].value == "2027-01-01 bis heute"


def test_zeitraum_pruefung():
    assert exporter.zeitraum() == (None, None) and exporter.zeitraum("", None) == (None, None)
    assert exporter.zeitraum("2026-01-01", "2026-12-31") == ("2026-01-01", "2026-12-31")
    for bad in (("31.12.2026", None), (None, "morgen"), ("2026-13-01", None), ("2027-01-01", "2026-12-31")):
        with pytest.raises(Fehler):
            exporter.zeitraum(*bad)


def test_exportnamen():
    from datetime import datetime
    j = datetime(2026, 12, 5, 9, 7, tzinfo=config.TZ)
    assert exporter.dateiname("Vollexport", j, monat=True) == "Reimora-Vollexport-2026-12.xlsx"
    assert exporter.dateiname("Finanz-export", j) == "Reimora-Finanz-export-2026-12-05-0907.xlsx"
    assert exporter.dateiname("Finanz-export", zusatz="2026-jahresabschluss") == "Reimora-Finanz-export-2026-jahresabschluss.xlsx"


# ---------------------------------------------------------------- Finanz-Export gegen die Sollzahlen
def test_finanz_export_reproduziert_die_vier_sollzahlen(conn, fixture_xlsx, tmp_path):
    importer.excel_importieren(conn, fixture_xlsx)
    r = exporter.finanz_export(conn, tmp_path)
    assert r["datei"].startswith("Reimora-Finanz-export-") and r["zeilen"] > 50
    wb = load_workbook(tmp_path / r["datei"], data_only=True)
    assert [x for x in wb.sheetnames if x.isdigit()] == ["2025", "2026"] and "Einnahmen" in wb.sheetnames
    ws = wb["2026"]
    kopf = [row for row in range(3, ws.max_row + 1) if ws.cell(row, 3).value == "Gesamt bezahlt:"][0]
    assert round(ws.cell(kopf, 4).value, 2) == 266379.02            # 2026 bezahlt
    assert round(ws.cell(kopf, 6).value, 2) == 6617.15              # Finanzierung
    assert round(ws.cell(kopf, 7).value, 2) == 411.87               # Sofort
    # 0.13.1 (Q-7): AfA-Basis-/„davon bezahlt“-Zeilen sind raus — stattdessen die WEG-Topf-Zeilen
    assert ws.cell(kopf + 5, 5).value == "WEG-Topf (Bestand):"
    assert ws.cell(kopf + 7, 5).value == "Topf-Minderung (Häkchen):"
    # und identisch zur Backend-Auswertung (eine Quelle der Wahrheit)
    w = auswertung.jahreswerte(conn, 2026)
    assert (w["bezahlt_cent"], w["finanzierung_cent"], w["sofort_cent"]) == (26637902, 661715, 41187)
    assert "afa_wohnung_davon_bezahlt_cent" not in w and "afa_wohnung_leitwert_cent" not in w   # 0.13.1 (Q-7)
    assert round(ws.cell(kopf + 5, 6).value, 2) == round(w["weg_topf_cent"] / 100, 2)
    # Vollexport: dieselben Zahlen in der Übersicht (AfA-Spalte → WEG-Topf-Spalten, 0.13.1/Q-7)
    v = exporter.vollexport(conn, tmp_path)
    u = load_workbook(tmp_path / v["datei"])["Übersicht"]
    jahr2026 = [[cell.value for cell in row] for row in u.iter_rows() if row[0].value == 2026][0]
    assert [round(float(x), 2) for x in jahr2026[1:2] + jahr2026[6:8]] == [266379.02, 6617.15, 411.87]
    assert round(float(jahr2026[4]), 2) == round(w["weg_topf_cent"] / 100, 2)


def test_finanz_export_zeitraum_waehlt_jahresblaetter(conn, fixture_xlsx, tmp_path):
    importer.excel_importieren(conn, fixture_xlsx)
    def blaetter(**kw):
        r = exporter.finanz_export(conn, tmp_path, name=f"f{len(list(tmp_path.iterdir()))}.xlsx", **kw)
        return [x for x in load_workbook(tmp_path / r["datei"]).sheetnames if x.isdigit()]
    assert blaetter() == ["2025", "2026"]
    assert blaetter(von="2026-01-01", bis="2026-12-31") == ["2026"]
    assert blaetter(bis="2025-12-31") == ["2025"]
    assert blaetter(von="2027-01-01") == []


# ---------------------------------------------------------------- API
def test_api_exporte(c, data_dir):
    seed(c)
    r = c.post("/api/exporte/finanz", json={})
    assert r.status_code == 200 and set(r.json()) == {"datei", "groesse", "zeilen", "download"}
    dl = c.get(r.json()["download"])
    assert dl.status_code == 200 and dl.content[:4] == b"PK\x03\x04" and dl.headers["content-disposition"].startswith("attachment")
    v = c.post("/api/exporte/vollexport", json={"von": "2026-12-01", "bis": "2026-12-31"})
    assert v.status_code == 200 and v.json()["datei"].startswith("Reimora-Vollexport-")
    assert load_workbook(io.BytesIO(c.get(v.json()["download"]).content)).sheetnames == SHEETS
    assert c.post("/api/exporte/vollexport").status_code == 200                      # Body optional
    assert {x["datei"] for x in c.get("/api/exporte").json()} >= {r.json()["datei"], v.json()["datei"]}
    for pfad in ("/api/exporte/finanz", "/api/exporte/vollexport"):
        assert c.post(pfad, json={"von": "kein Datum"}).status_code == 422
        assert c.post(pfad, json={"von": "2027-01-01", "bis": "2026-01-01"}).status_code == 422
    assert c.get("/api/exporte/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert c.get("/api/exporte/nope.xlsx").status_code == 404
    assert not list(config.exporte_dir().glob("*.tmp"))                              # kein Temp-Rest
