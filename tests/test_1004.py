"""1.0.4 (A-219): Optik — Monatsvorgang-Betrag einmal, Bearbeiten zu, eintragZeile() einheitlich.

Frontend statisch geprüft (wie test_1000_*): Helpersignatur, Aufrufer, CSS-Regeln, Texte.
"""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- 1. Betrag nur in der Betragsspalte


def test_monatsvorgang_kleinzeile_ohne_betrag():
    p6 = lies("p6.js")
    for titel, ausdruck in (("Mieteingang", "unter: monatsName(m.periode),"), ("WEG-Zahlung", "unter: monatsName(w.periode),"),
                            ("Kreditrate", "unter: monatsName(d.periode),")):
        zeile = next(z for z in p6.splitlines() if f"titel: `{titel}" in z)
        assert ausdruck in zeile, zeile        # Kleinzeile = nur der Monat, kein Betrag/„offen“
        assert "offen" not in zeile and "euro(" not in zeile, zeile
    # Betragsspalte zeigt den Betrag weiterhin (und „offen“ als Status)
    assert 'x.betrag), h("small", {}, "offen")' in p6


# ---------------------------------------------------------------- 2. Bearbeiten zugeklappt


def test_mv_bearbeiten_zu():
    p4 = lies("p4.js")
    assert '(bearb = bearbeitenKlapp("Bearbeiten", aform), bearb)' in p4
    assert 'bearb = bearbeitenKlapp("Bearbeiten", aform), bearb.setAttribute("open"' not in p4
    # „Fällig am“ öffnet die Klappzeile weiterhin gezielt
    assert 'onclick: () => { bearb.setAttribute("open", ""); ftag.focus(); }' in p4


# ---------------------------------------------------------------- 3. eintragZeile() und Aufrufer


def test_eintrag_zeile_helper():
    app = lies("app.js")
    assert "function eintragZeile({ titel, label, details, aktionen, status, extra, id, klasse }) {" in app
    assert 'h("div", { class: "t" }, titel, lab ? h("div", { class: "t-label" }, lab) : null)' in app
    assert 'h("div", { class: "b" }, status || null, h("div", { class: "item-aktionen" }, aktionen))' in app
    assert 'label : (label.nodeType || Array.isArray(label))' in app or "(label.nodeType || Array.isArray(label))" in app


def test_aufrufer_nutzen_eintrag_zeile():
    p4, p5, p6, p2, p3 = lies("p4.js"), lies("p5.js"), lies("p6.js"), lies("p2.js"), lies("p3.js")
    # Darlehen: Titel = Bezeichnung, Bank als Label darunter (nicht mehr inline im Titel)
    assert 'el = eintragZeile({ id: "darlehen-" + d.id, titel: d.bezeichnung, label: d.bank || null,' in p4
    assert 'd.bank && h("span", { class: "tag" }, d.bank)' not in p4
    # Vertrag: Titel = Bezeichnung, Art als Label darunter (nicht davor)
    assert 'el = eintragZeile({ id: "vertrag-" + v.id, titel: v.bezeichnung, label: v.art,' in p5
    assert '[h("span", { class: "tag" }, v.art), v.bezeichnung]' not in p5
    # Weitere gleichartige Bereiche umgestellt
    assert 'el = eintragZeile({ id: "ereignis-" + e.id, titel: e.titel || "", label: e.art,' in p5
    assert "el = eintragZeile({ titel: `${s.zaehler}" in p5      # Zählerstand
    assert "el = eintragZeile({ titel: `${z.bezeichnung}" in p5  # Zähler
    assert "el = eintragZeile({ id: \"ereignis-\" + e.id, titel: e.titel || \"\", label: e.art," in p6
    assert "el = eintragZeile({ titel: `${e.bezeichnung}" in p6  # WEG-Einheit
    assert "const personZeile = (p) => eintragZeile({ titel:" in p4
    assert "const neuZeile = (np, i) => eintragZeile({ titel: np.anzeige, label: np.rolle," in p4
    assert 'el = eintragZeile({ klasse: "eintrag", titel: e.text,' in p2
    assert "el = eintragZeile({ titel: e.text," in p3
    # Anhänge und Notiz-Zeilen bleiben erhalten
    assert 'extra: e.anhaenge.length ? h("div", { class: "anhaenge" }' in p2
    assert 'details: h("span", { class: "muted" }, "wird mit Speichern angelegt")' in p4
    assert 'e.verwendet ? h("span", { class: "muted" }, "in Benutzung")' in p3
    # Aktionen stehen als item-aktionen-Gruppe untereinander
    for quelle in (p2, p3, p4, p5, p6):
        assert "aktionen: [" in quelle


def test_css_item_aktionen():
    css = lies("style.css")
    assert ".item .t-label { margin-top:4px; display:flex; flex-wrap:wrap; align-items:center; gap:4px; }" in css
    assert ".item-aktionen { display:flex; flex-direction:column; align-items:stretch; gap:6px; margin-top:6px; }" in css
    assert ".item .item-aktionen button { margin-top:0; min-height:44px;" in css
    assert ".item .b button { margin-top:2px; }" in css      # andere Zeilen unverändert
