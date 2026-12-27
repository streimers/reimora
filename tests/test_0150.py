"""0.15.0 (A-215) — Steueranteil je Buchung: Migration, Rechenkern, Buchung, Export/Import, MCP, Oberfläche."""
import pathlib
import sqlite3

import pytest
from openpyxl import Workbook, load_workbook
from fastapi.testclient import TestClient

from app import auswertung, core, db, erfassung, exporter, importer


@pytest.fixture
def mcp_client(data_dir, monkeypatch):
    monkeypatch.setenv("REIMORA_OPT_MCP_TOKEN", "mcp-test-token")
    from app import mcp
    mcp._rate.clear()
    from app.main import app
    with TestClient(app, base_url="http://testserver") as client:
        yield client


# ---------------------------------------------------------------- 1. Migration 019
def test_migration_019_spalte_default_und_check(conn):
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 19
    assert "steueranteil_prozent" in [r["name"] for r in conn.execute("PRAGMA table_info(zahlung)")]
    conn.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,bezahlt) "
                 "VALUES (2026,'Defaultprobe',100,'Ausgabe','nein')")
    assert conn.execute("SELECT steueranteil_prozent FROM zahlung WHERE verwendung='Defaultprobe'"
                        ).fetchone()[0] == 100
    for schlecht in (0, 101):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,bezahlt,steueranteil_prozent) "
                          "VALUES (2026,'Verboten',100,'Ausgabe','nein',?)", (schlecht,))


# ---------------------------------------------------------------- 2. kaufmännische Rundung
def test_steuer_cent_kaufmaennisch():
    assert auswertung.steuer_cent(1000, 50) == 500
    assert auswertung.steuer_cent(1, 50) == 1          # kaufmännisch auf
    assert auswertung.steuer_cent(3, 50) == 2
    assert auswertung.steuer_cent(-1000, 50) == -500     # Vorzeichen bleibt
    assert auswertung.steuer_cent(-3, 50) == -2
    assert auswertung.steuer_cent(12345, 100) == 12345   # 100 % = unverändert
    assert auswertung.steuer_cent(12345, None) == 12345


# ---------------------------------------------------------------- 3. Anlegen
def test_anlegen_steueranteil(conn):
    z = core.zahlung_anlegen(conn, {"verwendung": "OpenRouter API", "betrag": "100", "kategorie": "Sonstiges",
                                    "steuerart": "Sofort", "steueranteil_prozent": 98,
                                    "datum_zahlung": "2026-01-10"})
    assert z["steueranteil_prozent"] == 98
    z2 = core.zahlung_anlegen(conn, {"verwendung": "Ohne Steuerbezug", "betrag": "40", "kategorie": "Sonstiges",
                                     "steuerart": "keine", "steueranteil_prozent": 98,
                                     "datum_rechnung": "2026-01-05"})
    assert z2["steueranteil_prozent"] == 98
    for schlecht in (0, 101, "abc", 98.5):
        with pytest.raises(core.Fehler):
            core.zahlung_anlegen(conn, {"verwendung": "Verboten", "betrag": "10", "kategorie": "Sonstiges",
                                        "steuerart": "Sofort", "steueranteil_prozent": schlecht,
                                        "datum_rechnung": "2026-01-05"})
    with pytest.raises(core.Fehler, match="AfA"):
        core.zahlung_anlegen(conn, {"verwendung": "AfA verboten", "betrag": "10", "kategorie": "Sonstiges",
                                    "steuerart": "AfA Wohnung", "steueranteil_prozent": 98,
                                    "datum_rechnung": "2026-01-05"})
    z3 = core.zahlung_anlegen(conn, {"verwendung": "AfA voll", "betrag": "10", "kategorie": "Sonstiges",
                                     "steuerart": "AfA Wohnung", "datum_rechnung": "2026-01-05"})
    assert z3["steueranteil_prozent"] == 100


