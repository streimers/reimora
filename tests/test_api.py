import io
import re

import pytest
from fastapi.testclient import TestClient

PW = "test-passwort-123"


@pytest.fixture
def client(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as c:
        yield c


@pytest.fixture
def login(client):
    r = client.post("/api/login", json={"passwort": PW})
    assert r.status_code == 200
    return client


PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def test_health_ohne_login_nur_status(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok", "version": "0.14.12"}


def test_api_braucht_login(client):
    for path in ("/api/zahlungen", "/api/uebersicht", "/api/admin/dump", "/api/anhaenge/1", "/api/suche?q=a", "/api/objekte",
                 "/api/exporte", "/api/auswertung/2026"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/zahlungen", json={}).status_code == 401
    assert client.post("/api/exporte/finanz").status_code == 401


def test_pwa_ausgeliefert(client):
    r = client.get("/")
    assert r.status_code == 200 and "Reimora" in r.text
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert client.get("/manifest.webmanifest").status_code == 200
    assert client.get("/sw.js").status_code == 200


def test_login_cookie_flags_logout(client):
    assert client.post("/api/login", json={"passwort": "falsch"}).status_code == 401
    r = client.post("/api/login", json={"passwort": PW})
    c = r.headers["set-cookie"].lower()
    assert "httponly" in c and "samesite=lax" in c and "secure" not in c
    assert client.get("/api/uebersicht").status_code == 200
    assert client.post("/api/logout").status_code == 200
    assert client.get("/api/uebersicht").status_code == 401           # Session serverseitig gelöscht


def test_cookie_secure_hinter_https_proxy(client):
    r = client.post("/api/login", json={"passwort": PW}, headers={"X-Forwarded-Proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()


def test_rate_limit(client):
    for _ in range(5):
        assert client.post("/api/login", json={"passwort": "x"}).status_code == 401
    assert client.post("/api/login", json={"passwort": "x"}).status_code == 429
    assert client.post("/api/login", json={"passwort": PW}).status_code == 429   # auch richtiges Passwort gesperrt


def test_fremder_origin_abgelehnt(login):
    r = login.post("/api/zahlungen", json={"verwendung": "x", "betrag": "1"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_start_verweigert_ohne_passwort(data_dir, monkeypatch):
    import asyncio
    monkeypatch.setenv("REIMORA_ACCESS_PASSWORD", "")
    from app.main import app, lifespan

    async def go():
        async with lifespan(app):
            pass
    with pytest.raises(SystemExit):
        asyncio.run(go())
    monkeypatch.setenv("REIMORA_ACCESS_PASSWORD", "kurz")        # zu kurz
    with pytest.raises(SystemExit):
        asyncio.run(go())


def test_session_ablauf(login, data_dir):
    from app import db
    c = db.connect()
    c.execute("UPDATE session SET laeuft_ab='2000-01-01T00:00:00Z'")
    c.close()
    assert login.get("/api/uebersicht").status_code == 401


def test_session_gleitend(login):
    from app import db
    c = db.connect()
    c.execute("UPDATE session SET zuletzt='2000-01-01T00:00:00Z', laeuft_ab='2100-01-01T00:00:00Z'")
    assert login.get("/api/uebersicht").status_code == 200
    z, l = c.execute("SELECT zuletzt, laeuft_ab FROM session").fetchone()
    assert z > "2020" and l < "2100"          # verlängert ab jetzt (90 Tage)
    c.close()


def test_buchung_ausblenden_storno_ueber_api(login):
    b = login.post("/api/zahlungen", json={"verwendung": "Schlüsseldienst", "betrag": "89,90", "datum_zahlung": "2026-12-01",
                                           "steuerart": "Sofort"}).json()
    assert b["betrag_cent"] == 8990
    assert login.get("/api/auswertung/2026").json()["sofort_cent"] == 8990
    assert login.post(f"/api/zahlungen/{b['id']}/ausblenden", json={}).status_code == 422
    assert login.post(f"/api/zahlungen/{b['id']}/ausblenden", json={"grund": "Test"}).status_code == 200
    assert login.get("/api/auswertung/2026").json()["sofort_cent"] == 0
    assert login.get("/api/zahlungen/99999").status_code == 404
    d = login.get(f"/api/zahlungen/{b['id']}").json()
    assert [v["aktion"] for v in d["verlauf"]] == ["ausgeblendet", "angelegt"]   # 0.13.1 (L-08): neueste zuerst


def test_suche_api(login):
    login.post("/api/zahlungen", json={"verwendung": "Hausgeld Dezember", "betrag": "299", "empfaenger": "WEG Konto"})
    assert login.get("/api/suche?q=hausg").json()[0]["typ"] == "zahlung"
    assert login.get('/api/suche?q=%22%20OR%20*').status_code == 200      # FTS-Syntax wird neutralisiert
    assert login.get("/api/suche?q=").json() == []


def test_export_download_traversal(login):
    assert login.get("/api/exporte/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert login.get("/api/exporte/nope.xlsx").status_code == 404


def test_stammdaten_und_mietverhaeltnis(login):
    o = login.post("/api/objekte", json={"bezeichnung": "Whg 20", "einheit": "WE 20"}).json()
    k = login.post("/api/kontakte", json={"name": "Max Mieter", "rolle": "Mieter"}).json()
    r = login.post("/api/mietverhaeltnisse", json={"objekt_id": o["id"], "mieter_kontakt_id": k["id"], "beginn": "2026-11-01",
                                                   "grundmiete": "1200,00", "stellplatz": "50", "kueche": "75", "nebenkosten_vz": "180"})
    assert r.status_code == 200 and r.json()["sollstellungen"]["neu"] > 0
    z = login.post("/api/zahlungen", json={"verwendung": "Miete Nov", "betrag": "1505,00", "richtung": "Einnahme",
                                           "datum_zahlung": "2026-11-03"}).json()
    assert z["zuordnung"]["zugeordnet"] is True
    a = login.get(f"/api/mietverhaeltnisse/{r.json()['id']}/abgleich?stand=2026-11-30").json()
    assert a["rueckstand_cent"] == 0 and a["ist_cent"] == 150500
    u = login.get("/api/uebersicht").json()
    assert u["mietverhaeltnisse"][0]["mieter"] == "Max"


ENTFERNT = [
    ("get", "/api/dokumente"), ("post", "/api/dokumente"), ("get", "/api/dokumente/kategorien"), ("get", "/api/dokumente/1"),
    ("get", "/api/dokumente/1/download"), ("post", "/api/dokumente/1/ausblenden"), ("post", "/api/dokumente/1/einblenden"),
    ("delete", "/api/dokumente/1"), ("post", "/api/dokumente/1/art"), ("get", "/api/dokumente/1/fakten"),
    ("post", "/api/dokumente/1/fakten/auslesen"), ("get", "/api/fakten/katalog"), ("get", "/api/eingang"), ("post", "/api/eingang"),
    ("get", "/api/eingang/1/download"), ("post", "/api/eingang/1/dokument"), ("get", "/api/admin/google"),
    ("post", "/api/admin/google/url"), ("post", "/api/admin/google/code"), ("get", "/api/admin/hermes"), ("put", "/api/admin/hermes"),
    ("post", "/api/admin/hermes/pruefen"), ("post", "/api/import/excel"), ("post", "/api/export/excel"),
]


@pytest.mark.parametrize("methode,pfad", ENTFERNT)
def test_entfernte_endpunkte_gibt_es_nicht_mehr(login, methode, pfad):
    r = getattr(login, methode)(pfad)
    assert r.status_code in (404, 405), (pfad, r.status_code)          # nie 200/422/500: Route existiert nicht


def test_betrieb_lauf_kennt_nur_dump_und_export(login):
    for lauf in ("spiegel", "eingang"):
        assert login.post("/api/betrieb/lauf", json={"lauf": lauf}).status_code == 422
