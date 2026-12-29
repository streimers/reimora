"""1.0.0 WP10 (Sören 27.12.2026): Leertext überall „Keine." — keine alten Varianten mehr."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"
JS = sorted(STATIC.glob("*.js"))

# Alte Leertexte, die ersetzt wurden (Liste aus BAUPLAN 1.0.0 §WP10)
ALTE_TEXTE = [
    "Keine Mietverhältnisse.", "Keine Objekte.", "Keine Kontakte.", "Keine Handwerker.",
    "Keine WEG-Einträge.", "Noch keine Soll-Zeilen.", "Noch keine Einträge.", "Noch keine Zählerstände.",
    "Keine Zähler. Die", "Keine Verträge. Die", "Keine Darlehen. Je", "Noch keine Einheiten.",
    "Noch keine Ereignisse.", "Keine offenen Monate.", "Keine offenen Tickets.",
    "Keine Frist überfällig", "Keine Buchungen.", "Nichts gefunden.",
    "Zurzeit läuft kein Mietverhältnis.",
    # „Noch kein Mietverhältnis angelegt — unter Daten → Mietverhältnisse anlegen." bleibt als
    # eigener Bedienhilfe-Absatz unter dem Leertext „Keine." (Luna-Befund WP10).
    "Noch keine Exporte.", "Noch keine DB-Abzüge.", "Keine Historie.", "Keine Tickets.",
]


def test_keine_alten_leertexte_mehr():
    for f in JS:
        text = f.read_text(encoding="utf-8")
        for alt in ALTE_TEXTE:
            assert alt not in text, f"{f.name}: alter Leertext {alt!r}"


def test_leertext_ist_keine():
    treffer = 0
    for f in JS:
        treffer += len(re.findall(r'class: "muted(?: pad)?" }, "Keine\."', f.read_text(encoding="utf-8")))
    # 1.0.8 (A-228): Dashboard-Leertexte sind konkret („Keine kritischen Tickets.", „Nichts zu erledigen."),
    # das generische „Keine." bleibt auf den ungefilterten Seiten (7 Stellen)
    assert treffer >= 7, treffer
    assert 'const leerText = () => h("p", { class: "muted" }, "Keine.");' in (STATIC / "p4.js").read_text(encoding="utf-8")


def test_filterliste_ohne_alte_leertexte():
    for name in ("p4.js", "p6.js"):
        text = (STATIC / name).read_text(encoding="utf-8")
        assert "Keine Mietverhältnisse." not in text and "Keine Objekte." not in text
        assert "Keine Kontakte." not in text and "Keine WEG-Einträge." not in text
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "Keine Buchungen." not in app


def test_leere_historie_sichtbar_keine():
    p6 = (STATIC / "p6.js").read_text(encoding="utf-8")
    block = p6.split("async function verlaufBlock(")[1].split("\n}")[0]
    assert 'if (!eintraege.length) return h("section", {}, h("h2", {}, titel), h("p", { class: "muted" }, "Keine."));' in block
    assert 'if (fehler) return h("section", {}, h("h2", {}, titel), h("p", { class: "muted" }, "Historie konnte nicht geladen werden."));' in block
    assert "return null" not in block


def test_formular_hinweise_bleiben():
    """Echte Hinweistexte (Auswahl-Platzhalter) sind keine Leertexte und bleiben."""
    text = "\n".join(f.read_text(encoding="utf-8") for f in JS)
    for bleibt in ("– kein Verwalter –", "keine Datei gewählt", "– Kategorie –", "– Kontakt wählen –"):
        assert bleibt in text, bleibt