# ---------------------------------------------------------------- 4. Ändern
def test_aendern_steueranteil(conn):
    z = core.zahlung_anlegen(conn, {"verwendung": "Änderung", "betrag": "50", "kategorie": "Sonstiges",
                                    "steuerart": "Sofort", "datum_zahlung": "2026-02-01"})
    assert core.zahlung_aendern(conn, z["id"], {"steueranteil_prozent": 98}, "Test")["steueranteil_prozent"] == 98
    with pytest.raises(core.Fehler):
        core.zahlung_aendern(conn, z["id"], {"steueranteil_prozent": 101}, "Test")
    # Wechsel auf AfA ohne Anteil: still auf 100 zurückgesetzt (kein Fehler)
    b = core.zahlung_aendern(conn, z["id"], {"steuerart": "AfA Küche"}, "Test")
    assert b["steuerart"] == "AfA Küche" and b["steueranteil_prozent"] == 100
    # Wechsel auf AfA mit explizitem 98 in einem Aufruf: Fehler
    with pytest.raises(core.Fehler, match="AfA"):
        core.zahlung_aendern(conn, z["id"], {"steuerart": "AfA Wohnung", "steueranteil_prozent": 98}, "Test")


# ---------------------------------------------------------------- 5. Jahreswerte anteilig
def test_jahreswerte_anteilig(conn):
    core.zahlung_anlegen(conn, {"verwendung": "Sofort 98", "betrag_cent": 10000, "kategorie": "Sonstiges",
                                "steuerart": "Sofort", "steueranteil_prozent": 98, "datum_zahlung": "2026-03-01"})
    core.zahlung_anlegen(conn, {"verwendung": "Fin 50", "betrag_cent": 20000, "kategorie": "Sonstiges",
                                "steuerart": "Finanzierung", "steueranteil_prozent": 50, "datum_zahlung": "2026-03-02"})
    core.zahlung_anlegen(conn, {"verwendung": "Zins 50", "betrag_cent": 30000, "kategorie": "Zinsen",
                                "steuerart": "keine", "steueranteil_prozent": 50, "datum_zahlung": "2026-03-03"})
    core.zahlung_anlegen(conn, {"verwendung": "Miete April", "betrag_cent": 10000, "richtung": "Einnahme",
                                "kategorie": "Miete", "steueranteil_prozent": 50, "datum_zahlung": "2026-04-01"})
    core.zahlung_anlegen(conn, {"verwendung": "WEG-Minderung", "betrag_cent": 5000, "kategorie": "Reparatur",
                                "steuerart": "keine", "steueranteil_prozent": 98, "weg_topf": 1,
                                "datum_zahlung": "2026-04-02"})
    w = auswertung.jahreswerte(conn, 2026)
    assert w["sofort_cent"] == 9800                      # 100 € zu 98 %
    assert w["finanzierung_cent"] == 10000               # 200 € zu 50 %
    assert w["zinsen_cent"] == 15000                     # 300 € zu 50 %
    assert w["gesamt_cent"] == w["bezahlt_cent"] == 65000   # voll: 100 + 200 + 300 + 50 €
    assert w["einnahmen_cent"] == 5000                   # 100 € Miete zu 50 %
    assert w["einnahmen_je_kategorie"] == [{"kategorie": "Miete", "anzahl_zeilen": 1, "betrag_cent": 5000}]
    assert w["einnahmen_alle_cent"] == 10000             # voll
    assert w["weg_topf_minderung_jahr_cent"] == 5000     # Häkchen-Buchung bleibt voll
    # Steuerjahr-Konfliktfall: Zahlung 2026-12-28, manuelles steuerjahr 2027 (Grund Pflicht), 50 %
    core.zahlung_anlegen(conn, {"verwendung": "Miete Dez", "betrag_cent": 20000, "richtung": "Einnahme",
                                "kategorie": "Miete", "datum_zahlung": "2026-12-28", "steuerjahr": 2027,
                                "grund": "10-Tage-Fenster (§ 11)", "steueranteil_prozent": 50})
    assert auswertung.jahreswerte(conn, 2026)["einnahmen_cent"] == 5000      # nicht in 2026
    assert auswertung.jahreswerte(conn, 2027)["einnahmen_cent"] == 10000     # nur 2027, anteilig


