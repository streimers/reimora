"""0.13.3 (Sören 26.12.2026): Ticket-Statusfilter „alle Status“ zeigt alle Tickets; Kategorie-Filter der
Tickets-API nutzt die Werteliste (v.kategorie gibt es seit 0.11 nicht mehr)."""
from datetime import date
from pathlib import Path

import pytest

from app import vorgaenge as v

H = date(2026, 12, 21)
STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_ticketliste_ohne_statusfilter_laedt_alle():
    p2 = lies("p2.js")
    view = p2.split("async function viewTickets()")[1].split("// Eintrag bearbeiten")[0]
    # kein offen=true mehr in der Ticketliste: leerer Statusfilter = alle Tickets (wie Buchungen)
    assert "offen=true" not in view
    assert "OFFENE_STATUS" not in view
    assert 'h("h2", {}, "Alle Tickets")' not in view
    assert 'h("h2", {}, "Suche"), zaehler' in view
    assert 'h("form", { class: "row ticket-search"' in view
    assert '"Suche läuft' not in view
    # weiterhin vorhanden: Status-, Kategorie-, Tag- und Kontaktfilter
    assert 'mehrfachFeld("alle Status",' in view
    assert 'mehrfachFeld("alle Kategorien",' in view
    assert 'mehrfachFeld("alle Tags",' in view
    assert 'einfachFeld("alle Kontakte",' in view


def test_dashboard_tickets_aufklapper_statt_statuslink():
    # 1.0.8 (Sören 29.12.2026, A-227): nur kritische Tickets; die vier Eimer bleiben Quelle/Aufklapper
    app = lies("app.js")
    block = app.split("function ticketBlock(f)")[1].split("// ---------------------------------------------------------------- Dashboard")[0]
    assert "alle offenen Tickets" not in block
    assert "f.spaeter" in block and "f.ohne_frist" in block
    assert "alle anzeigen (${offen.length})" in block


def test_weg_filter_beschriftung():
    app = lies("app.js")
    assert 'mehrfachFeld("alle WEG-Relevanz", WEG_WERTE, wegSet, go)' in app
    # alle drei Optionen angehakt → Ersatztext statt Aufzählung; „alle“-Knopf trägt denselben Text
    # 0.14.1 (Sören 26.12.): alleLabel = Feldlabel „alle WEG-Relevanz“ (vorher „WEG keine Relevanz“)
    assert "gesetzt.size === werte.length ? alleLabel" in app
    assert '}, alleLabel));' in app


def test_sw_cache_v35():
    assert 'const SHELL = "reimora-shell-v59";' in lies("sw.js")   # 0.14.12: v46 → v47


def test_kategorie_filter_ueber_werteliste(conn):
    a = v.anlegen(conn, {"titel": "Wasserschaden", "kategorie": "Schaden"}, heute=H)
    b = v.anlegen(conn, {"titel": "Wirtschaftsplan", "kategorie": "WEG"}, heute=H)
    assert v.detail(conn, a["id"], H)["kategorie"] == "Schaden"
    assert [x["id"] for x in v.liste(conn, kategorie="Schaden", heute=H)] == [a["id"]]
    assert [x["id"] for x in v.liste(conn, kategorie="WEG", heute=H)] == [b["id"]]
    assert v.liste(conn, kategorie="Quatsch", heute=H) == []
    # Kombination mit Statusfilter (erledigt) und ohne
    v.aendern(conn, a["id"], {"status": "erledigt"}, heute=H)
    assert [x["id"] for x in v.liste(conn, status="erledigt", kategorie="Schaden", heute=H)] == [a["id"]]
    assert [x["id"] for x in v.liste(conn, kategorie="Schaden", heute=H)] == [a["id"]]


def test_api_vorgaenge_kategorie_filter(data_dir):
    from fastapi.testclient import TestClient

    from app import auth
    from app.main import app

    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as c:
        assert c.post("/api/login", json={"passwort": "test-passwort-123"}).status_code == 200
        r = c.post("/api/vorgaenge", json={"titel": "Wasserschaden", "kategorie": "Schaden"})
        assert r.status_code == 200, r.text
        vid = r.json()["id"]
        c.post("/api/vorgaenge", json={"titel": "Wirtschaftsplan", "kategorie": "WEG"})
        r = c.get("/api/vorgaenge", params={"kategorie": "Schaden"})
        assert r.status_code == 200, r.text
        assert [x["id"] for x in r.json()] == [vid]
        r = c.get("/api/vorgaenge", params={"offen": "true", "kategorie": "WEG"})
        assert r.status_code == 200 and len(r.json()) == 1 and r.json()[0]["kategorie"] == "WEG"
