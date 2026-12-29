"""1.0.7: Kleinkram — Stornobuchung (A-224), Titelumbruch (A-225), Abstand details.aktion (A-226).

Statisch geprüft (Frontend + Design-Guide) wie die übrigen UI-Tests; Backend nur Text."""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"
GUIDE = Path(__file__).resolve().parent.parent.parent / "DESIGN-GUIDE-1.0.0.md"


def _lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- A-224: Stornobuchung

def test_stornobuchung_label_minus_rueckbuchung():
    app = _lies("app.js")
    assert 'z.storno_von_id ? "Stornobuchung"' in app
    assert 'z.storniert_durch_id ? "Storniert"' in app
    assert 'z.storno_von_id ? "Storno" :' not in app
    assert 'const stornoZeile = (z) => !!(z.storno_von_id || z.storniert_durch_id);' in app
    assert 'const betragAnzeige = (z) => (z.storno_von_id ? "-" : "") + z.betrag;' in app
    # Buchungszeile: neutraler Betrag, Minus, Kleinzeile Rückbuchung
    assert 'stornoZeile(z) ? "storno" : z.richtung === "Einnahme" ? "einnahme" : "ausgabe"' in app
    assert 'h("strong", {}, betragAnzeige(z) + " €")' in app
    assert 'h("small", {}, z.storno_von_id ? "Rückbuchung" : (z.richtung || "Buchung"))' in app
    # Detailseite ebenfalls mit Minus
    assert '["Betrag", betragAnzeige(z) + " €"]' in app
    assert app.count('["Betrag", betragAnzeige(z) + " €"]') == 2
    # Daten unverändert: Backend-Betrag bleibt positiv (0.14.5)
    assert "abs(r[\"betrag_cent\"])" in (APP / "app" / "core.py").read_text(encoding="utf-8")


def test_storno_betrag_neutral_css():
    css = _lies("style.css")
    assert ".booking-amount.storno strong { color:var(--ink); }" in css
    assert ".booking-amount.ausgabe strong { color:var(--ausgabe); }" in css
    assert ".booking-amount.einnahme strong { color:var(--einnahme); }" in css


# ---------------------------------------------------------------- A-224: „Turnus“

def test_turnus_statt_monatsvorgang():
    app = _lies("app.js")
    assert 'h("span", { class: "tag blau" }, "Turnus")' in app
    assert '"Monatsvorgang"' not in app
    assert app.count('zahlenZelle("Bestätigen", String(monate.length), "Turnus", "warn", monate.length > 0, ') == 2
    assert '"Monatsvorgänge"' not in app
    core = (APP / "app" / "core.py").read_text(encoding="utf-8")
    assert '"über den Turnus oder Storno korrigieren")' in core
    assert "über den Monatsvorgang oder Storno" not in core


# ---------------------------------------------------------------- A-225: Titelumbruch

def test_titel_umbruch_max_zwei_zeilen():
    css = _lies("style.css")
    zeile = [z for z in css.splitlines() if z.startswith(".booking-copy>strong {")][0]
    assert "-webkit-line-clamp:2" in zeile
    assert "white-space:normal" in zeile
    assert "text-overflow:ellipsis" not in zeile
    # Betragsspalte bleibt mittig: Grid-Zentrierung unverändert vorhanden
    assert ".booking-row-main { display:grid; flex:1; min-width:0; grid-template-columns:46px minmax(0,1fr) auto; gap:12px; align-items:center;" in css


# ---------------------------------------------------------------- A-226: Abstand unter details.aktion

def test_aktion_abstand_zehn_px():
    css = _lies("style.css")
    assert "details.aktion { margin-bottom:10px; }" in css
    assert "details.aktion>summary { display:inline-flex; min-height:44px;" in css
    assert "details.aktion[open]>summary { margin-bottom:10px; }" in css


# ---------------------------------------------------------------- Design-Guide §9

def test_design_guide_9():
    g = GUIDE.read_text(encoding="utf-8")
    assert "## 9. Storno-Zeilen, Titelzeile, Abstand unter Klappzeilen (1.0.7" in g
    assert "„Stornobuchung\"" in g and "Rückbuchung" in g
    assert "-webkit-line-clamp:2" in g
    assert "details.aktion { margin-bottom:10px }" in g
    assert "neutral" in g
