"""0.13.0-Fix 4 (Sören 25.12., Abnahme): Buchungsfilter einheitlich.

Beobachtet: Die neuen Dropdowns in der Buchungsliste verhalten sich nicht gleich — Jahr/Richtung/
WEG-Topf waren noch native <select> (OS-Menü, 16-px-Schrift), Kategorie/Steuerart/Status sind
eigene Klapp-Felder (15 px) mit „alle …“ im Panel; dort war „alle …“ unter die Scrollkante
gerutscht. Außerdem sollten die zwei Datumfenster nach rechts, damit der WEG-Topf mehr Platz hat.

Statisch geprüft (Frontend/CSS, wie die übrigen UI-Tests)."""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_einfachfeld_und_klapp_look_fuer_alle_filter_dropdowns():
    app = lies("app.js")
    assert "function einfachFeld(" in app
    buchungen = app.split("async function viewBuchungen(")[1]
    # Sören 26.12.2026: Jahr, Richtung und WEG sind wie Kategorie/Steuerart/Status Mehrfachfelder
    # (gleiches Bedienmuster, Leerzustand „alle …“)
    assert 'const jahrFeld = mehrfachFeld("alle Jahre",' in buchungen
    assert 'const richtungFeld = mehrfachFeld("alle Richtungen",' in buchungen
    assert 'const topfFeld = mehrfachFeld("alle WEG-Relevanz", WEG_WERTE, wegSet, go, "WEG keine Relevanz");' in buchungen
    # kein natives select mehr in der Filterleiste
    kopf = buchungen.split("const filterControls = h(\"div\", { class: \"booking-filters\" },")[1].split(");")[0]
    assert "h(\"select\"" not in kopf
    # „alle …“ steht unten im Panel, in beiden Feldtypen
    assert 'class: "sek mselect-alles"' in app
    assert 'class: "sek mselect-alles" + (wert === "" ? " aktiv" : "")' in app


def test_alle_bleibt_unten_sichtbar_und_schrift_gleich():
    css = lies("style.css")
    # „alle …“ sticky am unteren Panelrand (nicht mehr hinter der Scrollkante)
    assert ".mselect-alles { position:sticky; bottom:0;" in css
    # Schriftgrößen im Filter einheitlich (Feld, Option, Panel)
    assert ".mselect { width:100%; height:44px; min-height:44px; padding:0 12px;" in css
    assert "font-size:15px; font-weight:400; text-align:left;" in css
    assert ".mselect-option.aktiv {" in css
    assert "border:0; border-radius:8px; background:transparent;" in css


def test_weg_topf_breit_und_datum_rechts():
    app = lies("app.js")
    assert 'jahrFeld.classList.add("filter-jahr");' in app
    assert 'topfFeld.classList.add("filter-topf");' in app
    # 0.13.1 (Q-12): von/bis mit sichtbarer Beschriftung als Label-Felder
    assert 'fld("von", h("input", { type: "date", class: "filter-datum", value: fVon' in app
    assert 'fld("bis", h("input", { type: "date", class: "filter-datum", value: fBis' in app
    # zwei Flex-Zeilen statt eines umbrechenden Rasters: Zeile 1 fünf Filter, Zeile 2 WEG-Topf + von/bis
    assert 'h("div", { class: "filter-zeile" }, jahrFeld, richtungFeld,' in app
    assert 'h("div", { class: "filter-zeile" }, topfFeld, vonFeld, bisFeld)' in app
    css = lies("style.css")
    assert ".filter-zeile > .filter-topf { flex:0 1 220px; max-width:220px; }" in css      # Sören 26.12.: nicht so breit
    assert ".filter-zeile > label.filter-von { margin-left: auto; }" in css                 # Datum rechts außen
    assert "flex-direction: row; align-items: center; gap: 5px" in css                        # von/bis einzeilig (44 px)
    assert ".filter-zeile > .filter-datum { flex:0 0 138px; width:138px; font-size:15px; }" in css
    assert ".filter-zeile > .filter-jahr { flex:0 0 120px; }" in css                       # „alle Jahre“ passt hinein
    # schmal: zweispaltig umgebrochen, WEG-Topf volle Breite
    assert "@media(max-width:1180px)" in css
    assert ".filter-zeile > .filter-topf { flex:1 1 100%; }" in css
