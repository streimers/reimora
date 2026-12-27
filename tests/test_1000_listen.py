"""1.0.0 WP2 (Sören 27.12.2026): Globale Listen-Regel — ein Kopf pro Liste
(h2 „Suche“ + Zähler), Titel „Suche“ an filterListe, title-action min-width 230 px."""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_tickets_ein_kopf():
    p2 = lies("p2.js")
    view = p2.split("async function viewTickets()")[1].split("// Eintrag bearbeiten")[0]
    assert '"Alle Tickets"' not in view
    assert '"Keine Tickets."' not in view
    assert 'h("div", { class: "listHead" }, h("h2", {}, "Suche"), zaehler)' in view
    assert "listeBox" in view
    assert '"Suche läuft' not in p2


def test_filterliste_aufrufe_mit_titel_suche():
    for name, erwartet in (("p4.js", 3), ("p6.js", 1)):   # 1.0.0 (WP6): Handwerker-Liste entfällt
        text = lies(name)
        assert text.count("filterListe(") == erwartet, (name, text.count("filterListe("))
        assert text.count('undefined, "Suche")') == erwartet, name


def test_filterliste_signatur_und_leertext():
    app = lies("app.js")
    assert "function filterListe(daten, zeile, suchtext, leer = null, vorbelegt, titel = null)" in app
    assert 'leer || "Keine."' in app


def test_title_action_min_breite():
    css = lies("style.css")
    regel = [z for z in css.split("\n") if z.startswith(".title-action {")][0]
    assert "min-width:230px;" in regel
