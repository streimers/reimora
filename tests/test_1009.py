"""1.0.9 (Sören 29.12.2026): Tag-Reihen umbrechend (A-229), Ticket-Kontakt eigene Zeile (A-230).

Statisch geprüft (Frontend + Design-Guide) wie die übrigen UI-Tests."""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"
GUIDE = Path(__file__).resolve().parent.parent.parent / "DESIGN-GUIDE-1.0.0.md"


def _lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- A-229: Tag-Reihe Buchungen

def test_buchung_tags_in_eigener_reihe():
    app = _lies("app.js")
    # Wrapper um die Tags; die Tag-Ausdrücke selbst bleiben unverändert
    assert 'h("span", { class: "tag-reihe" }, h("span", { class: "tag " + statusClass }, status)' in app
    assert 'z.vorgangsbuchung ? h("span", { class: "tag blau" }, "Turnus") : null' in app
    assert 'z.weg_topf ? h("span", { class: "tag weg" }, "WEG-Topf") : null' in app
    assert 'z.richtung === "Einnahme" && z.kategorie_steuerrelevant === 0 ? h("span", { class: "tag gelb" }, "nicht steuerrelevant") : null)),' in app
    # Die Tags liegen nicht mehr direkt in der Flex-Spalte .booking-copy
    assert 'h("small", {}, metadata), h("span", { class: "tag " + statusClass }, status)' not in app
    assert 'h("small", {}, metadata),\n        // 1.0.9 (A-229)' in app


def test_tag_reihe_css_umbruch():
    css = _lies("style.css")
    assert ".booking-copy .tag-reihe { display:flex; flex-wrap:wrap; align-items:center; gap:4px; max-width:100%; min-width:0; }" in css
    # Tag-Größen unverändert
    assert ".booking-copy .tag { margin:0; }" in css
    assert ".tag { display:inline-block; font-size:12px; padding:4px 8px;" in css


# ---------------------------------------------------------------- A-230: Ticket-Kontakt eigene Zeile

def test_ticket_kontakt_eigene_zeile():
    p2 = _lies("p2.js")
    # Kontakt direkt in .ticket-main, zwischen Titel und Tag-Reihe
    assert 'v.kontakt ? h("span", { class: "muted ticket-kontakt" }, v.kontakt) : null,' in p2
    assert 'v.kontakt ? h("span", { class: "muted" }, v.kontakt) : h("span", { class: "muted" }, "ohne Kontakt"))' not in p2
    kopie = p2[p2.index("function ticketZeile"):p2.index("function ticketForm")]
    assert kopie.index('class: "muted ticket-kontakt"') < kopie.index('class: "ticket-meta"')
    assert '"ohne Kontakt"' not in kopie
    # Tag-Reihe selbst umbricht weiter über .ticket-meta (flex-wrap)
    css = _lies("style.css")
    assert ".ticket-meta { display:flex; flex-wrap:wrap; align-items:center; gap:4px; min-width:0; }" in css
    # Detailseite behält den Platzhalter
    assert '["Kontakt", v.kontakt_id ? h("a", { href: "#/kontakt/" + v.kontakt_id }, v.kontakt) : "ohne Kontakt"]' in p2


# ---------------------------------------------------------------- Design-Guide §10

def test_design_guide_10():
    g = GUIDE.read_text(encoding="utf-8")
    assert "## 10. Tag-Reihen und Ticket-Kontakt (1.0.9" in g
    assert "flex-wrap:wrap" in g
    assert "ticket-kontakt" in g
    assert "Ohne Kontakt" in g