# ---------------------------------------------------------------- 5b. Rundung je Buchung + Zuflussjahr statt Buchungsjahr (Fix Luna-Review)
def test_rundung_je_buchung_und_zuflussjahr(conn):
    # Zwei Einnahmen zu je 1 Cent, 50 %: je Buchung kaufmännisch auf 1 Cent → Summe 2
    for i in (1, 2):
        core.zahlung_anlegen(conn, {"verwendung": f"Mini {i}", "betrag_cent": -1, "richtung": "Einnahme",
                                    "kategorie": "Miete", "steueranteil_prozent": 50,
                                    "datum_zahlung": "2026-01-0" + str(i)})
    assert auswertung.jahreswerte(conn, 2026)["einnahmen_cent"] == 2
    # Einzelne Ausgabe 2 Cent, Sofort, 50 %: 0,5 kaufmännisch auf → 1 Cent
    core.zahlung_anlegen(conn, {"verwendung": "Mini Sofort", "betrag_cent": 2, "kategorie": "Sonstiges",
                                "steuerart": "Sofort", "steueranteil_prozent": 50,
                                "datum_zahlung": "2026-02-01"})
    assert auswertung.jahreswerte(conn, 2026)["sofort_cent"] == 1
    # Einnahme mit Zufluss 2026, aber manuellem Buchungsjahr 2027: zählt anteilig in 2026
    core.zahlung_anlegen(conn, {"verwendung": "Miete folgt Steuerjahr", "betrag_cent": -10000,
                                "richtung": "Einnahme", "kategorie": "Miete",
                                "steueranteil_prozent": 50, "jahr": 2027,
                                "datum_zahlung": "2026-12-28"})
    w = auswertung.jahreswerte(conn, 2026)
    assert w["einnahmen_cent"] == 5002                    # 2 Cent-Rundung + 100 € zu 50 %


# ---------------------------------------------------------------- 5c. Schema < 19: Fallback ohne Anteilsspalte
def test_jahreswerte_schema18_ohne_anteilsspalte(data_dir, monkeypatch):
    # Vor Migration 019 (Migrationstest): die Spalte fehlt, der Fallback muss 100 % annehmen statt zu fallen.
    from app import db
    echte = db._migrations()
    monkeypatch.setattr(db, "_migrations", lambda: [m for m in echte if m[0] <= 18])
    c = db.connect()
    try:
        assert db.migrate(c) == 18
        c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,kategorie_id,steuerjahr,status) "
                  "VALUES (2026,'Alt-Miete',-10000,'Einnahme',"
                  "(SELECT id FROM werteliste WHERE liste='zahlung_kategorie' AND schluessel='miete'),2026,'aktiv')")
        assert auswertung.jahreswerte(c, 2026)["einnahmen_cent"] == 10000
    finally:
        c.close()



# ---------------------------------------------------------------- 6. Golden: test_import_golden.py unverändert (Suite)


# ---------------------------------------------------------------- 7. Storno
def test_storno_uebernimmt_anteil(conn):
    z = core.zahlung_anlegen(conn, {"verwendung": "Storno-Test", "betrag_cent": 10000, "kategorie": "Sonstiges",
                                    "steuerart": "Sofort", "steueranteil_prozent": 98, "datum_zahlung": "2026-05-01"})
    r = core.storno(conn, z["id"], "Falsch gebucht")
    assert r["storno"]["steueranteil_prozent"] == 98
    w = auswertung.jahreswerte(conn, 2026)
    assert w["sofort_cent"] == 0                        # 98 % − 98 %: Storno-Paar hebt sich netto auf
    assert w["bezahlt_cent"] == 0


