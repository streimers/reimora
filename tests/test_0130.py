"""0.13.0: Querschnitt — Statusbegriffe, Untertitel statt Datumszeile, Todo-Liste, kein Suchknopf,
keine kostenwirksam/ruecklage-Reste im Code, CSP unverändert. Funktions-Tests (Topf, steuerrelevant,
Turnus, Topf-Filter, von/bis) stehen in test_weg_topf.py / test_block_b.py / test_0120.py."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "reimora"
STATIC = APP / "static"


def lies(p):
    return p.read_text(encoding="utf-8")


def test_csp_unveraendert():
    main = lies(APP / "app" / "main.py")
    assert "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; frame-ancestors 'none'" in main
    assert "unsafe-inline" not in main
    index = lies(APP / "static" / "index.html")
    assert "onclick" not in index                      # kein Inline-JS


def test_keine_kostenwirksam_oder_ruecklage_reste_im_backend():
    for p in APP.rglob("*.py"):
        s = lies(p)
        if p.name in ("db.py", "wertelisten.py") or "migrations" in str(p):
            continue          # Migration 014 (db.py/SQL) liest/definiert die alten Strukturen; Seeds dokumentieren den Altbestand
        assert not re.search(r"[.\"']kostenwirksam", s), p
        assert "ruecklage_bewegung" not in s and "ruecklage_art" not in s, p


def test_statusbegriffe_und_farben():
    app, css = lies(STATIC / "app.js"), lies(STATIC / "style.css")
    assert '"Beglichen"' in app and '"Unbezahlt"' in app and '"Zu bestätigen"' in app
    assert "--paid:#2e7d46" in css and "--paid-bg:#e7f2e7" in css          # Bezahlt: schlichtes Grün
    assert "--paid:#7a5a12" not in css                                    # Bernsteinschema der Statusfarbe weg


def test_untertitel_statt_datumszeile():
    app = lies(STATIC / "app.js")
    for text in ("Überblick über Mieteingänge, offene Posten und Tickets", "Jahreswerte der Vermietung"):
        assert text in app
    p2, p4, p6 = lies(STATIC / "p2.js"), lies(STATIC / "p4.js"), lies(STATIC / "p6.js")
    css = lies(STATIC / "style.css")
    assert "Vorgänge, Fristen und Aufgaben rund um die Wohnung" in p2     # Tickets-Untertitel
    assert "Stammdaten der Vermietung" in p4                             # Daten-Untertitel
    assert 'rahmen("buchungen", box, "Mieteingang", null, null, "…", "")' in p6   # Detail-Titel dynamisch
    assert "Letztes Update" not in app                                   # Datumszeile überall weg
    for p in STATIC.glob("*.js"):
        assert not re.search(r'new Date\(\)\.toLocaleDateString', lies(p)), p


def test_todo_liste_und_kein_suchknopf():
    app, p2 = lies(STATIC / "app.js"), lies(STATIC / "p2.js")
    assert "Zu erledigen" in app and "alle anzeigen (" in app            # 0.14.6: Dashboard-Todo, max. 3 sichtbar + Aufklapper
    assert "alle anzeigen →" not in app and "alle Auswertungen" not in app   # 0.14.6: Links entfallen
    for name, quelle in (("app.js", app), ("p2.js", p2)):
        assert 'type: "submit" }, "Suchen"' not in quelle, name           # Suche läuft beim Tippen


def test_weg_topf_hinweistexte():
    app = lies(STATIC / "app.js")
    assert "mindert WEG-Topf (Ausgaben und Einnahmen gleich)" in app      # Bearbeiten-Checkbox
    assert "nicht steuerrelevant" in app                                   # Detail-Zeile
    p2 = lies(STATIC / "p2.js")
    assert "zählt nicht in Einnahmen (Steuer)" in p2                      # Einnahme-Formular-Hinweis


def test_version_sw_mcp():
    from app import config
    assert config.VERSION == "1.0.10"
    assert 'reimora-shell-v60' in lies(STATIC / "sw.js")
    changelog = lies(APP / "CHANGELOG.md")
    assert changelog.startswith("# Changelog\n\n## 1.0.10") and "## 0.15.0" in changelog
    from app import mcp
    namen = {t["name"] for t in mcp.TOOLS}
    assert not any(n.startswith("ruecklage_bewegung") for n in namen)
    assert len(mcp.TOOLS) == 86        # 0.13.3: 78; 0.14.0: +8 Darlehen-Werkzeuge
