"""1.0.2 (Sören 28.12.2026): „Keine.“ nur ohne Einträge, Dashboard-Tickets, Filterbreite.

Statisch geprüft wie test_0145/test_0146 (kein DOM-Test-Setup): Dashboard-Ticketblock nutzt
alle vier Frist-Eimer und den Aufklapper „alle anzeigen (N)“, die Überschrift trägt keine Zahl,
„Keine.“ steht nicht zusätzlich über der künftige-Mieter-Liste, und die Filterzeile der
Daten-Listen ist von der mobilen `.row`-Einzugsregel ausgenommen.
"""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_dashboard_tickets_alle_eimer_und_aufklapper():
    app = lies("app.js")
    block = app.split("function ticketBlock(f) {")[1].split("// ---------------------------------------------------------------- Dashboard")[0]
    for token in ("f.ueberfaellig", "f.bald", "f.spaeter", "f.ohne_frist"):
        assert token in block, token
    assert "alle offenen Tickets (" not in block
    assert 'class: "sek todos-mehr"' in block
    assert "alle anzeigen (${offen.length})" in block and "weniger anzeigen" in block
    assert 'aria-expanded' in block
    assert "SICHTBAR = 3" in block and "el.hidden = true" in block
    assert '"Keine kritischen Tickets."' in block   # 1.0.8 (A-228): Dashboard-Leertext konkret
    # Dashboard-Überschrift ohne Zählwert
    dash = app.split("async function viewDashboard()")[1].split("// ---------------------------------------------------------------- Auswertungen")[0]
    assert 'h("h2", {}, "Tickets")' in dash
    assert "u.vorgaenge.offen_gesamt" not in dash and "offen)`" not in dash


def test_dashboard_mieter_kein_keine_bei_kuenftig():
    app = lies("app.js")
    dash = app.split("async function viewDashboard()")[1].split("// ---------------------------------------------------------------- Auswertungen")[0]
    mieter = dash.split('h("h2", {}, "Aktuelle Mieter")')[1].split('h("h2", {}, "Tickets")')[0]
    # künftig-Zweig ist eine reine Liste, „Keine.“ steht nur im letzten (leeren) Zweig
    assert mieter.count('"Keine."') == 1
    assert 'kuenftig.length ? h("div", { class: "liste" }' in mieter


def test_filterbreite_volle_listenbreite():
    app = lies("app.js")
    assert 'h("div", { class: "row filter-suche" }, q)' in app
    assert 'class: "row filter-suche" }, mehrfachFeld(' in lies("p4.js")
    css = lies("style.css")
    assert ".row:not(.ticket-search):not(.search-form):not(.booking-form-row):not(.admin-row):not(.filter-suche)" in css
