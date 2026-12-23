"""Anhänge (Ticket-Einträge, Buchungs-Beleg): Upload, Abruf, Löschen. Dokumentenverwaltung gibt es nicht mehr."""
import io

import pytest
from fastapi.testclient import TestClient

PW = "test-passwort-123"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heic" + b"\x00" * 64


@pytest.fixture
def c(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        assert cl.post("/api/login", json={"passwort": PW}).status_code == 200
        yield cl


def up(c, url, name, data, **form):
    return c.post(url, files={"datei": (name, io.BytesIO(data))}, data=form)


def n_dok():
    from app import db
    x = db.connect()
    try:
        return x.execute("SELECT COUNT(*) FROM dokument").fetchone()[0]
    finally:
        x.close()


def test_vorgang_foto_anhang_abrufbar(c, data_dir):
    vid = c.post("/api/vorgaenge", json={"titel": "Wasserfleck", "tags": "schaden"}).json()["id"]
    e = c.post(f"/api/vorgaenge/{vid}/eintraege", json={"art": "vor Ort", "text": "Foto Decke"}).json()
    r = up(c, f"/api/vorgaenge/{vid}/anhang", "IMG_0001.JPG", JPG, eintrag_id=str(e["id"]))
    assert r.status_code == 200, r.text
    dok = r.json()
    assert dok["kategorie"] == "Foto" and dok["zuordnung_typ"] == "vorgang" and dok["zuordnung_id"] == vid
    assert dok["dateipfad"] == f"{dok['sha256']}.jpg" and (data_dir / "Anhaenge" / dok["dateipfad"]).read_bytes() == JPG
    assert not (data_dir / "Dokumente").exists()                      # keine Dokumentablage mehr
    d = c.get(f"/api/vorgaenge/{vid}").json()
    assert d["eintraege"][0]["anhaenge"][0]["id"] == dok["id"] and d["dokumente"][0]["id"] == dok["id"]
    g = c.get(f"/api/anhaenge/{dok['id']}?inline=1")
    assert g.content == JPG and g.headers["content-disposition"].startswith("inline")
    assert c.get(f"/api/anhaenge/{dok['id']}").headers["content-disposition"].startswith("attachment")
    assert up(c, f"/api/vorgaenge/{vid}/anhang", "kopie.jpg", JPG).json()["duplikat"] is True       # gleiche Datei → kein zweiter Anhang
    assert n_dok() == 1
    assert c.get("/api/anhaenge/9999").status_code == 404


def test_pdf_anhang_name_wird_bereinigt(c, data_dir):
    vid = c.post("/api/vorgaenge", json={"titel": "X"}).json()["id"]
    r = up(c, f"/api/vorgaenge/{vid}/anhang", "../../../Rechnung Müller.pdf", PDF)
    d = r.json()
    assert r.status_code == 200 and d["dateiname"] == "Rechnung Müller.pdf" and "/" not in d["dateipfad"] and d["kategorie"] == "Korrespondenz"
    assert not (data_dir.parent / "Rechnung Müller.pdf").exists()
    dl = c.get(f"/api/anhaenge/{d['id']}?inline=1")                      # PDF nie inline
    assert dl.content == PDF and dl.headers["content-disposition"].startswith("attachment")


def test_heic_vom_iphone_akzeptiert_aber_nicht_inline(c):
    vid = c.post("/api/vorgaenge", json={"titel": "iPhone"}).json()["id"]
    r = up(c, f"/api/vorgaenge/{vid}/anhang", "IMG_0002.HEIC", HEIC)
    assert r.status_code == 200 and r.json()["mime"] == "image/heic"
    assert c.get(f"/api/anhaenge/{r.json()['id']}?inline=1").headers["content-disposition"].startswith("attachment")


def test_upload_abweisungen(c, monkeypatch, data_dir):
    vid = c.post("/api/vorgaenge", json={"titel": "X"}).json()["id"]
    url = f"/api/vorgaenge/{vid}/anhang"
    assert up(c, url, "x.exe", b"MZ....").status_code == 422
    assert up(c, url, "x.pdf", JPG).status_code == 422                    # Inhalt ≠ Endung
    assert up(c, url, "x.pdf", b"").status_code == 422
    assert up(c, url, "..\\..\\etc.pdf", b"nope").status_code == 422
    assert up(c, "/api/vorgaenge/999/anhang", "a.pdf", PDF).status_code == 404
    from app import config
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 100)
    r = up(c, url, "gross.pdf", PDF + b"0" * 200)
    assert r.status_code == 422 and "größer" in r.json()["detail"]
    assert not [p for p in config.anhaenge_dir().iterdir() if p.name.startswith(".upload")]       # kein Temp-Rest
    assert n_dok() == 0