# ---------------------------------------------------------------- 8. Vorlagen/Vorschläge
def test_vorschlaege_liefern_anteil(conn):
    core.zahlung_anlegen(conn, {"verwendung": "OpenRouter API", "betrag_cent": 5000, "kategorie": "Sonstiges",
                                "steuerart": "Sofort", "steueranteil_prozent": 98, "datum_zahlung": "2026-06-01"})
    # „letzte Einnahme ohne Miete“: Miete hat ihr eigenes Formular — Stellplatz zählt
    core.zahlung_anlegen(conn, {"verwendung": "Stellplatz Juli", "betrag_cent": 10000, "richtung": "Einnahme",
                                "kategorie": "Stellplatz", "steueranteil_prozent": 50, "datum_zahlung": "2026-07-01"})
    v = erfassung.vorschlaege(conn)
    assert v["vorlagen"]["OpenRouter API"]["steueranteil_prozent"] == 98
    assert v["letzte"]["steueranteil_prozent"] == 98
    assert v["letzte_einnahme"]["steueranteil_prozent"] == 50


# ---------------------------------------------------------------- 9. Export O/P + Reimport
def test_export_op_einnahmen_vollexport_und_reimport(conn, tmp_path):
    core.zahlung_anlegen(conn, {"verwendung": "Volle Buchung", "betrag_cent": 3000, "kategorie": "Sonstiges",
                                "steuerart": "Sofort", "datum_zahlung": "2026-08-01"})
    core.zahlung_anlegen(conn, {"verwendung": "Anteil 98", "betrag_cent": 10000, "kategorie": "Sonstiges",
                                "steuerart": "Sofort", "steueranteil_prozent": 98, "datum_zahlung": "2026-08-02"})
    core.zahlung_anlegen(conn, {"verwendung": "Miete August", "betrag_cent": 10000, "richtung": "Einnahme",
                                "kategorie": "Miete", "steueranteil_prozent": 50, "datum_zahlung": "2026-08-03"})
    p = exporter.excel_exportieren(conn, tmp_path / "ex")
    wb = load_workbook(p, data_only=True)
    ws = wb["2026"]
    assert ws.cell(2, 15).value == "Steueranteil %" and ws.cell(2, 16).value == "steuerrelevant €"
    r98 = next(r for r in range(3, ws.max_row + 1) if ws.cell(r, 2).value == "Anteil 98")
    assert ws.cell(r98, 15).value == 98 and round(float(ws.cell(r98, 16).value), 2) == 98.0
    r100 = next(r for r in range(3, ws.max_row + 1) if ws.cell(r, 2).value == "Volle Buchung")
    assert ws.cell(r100, 15).value is None and ws.cell(r100, 16).value is None
    assert ws.auto_filter.ref.startswith("A2:P")
    e = wb["Einnahmen"]
    assert e.cell(1, 9).value == "Steueranteil %" and e.cell(1, 10).value == "steuerrelevant €"
    assert e.cell(2, 9).value == 50 and round(float(e.cell(2, 10).value), 2) == 50.0
    assert e.cell(4, 3).value == "Summe Einnahmen:" and round(float(e.cell(4, 4).value), 2) == 100.0   # bleibt voll
    assert e.cell(6, 3).value == "Summe steuerrelevant:" and round(float(e.cell(6, 4).value), 2) == 50.0
    wbv, _ = exporter.vollexport_wb(conn)
    assert "Steueranteil %" in [c.value for c in wbv["Zahlungen"][1]]
    # Reimport des eigenen Exports: 98 % überlebt, zweiter Lauf erzeugt keine Dublette
    c2 = db.connect(tmp_path / "zweite.sqlite")
    db.migrate(c2)
    r1 = importer.excel_importieren(c2, p)
    assert r1["neu"] == 2      # nur die Ausgaben stehen im Jahresblatt; Stopp an „Gesamt bezahlt:“ bleibt
    assert c2.execute("SELECT steueranteil_prozent FROM zahlung WHERE verwendung='Anteil 98'"
                      ).fetchone()[0] == 98
    r2 = importer.excel_importieren(c2, p)
    assert r2["neu"] == 0 and r2["uebersprungen"] == r1["neu"]
    c2.close()


