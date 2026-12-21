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
    assert r.status_code == 200 and r.json() == {"status": "ok", "version": "0.3.1"}


def test_api_braucht_login(client):
    for path in ("/api/zahlungen", "/api/uebersicht", "/api/dokumente", "/api/suche?q=a", "/api/objekte",
                 "/api/exporte", "/api/auswertung/2026"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/zahlungen", json={}).status_code == 401
    assert client.post("/api/export/excel").status_code == 401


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
    assert [v["aktion"] for v in d["verlauf"]] == ["angelegt", "ausgeblendet"]


def test_suche_api(login):
    login.post("/api/zahlungen", json={"verwendung": "Hausgeld Dezember", "betrag": "299", "empfaenger": "WEG Konto"})
    assert login.get("/api/suche?q=hausg").json()[0]["typ"] == "zahlung"
    assert login.get('/api/suche?q=%22%20OR%20*').status_code == 200      # FTS-Syntax wird neutralisiert
    assert login.get("/api/suche?q=").json() == []


def test_dokument_upload_download_duplikat(login, data_dir):
    r = login.post("/api/dokumente", files={"datei": ("../../etc/Rechnung Müller.pdf", io.BytesIO(PDF), "application/pdf")},
                   data={"titel": "Rechnung Müller", "kategorie": "Rechnung"})
    d = r.json()
    assert r.status_code == 200 and d["duplikat"] is False
    assert d["dateiname"] == "Rechnung Müller.pdf" and ".." not in d["dateipfad"] and "/" not in d["dateipfad"]
    assert d["dateipfad"] == f"{d['sha256']}.pdf"
    assert (data_dir / "Dokumente" / d["dateipfad"]).read_bytes() == PDF
    dl = login.get(f"/api/dokumente/{d['id']}/download")
    assert dl.content == PDF and dl.headers["content-disposition"].startswith("attachment")
    r2 = login.post("/api/dokumente", files={"datei": ("kopie.pdf", io.BytesIO(PDF), "application/pdf")})
    assert r2.json()["duplikat"] is True and r2.json()["id"] == d["id"]
    assert len(login.get("/api/dokumente").json()) == 1
    assert login.get("/api/suche?q=müller").json()[0]["typ"] == "dokument"


@pytest.mark.parametrize("name,inhalt", [("x.exe", b"MZ..."), ("x.pdf", b"kein pdf"), ("x.png", PDF), ("x", PDF),
                                         ("x.pdf", b"")])
def test_upload_abgelehnt(login, name, inhalt):
    r = login.post("/api/dokumente", files={"datei": (name, io.BytesIO(inhalt), "application/octet-stream")})
    assert r.status_code == 422


def test_upload_zu_gross(login, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 1024)
    r = login.post("/api/dokumente", files={"datei": ("a.pdf", io.BytesIO(PDF + b"0" * 4096), "application/pdf")})
    assert r.status_code == 422 and "25 MB" in r.json()["detail"]


def test_dokument_ausblenden_datei_bleibt(login, data_dir):
    d = login.post("/api/dokumente", files={"datei": ("a.pdf", io.BytesIO(PDF), "application/pdf")}).json()
    assert login.post(f"/api/dokumente/{d['id']}/ausblenden", json={"grund": "doppelt"}).status_code == 200
    assert login.get("/api/dokumente").json() == []
    assert (data_dir / "Dokumente" / d["dateipfad"]).exists()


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


def test_ausgeblendetes_dokument_nicht_abrufbar(login):
    d = login.post("/api/dokumente", files={"datei": ("a.pdf", io.BytesIO(PDF), "application/pdf")}).json()
    login.post(f"/api/dokumente/{d['id']}/ausblenden", json={"grund": "weg"})
    assert login.get(f"/api/dokumente/{d['id']}/download").status_code == 404
    assert login.get(f"/api/dokumente/{d['id']}").status_code == 404
    assert login.get(f"/api/dokumente/{d['id']}/download?ausgeblendet=true").content == PDF


def test_dokument_ausgeblendete_anzeigen_und_einblenden(login):
    d = login.post("/api/dokumente", files={"datei": ("a.pdf", io.BytesIO(PDF), "application/pdf")}).json()
    login.post(f"/api/dokumente/{d['id']}/ausblenden", json={"grund": "Test"})
    versteckt = login.get("/api/dokumente?ausgeblendet=true").json()
    assert any(x["id"] == d["id"] for x in versteckt)
    assert login.get(f"/api/dokumente/{d['id']}?ausgeblendet=true").status_code == 200
    assert login.post(f"/api/dokumente/{d['id']}/einblenden", json={}).status_code == 200
    assert any(x["id"] == d["id"] for x in login.get("/api/dokumente").json())


def test_dokument_echt_loeschen_mit_grund_entfernt_fakten_anhaenge_und_datei(login, data_dir):
    d = login.post("/api/dokumente", files={"datei": ("test.pdf", io.BytesIO(PDF), "application/pdf")}).json()
    v = login.post("/api/vorgaenge", json={"titel": "Anhangtest"}).json()
    login.post(f"/api/vorgaenge/{v['id']}/eintraege", json={"text": "Anhang", "dokument_ids": [d["id"]]})
    from app import db
    c = db.connect()
    c.execute("INSERT INTO dokument_fakt(dokument_id,art,feld,wert,beleg_seite,beleg_zitat,quelle) "
              "VALUES (?,?,?,?,?,?,?)", (d["id"], "Rechnung", "betrag", "9,90 €", 1, "9,90", "vorschlag"))
    c.close()
    assert login.request("DELETE", f"/api/dokumente/{d['id']}", json={}).status_code == 422
    r = login.request("DELETE", f"/api/dokumente/{d['id']}", json={"grund": "Fehltest"})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert not (data_dir / "Dokumente" / d["dateipfad"]).exists()
    assert login.get(f"/api/dokumente/{d['id']}").status_code == 404
    assert login.get(f"/api/vorgaenge/{v['id']}").json()["eintraege"][0]["anhaenge"] == []
    c = db.connect()
    try:
        assert c.execute("SELECT COUNT(*) FROM dokument_fakt WHERE dokument_id=?", (d["id"],)).fetchone()[0] == 0
        a = c.execute("SELECT aktion, grund FROM aenderung WHERE tabelle='dokument' AND datensatz_id=? ORDER BY id DESC LIMIT 1", (d["id"],)).fetchone()
    finally:
        c.close()
    assert tuple(a) == ("gelöscht", "Fehltest")


def test_dokument_loeschen_belaesst_datei_bei_geteiltem_sha(tmp_path, monkeypatch):
    import sqlite3
    from app import config, dokumente

    ordner = tmp_path / "Dokumente"
    ordner.mkdir()
    (ordner / "geteilt.pdf").write_bytes(b"gemeinsamer Inhalt")
    monkeypatch.setattr(config, "dokumente_dir", lambda: ordner)
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE dokument(
            id INTEGER PRIMARY KEY, dateipfad TEXT NOT NULL, dateiname TEXT NOT NULL,
            sha256 TEXT NOT NULL, groesse INTEGER NOT NULL, mime TEXT NOT NULL, titel TEXT NOT NULL,
            kategorie TEXT, datum TEXT, zuordnung_typ TEXT, zuordnung_id INTEGER,
            ausgeblendet INTEGER DEFAULT 0, erstellt TEXT DEFAULT '2026-01-01T00:00:00Z'
        );
        CREATE TABLE eintrag_anhang(eintrag_id INTEGER, dokument_id INTEGER);
        CREATE TABLE zahlung(id INTEGER PRIMARY KEY, beleg_dokument_id INTEGER);
        CREATE TABLE dokument_fakt(dokument_id INTEGER);
        CREATE TABLE aenderung(
            id INTEGER PRIMARY KEY, tabelle TEXT, datensatz_id INTEGER,
            zeit TEXT DEFAULT CURRENT_TIMESTAMP, wer TEXT, aktion TEXT, grund TEXT, vorher_json TEXT
        );
        CREATE TABLE suche(typ TEXT, ref TEXT);
    """)
    werte = ("geteilt.pdf", "geteilt.pdf", "a" * 64, 18, "application/pdf", "Geteilt", "Rechnung", 0)
    c.execute("INSERT INTO dokument(id,dateipfad,dateiname,sha256,groesse,mime,titel,kategorie,ausgeblendet) "
              "VALUES (1,?,?,?,?,?,?,?,?)", werte)
    c.execute("INSERT INTO dokument(id,dateipfad,dateiname,sha256,groesse,mime,titel,kategorie,ausgeblendet) "
              "VALUES (2,?,?,?,?,?,?,?,?)", werte)
    c.commit()

    result = dokumente.loeschen(c, 1, "Test geteilter Inhalt")

    assert result["datei_entfernt"] is False
    assert (ordner / "geteilt.pdf").read_bytes() == b"gemeinsamer Inhalt"
    assert c.execute("SELECT COUNT(*) FROM dokument WHERE id=1").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM dokument WHERE id=2 AND sha256=?", ("a" * 64,)).fetchone()[0] == 1
    c.close()


def test_import_kaputte_xlsx(login):
    r = login.post("/api/import/excel", files={"datei": ("x.xlsx", io.BytesIO(b"PK\x03\x04kaputt"), "application/octet-stream")})
    assert r.status_code == 422