def test_anhang_loeschen_mit_grund(c, data_dir):
    vid = c.post("/api/vorgaenge", json={"titel": "Löschtest"}).json()["id"]
    e = c.post(f"/api/vorgaenge/{vid}/eintraege", json={"text": "Foto"}).json()
    d = up(c, f"/api/vorgaenge/{vid}/anhang", "a.jpg", JPG, eintrag_id=str(e["id"])).json()
    assert c.request("DELETE", f"/api/anhaenge/{d['id']}", json={}).status_code == 422
    r = c.request("DELETE", f"/api/anhaenge/{d['id']}", json={"grund": "Fehlaufnahme"})
    assert r.status_code == 200 and r.json() == {"ok": True, "id": d["id"], "datei_entfernt": True}
    assert not (data_dir / "Anhaenge" / d["dateipfad"]).exists()
    assert c.get(f"/api/anhaenge/{d['id']}").status_code == 404
    assert c.get(f"/api/vorgaenge/{vid}").json()["eintraege"][0]["anhaenge"] == []
    from app import db
    x = db.connect()
    try:
        a = x.execute("SELECT aktion, grund FROM aenderung WHERE tabelle='dokument' AND datensatz_id=? ORDER BY id DESC LIMIT 1", (d["id"],)).fetchone()
        assert tuple(a) == ("gelöscht", "Fehlaufnahme")
        assert x.execute("SELECT aktion FROM aenderung WHERE tabelle='eintrag' AND datensatz_id=? ORDER BY id DESC LIMIT 1", (e["id"],)).fetchone()[0] == "Anhang gelöscht"
    finally:
        x.close()


def test_anhang_loeschen_belaesst_datei_bei_geteiltem_sha(tmp_path, monkeypatch):
    """Referenzprüfung: solange eine andere Zeile denselben sha256 nutzt (Altbestand ohne UNIQUE), bleibt die Datei."""
    import sqlite3
    from app import config, dokumente
    ordner = tmp_path / "Anhaenge"
    ordner.mkdir()
    (ordner / "geteilt.pdf").write_bytes(b"gemeinsamer Inhalt")
    monkeypatch.setattr(config, "anhaenge_dir", lambda: ordner)
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE dokument(id INTEGER PRIMARY KEY, dateipfad TEXT, dateiname TEXT, sha256 TEXT, groesse INTEGER, mime TEXT, titel TEXT);
        CREATE TABLE eintrag_anhang(eintrag_id INTEGER, dokument_id INTEGER);
        CREATE TABLE zahlung(id INTEGER PRIMARY KEY, beleg_dokument_id INTEGER);
        CREATE TABLE aenderung(id INTEGER PRIMARY KEY, tabelle TEXT, datensatz_id INTEGER, zeit TEXT DEFAULT CURRENT_TIMESTAMP,
                               wer TEXT, aktion TEXT, grund TEXT, vorher_json TEXT);
    """)
    for i in (1, 2):
        c.execute("INSERT INTO dokument VALUES (?,?,?,?,?,?,?)", (i, "geteilt.pdf", "geteilt.pdf", "a" * 64, 18, "application/pdf", "G"))
    c.commit()
    assert dokumente.loeschen(c, 1, "Test geteilter Inhalt")["datei_entfernt"] is False
    assert (ordner / "geteilt.pdf").read_bytes() == b"gemeinsamer Inhalt"
    assert dokumente.loeschen(c, 2, "jetzt allein")["datei_entfernt"] is True and not (ordner / "geteilt.pdf").exists()
    c.close()


def test_beleg_nur_unverknuepft_oder_identisch(c):
    def zahl(n):
        return c.post("/api/ausgaben", json={"verwendung": n, "betrag": "10", "kategorie": "Reparatur", "steuerart": "Sofort",
                                             "datum_rechnung": "2026-12-05"}).json()["id"]
    z1, z2 = zahl("a"), zahl("b")
    r = up(c, f"/api/zahlungen/{z1}/beleg", "b.pdf", PDF + b"B")
    assert r.status_code == 200 and r.json()["kategorie"] == "Beleg"
    n = n_dok()
    # dieselbe Datei an anderer Buchung → abgelehnt, nichts verändert
    assert up(c, f"/api/zahlungen/{z2}/beleg", "b2.pdf", PDF + b"B").status_code == 422
    assert c.get(f"/api/zahlungen/{z2}").json()["beleg_dokument_id"] is None and n_dok() == n
    # identische Zuordnung (gleiche Buchung, gleiche Datei) ist ok und idempotent
    assert up(c, f"/api/zahlungen/{z1}/beleg", "b.pdf", PDF + b"B").status_code == 200
    d = c.get(f"/api/zahlungen/{z1}").json()
    assert d["beleg_dokument_id"] == r.json()["id"] and d["dokumente"][0]["id"] == r.json()["id"]
    # Ausgabe mit fremdem beleg_dokument_id wird abgelehnt, keine halbe Buchung
    assert c.post("/api/ausgaben", json={"verwendung": "c", "betrag": "1", "kategorie": "Reparatur", "steuerart": "Sofort",
                                         "datum_rechnung": "2026-12-05", "beleg_dokument_id": r.json()["id"]}).status_code == 422
    assert not [x for x in c.get("/api/zahlungen?jahr=2026").json() if x["verwendung"] == "c"]
    # Beleg löschen → Buchung bleibt, Verweis weg
    assert c.request("DELETE", f"/api/anhaenge/{r.json()['id']}", json={"grund": "falsch"}).status_code == 200
    assert c.get(f"/api/zahlungen/{z1}").json()["beleg_dokument_id"] is None


def test_anhang_endpunkte_brauchen_login(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        for m, u in (("get", "/api/vorgaenge"), ("get", "/api/vorgaenge/fristen"), ("post", "/api/vorgaenge"),
                     ("post", "/api/vorgaenge/1/anhang"), ("get", "/api/anhaenge/1"), ("delete", "/api/anhaenge/1")):
            assert getattr(cl, m)(u).status_code == 401, u
