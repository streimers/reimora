"""1.0.5 (A-220/A-221/A-222): „Zu bestätigen“ am Kredit raus, gesperrte Felder sichtbar, kurze Hinweistexte."""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"


def _lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_darlehen_kein_zu_bestaetigen_link():
    """A-221: der Finanzierungsbereich am Objekt zeigt kein Label/Link „Zu bestätigen“ mehr."""
    p4 = _lies("p4.js")
    start = p4.index("const zeile = (d) => {")
    ende = p4.index("return el;", start)
    block = p4[start:ende]
    assert "#/kreditrate/" not in block
    assert "Zu bestätigen" not in block
    assert "status:" not in block
    # der Kreditraten-Eintrag selbst bleibt verlinkt (Dashboard/Buchungen/Validierung)
    assert "#/kreditrate/" in _lies("p6.js")


def test_gesperrte_felder_css_regel():
    """A-222: disabled-Felder sind sichtbar gesperrt (blasser), Knöpfe wie bisher."""
    css = _lies("style.css")
    assert "input:disabled,select:disabled,textarea:disabled { opacity:.55; cursor:not-allowed;" in css   # 1.0.6: + border-style:dashed
    assert "button:disabled { opacity:.5; cursor:not-allowed; }" in css
    # keine Strich-Variante
    assert "disabled" not in css.split("textarea:disabled")[1].split("\n")[0]


def test_buchung_hinweistexte_kurz():
    """A-220/A-222: kurze Hinweistexte statt des langen Textes; normaler Fall ohne Hinweis."""
    js = _lies("app.js")
    assert "Einige Felder gesperrt — für Änderungen den Eintrag stornieren und neu bestätigen." in js
    assert "Betrag gesperrt — Storno-Buchungen bleiben unverändert." in js
    assert "Vorgangsbuchung (Mieteingang/WEG-Zahlung): bezahlt" not in js
    assert "Richtung nur über Storno; den Betrag änderst du" not in js
    assert "gesperrtHinweis ? h(\"p\", { class: \"muted\" }, gesperrtHinweis) : null" in js
    # Storno zuerst: auch eine stornierte Turnusbuchung (vorgangsbuchung=1) bekommt den Storno-Text.
    # Geprüft wird der konkrete Ausdruck (kein JS-Test-Harness für Browser-Code in der Suite).
    assert ('const gesperrtHinweis = (z.storno_von_id || z.storniert_durch_id)\n'
            '      ? "Betrag gesperrt — Storno-Buchungen bleiben unverändert."\n'
            '      : z.vorgangsbuchung\n'
            '      ? "Einige Felder gesperrt — für Änderungen den Eintrag stornieren und neu bestätigen." : null;') in js
    # Sperren selbst unverändert (Turnusbuchung: bezahlt, Datum Zahlung, Kategorie)
    assert "if (z.vorgangsbuchung) { eBez.disabled = true; eDz.disabled = true; eKat.disabled = true; }" in js


def test_design_guide_gesperrte_felder():
    guide = (Path(__file__).resolve().parent.parent.parent / "DESIGN-GUIDE-1.0.0.md").read_text(encoding="utf-8")
    assert "## 8. Formularfelder — gesperrte Felder (1.0.5" in guide
    assert "opacity:.55" in guide and "border-style:dashed" in guide
    assert "gestrichelter Rand" in guide
    assert "reine Info, nie ein Link" in guide
