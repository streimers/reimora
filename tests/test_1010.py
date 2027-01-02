"""1.0.10 (Sören 02.01.2027): Turnusformulare als eigene Blöcke (A-231), Kreditrate-Vorbelegung (A-232).

Statisch geprüft (Frontend + CSS + Design-Guide) wie die übrigen UI-Tests.
"""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"
GUIDE = Path(__file__).resolve().parent.parent.parent / "DESIGN-GUIDE-1.0.0.md"


def _lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _bereich(src, start, ende):
    return src.split(start)[1].split(ende)[0]


# ---------------------------------------------------------------- A-231: Positionsblock statt .item

def test_turnus_position_baustein():
    p6 = _lies("p6.js")
    assert "function turnusPosition({ haken, titel, info, felder, zusatz, akzeptiert, pgrund })" in p6
    assert 'h("div", { class: "turnus-pos" }, kopf,' in p6
    assert 'h("label", { class: "check turnus-titel" }, haken, h("span", {}, titel))' in p6
    assert 'h("div", { class: "turnus-titel" }, h("span", {}, titel))' in p6     # Kopf ohne Positions-Haken (Kredit)
    assert 'h("div", { class: "turnus-felder" }, felder)' in p6
    assert 'h("label", { class: "check turnus-akzeptiert" }, akzeptiert, " Differenz akzeptieren (Soll = gezahlt)")' in p6
    assert 'fld("Grund (Pflicht bei Abweichung)", pgrund)' in p6


def test_keine_item_zeilen_mehr_in_den_turnusformularen():
    p6 = _lies("p6.js")
    for start, ende in (("async function viewMieteingangMonat", "async function viewWegZahlung"),
                        ("async function viewWegZahlung", "async function viewKreditrate"),
                        ("async function viewKreditrate", "async function verlaufBlock")):
        teil = _bereich(p6, start, ende)
        assert 'class: "item"' not in teil, start
        assert 'class: "voll liste"' not in teil, start
        assert 'class: "voll turnus-liste"' in teil, start
    p2 = _lies("p2.js")
    maske = _bereich(p2, "// --- Mieteingang", "// --- Ausgabe")
    assert 'class: "item"' not in maske and 'mposBox = h("div", { class: "voll turnus-liste" })' in maske
    assert "turnusPosition({" in maske and "turnusPosition({\n" not in p2.split("// --- Mieteingang")[0]


def test_mieteingang_ohne_soll_aenderung_und_ohne_zum_mietverhaeltnis():
    p6 = _lies("p6.js")
    teil = _bereich(p6, "async function viewMieteingangMonat", "async function viewWegZahlung")
    assert "Soll setzen" not in p6 and "sollFeld" not in p6 and "sollGrund" not in p6
    assert "zum Mietverhältnis" not in teil
    assert "turnusPosition({ haken, titel: `${p.art} — Soll ${euro(p.soll_cent)}" in teil


def test_weg_kredit_und_maske_nutzen_den_baustein():
    p6, p2 = _lies("p6.js"), _lies("p2.js")
    assert 'felder: [fld("Hausgeld €", hg), fld("davon Rücklage €", rl)], akzeptiert, pgrund: egrund' in p6
    assert 'h("div", { class: "voll turnus-liste" }, einheiten.map((x) => x.zeile))' in p6
    assert 'h("div", { class: "voll turnus-liste" }, positionen.map((x) => x.zeile))' in p6
    kredit = _bereich(p6, "async function viewKreditrate", "async function verlaufBlock")
    assert "turnusPosition({ haken: null," in kredit
    assert "felder: [fld(\"Zinsen €\", zins), fld(\"Tilgung €\", tilgung)]" in kredit
    assert "zusatz: h(\"div\", { class: \"turnus-info muted\" }, liveSumme)" in kredit
    assert 's.bezahlt ? null : h("div", { class: "voll" }, h("button", { type: "submit" }, "Kreditrate buchen")' in kredit
    assert "Dieser Monat ist bezahlt" in kredit
    maske = _bereich(p2, "// --- Mieteingang", "// --- Ausgabe")
    assert "turnusPosition({" in maske and 'x.p.manuell ? " (geändert)" : ""' in maske


# ---------------------------------------------------------------- A-232: Kreditrate-Vorbelegung

def test_kreditrate_vorbelegung_letzte_zahlung_und_teilzahlung():
    kredit = _bereich(_lies("p6.js"), "async function viewKreditrate", "async function verlaufBlock")
    assert "const schonGezahlt = s.gezahlt_zins_cent + s.gezahlt_tilgung_cent;" in kredit
    # offener Monat: Aufteilung der letzten Zahlung (Sören 02.01.2027)
    assert "? Math.max(s.vorbelegung.zins_cent - s.gezahlt_zins_cent, 0)\n      : s.vorbelegung.zins_cent;" in kredit
    assert "? Math.max(s.offen_cent - vorZins, 0)\n      : s.vorbelegung.tilgung_cent;" in kredit
    assert "value: centEingabe(vorZins)" in kredit and "value: centEingabe(vorTilgung)" in kredit


# ---------------------------------------------------------------- CSS / Guide

def test_turnus_css():
    css = _lies("style.css")
    assert ".turnus-liste { display:flex; flex-direction:column; gap:10px; }" in css
    assert ".turnus-pos { display:flex; flex-direction:column; gap:8px;" in css
    assert ".turnus-pos .turnus-titel { display:flex; align-items:flex-start;" in css
    assert ".turnus-pos .turnus-titel input { flex:0 0 auto; width:20px; height:20px; min-height:0;" in css
    assert ".turnus-pos label.turnus-akzeptiert { min-height:44px; }" in css
    assert ".turnus-felder { display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:10px; min-width:0; }" in css
    # .item bleibt unverändert (Listen-Einträge)
    assert ".item { display:grid; grid-template-columns:1fr auto;" in css


def test_design_guide_abschnitt():
    g = GUIDE.read_text(encoding="utf-8")
    assert "## 11. Turnusformulare als eigene Blöcke (1.0.10" in g
