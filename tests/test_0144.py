"""0.14.4 (Sören 26.12.2026): Status beim Ticket-Anlegen wählbar (vorbelegt „neu“), Anhänge des
Eintrags im „Eintrag ändern“ sichtbar und löschbar, Ticket-Bearbeiten listet nur lose Anhänge,
Dateifelder einheitlich „Dateien/Fotos hinzufügen“.
Statische Prüfung (Frontend) + API-Prüfung (multipart status)."""
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PW = "test-passwort-123"
STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


@pytest.fixture
def c(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        assert cl.post("/api/login", json={"passwort": PW}).status_code == 200
        yield cl


def test_status_im_neuen_ticket_vorbelegt_neu_und_waehlbar():
    p2 = lies("p2.js")
    f = p2.split("function ticketForm(")[1].split("async function viewTickets")[0]
    assert 'const status = h("select", { name: "status" }, opts(o.status, "neu"));' in f
    assert 'fd.append("status", status.value);' in f
    assert 'fld("Kategorie", kat), fld("Status", status),' in f


def test_status_beim_anlegen_api():
    # multipart-Formular mit Status (wie die App): „wartet auf Antwort“ landet direkt so im Ticket
    import io as _io
    from fastapi.testclient import TestClient
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        assert cl.post("/api/login", json={"passwort": PW}).status_code == 200
        r = cl.post("/api/vorgaenge", files={"datei": ("foto.jpg", _io.BytesIO(b"\xff\xd8\xff\xe0" + b"\x00" * 64))},
                    data={"titel": "Wasser im Bad", "status": "wartet auf Antwort"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "wartet auf Antwort"
        # ohne Status bleibt es „neu“
        r2 = cl.post("/api/vorgaenge", json={"titel": "Ohne Status"})
        assert r2.status_code == 200 and r2.json()["status"] == "neu"
        # unbekannter Status wird abgewiesen
        assert cl.post("/api/vorgaenge", json={"titel": "X", "status": "weg"}).status_code == 422


def test_anhang_im_eintrag_aendern_loeschbar():
    p2 = lies("p2.js")
    f = p2.split("function eintragBearbeiten(")[1].split("async function viewTicket")[0]
    assert 'const anhangListe = h("div", { class: "anhaenge" });' in f
    # vorhandene Anhänge des Eintrags mit Löschfunktion (anhangEl → Bestätigung mit Pflicht-Grund)
    assert "anhangEl(a, () => { e.anhaenge = (e.anhaenge || []).filter((x) => x.id !== a.id); zeigeAnhaenge(); })" in f
    assert "zeigeAnhaenge();" in f and "\n    anhangListe,\n" in f
    # Liste baut sich lokal neu auf statt die Seite neu zu laden (offene Eingaben bleiben stehen)
    assert "viewTicket(id)" not in f


def test_ticket_bearbeiten_nur_lose_anhaenge():
    p2 = lies("p2.js")
    b = p2.split("async function viewTicket(")[1].split("function viewBuchungNeu")[0]
    z = b.split("const zeigeAnhaenge = () => {")[1].split("zeigeAnhaenge();")[0]
    assert "lose.map((a) => anhangEl(a," in z
    assert "v.eintraege.flatMap" not in z and "anhangEl(a)," not in z
    # kein eigener Dialog mehr ohne Grund: Löschen geht über anhangEl (Pflicht-Grund)
    assert "Anhang im Bearbeiten entfernt" not in b
    assert "bestaetigen(`„${a.dateiname}“ löschen?`" not in b


def test_dateifelder_einheitlich_beschriftet():
    p2 = lies("p2.js")
    assert p2.count('"Dateien/Fotos hinzufügen"') == 4
    assert '"Dateien/Fotos wählen"' not in p2
    assert '"Anhang hinzufügen"' not in p2