# ---------------------------------------------------------------- 9b. Import-Fehlerpfade Spalte O
def _mini_xlsx(path, zeilen):
    """zeilen: [(verwendung, O-Wert oder None, afA-basis 'Wo'|None)] — Blatt 2026, Spalten A–O."""
    wb = Workbook()
    ws = wb.active
    ws.title = "2026"
    ws.cell(1, 1, "Ausgaben für das Jahr 2026")
    for i, h in enumerate(["Nr. ", "Verwendung", "Empfänger", "Betrag", "AfA Basis", "Finanzierung", "Sofort",
                           "Datum Rechnung", "Rechnungsnr.", "Fälligkeit", "bezahlt", "Datum Zahlung", "Quelle",
                           "Kommentar", "Steueranteil %"], 1):
        ws.cell(2, i, h)
    for j, (verw, anteil, basis) in enumerate(zeilen):
        r = 3 + j
        ws.cell(r, 2, verw)
        ws.cell(r, 4, 100.0)
        if basis:
            ws.cell(r, 5, basis)
        if anteil is not None:
            ws.cell(r, 15, anteil)
    wb.save(path)


def test_import_fehlerpfade_spalte_o(conn, tmp_path):
    _mini_xlsx(tmp_path / "fehler.xlsx", [
        ("O-98komma5", 98.5, None),
        ("O-abc", "abc", None),
        ("O-null", 0, None),
        ("O-101", 101, None),
        ("O-AfA98", 98, "Wo"),
        ("O-leer", None, None),
    ])
    r = importer.excel_importieren(conn, tmp_path / "fehler.xlsx")
    assert r["neu"] == 6

    def row(verw):
        return conn.execute("SELECT steueranteil_prozent, roh_json FROM zahlung WHERE verwendung=?", (verw,)).fetchone()

    for verw in ("O-98komma5", "O-abc", "O-null", "O-101", "O-AfA98", "O-leer"):
        assert row(verw)[0] == 100
    for verw in ("O-98komma5", "O-abc", "O-null", "O-101"):
        assert "Steueranteil ungültig" in row(verw)[1]
    assert "AfA" in row("O-AfA98")[1]
    assert "_hinweise" not in (row("O-leer")[1] or "{}")


# ---------------------------------------------------------------- 10. MCP
def test_mcp_toolzahl_und_schemas(mcp_client):
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    tools = r.json()["result"]["tools"]
    assert len(tools) == 86
    by_name = {t["name"]: t for t in tools}
    for name in ("ausgabe_neu", "zahlung_neu", "zahlung_aendern"):
        assert by_name[name]["inputSchema"]["properties"].get("steueranteil_prozent") == {"type": "integer"}
        assert "steueranteil_prozent" in by_name[name]["description"]


# ---------------------------------------------------------------- 11. Runde 2: Oberfläche, Version, Cache, CHANGELOG
def _lies(datei):
    return (pathlib.Path(__file__).resolve().parent.parent / "reimora" / datei).read_text()


def test_runde2_version_und_cache():
    assert 'version: "0.15.0"' in _lies("config.yaml")
    from app.config import VERSION
    assert VERSION == "0.15.0"
    assert 'const SHELL = "reimora-shell-v49";' in _lies("static/sw.js")


def test_runde2_ui_strings():
    p2 = _lies("static/p2.js")
    assert 'fld("Steueranteil %", anteil, "steueranteil")' in p2
    assert 'fld("Steueranteil %", eanteil, "steueranteil")' in p2
    assert "steueranteil_prozent: +anteil.value || 100" in p2
    assert "steueranteil_prozent: +eanteil.value || 100" in p2
    app = _lies("static/app.js")
    assert 'fld("Steueranteil %", eAnteil, "steueranteil")' in app
    assert "steueranteil_prozent: +eAnteil.value || 100" in app
    assert 'class: "anteil"' in app
    assert ".booking-amount .anteil" in _lies("static/style.css")


def test_runde2_changelog():
    text = _lies("CHANGELOG.md")
    assert "## 0.15.0 — Steueranteil je Buchung (A-215) (27.12.2026)" in text
