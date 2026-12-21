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


def test_vorgang_foto_anhang_abrufbar(c):
    vid = c.post("/api/vorgaenge", json={"titel": "Wasserfleck", "tags": "schaden"}).json()["id"]
    e = c.post(f"/api/vorgaenge/{vid}/eintraege", json={"art": "vor Ort", "text": "Foto Decke"}).json()
    r = up(c, f"/api/vorgaenge/{vid}/anhang", "IMG_0001.JPG", JPG, eintrag_id=str(e["id"]))
    assert r.status_code == 200, r.text
    dok = r.json()
    assert dok["kategorie"] == "Foto" and dok["zuordnung_typ"] == "vorgang" and dok["zuordnung_id"] == vid
    d = c.get(f"/api/vorgaenge/{vid}").json()
    assert d["eintraege"][0]["anhaenge"][0]["id"] == dok["id"] and d["dokumente"][0]["id"] == dok["id"]
    g = c.get(f"/api/dokumente/{dok['id']}/download?inline=1")
    assert g.content == JPG and g.headers["content-disposition"].startswith("inline")
    assert c.get(f"/api/dokumente/{dok['id']}/download").headers["content-disposition"].startswith("attachment")
    # gleiche Datei nochmal → Duplikat, kein zweites Dokument
    assert up(c, f"/api/vorgaenge/{vid}/anhang", "kopie.jpg", JPG).json()["duplikat"] is True


def test_heic_vom_iphone_akzeptiert_aber_nicht_inline(c):
    vid = c.post("/api/vorgaenge", json={"titel": "iPhone"}).json()["id"]
    r = up(c, f"/api/vorgaenge/{vid}/anhang", "IMG_0002.HEIC", HEIC)
    assert r.status_code == 200 and r.json()["mime"] == "image/heic"
    assert c.get(f"/api/dokumente/{r.json()['id']}/download?inline=1").headers["content-disposition"].startswith("attachment")


def test_upload_abweisungen(c, monkeypatch):
    vid = c.post("/api/vorgaenge", json={"titel": "X"}).json()["id"]
    for url in (f"/api/vorgaenge/{vid}/anhang", "/api/eingang"):
        assert up(c, url, "x.exe", b"MZ....").status_code == 422
        assert up(c, url, "x.pdf", JPG).status_code == 422                    # Inhalt ≠ Endung
        assert up(c, url, "x.pdf", b"").status_code == 422
        assert up(c, url, "..\\..\\etc.pdf", b"nope").status_code == 422
    from app import config
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 100)
    for url in (f"/api/vorgaenge/{vid}/anhang", "/api/eingang"):
        assert up(c, url, "gross.pdf", PDF + b"0" * 200).status_code == 422
    assert up(c, "/api/vorgaenge/999/anhang", "a.pdf", PDF).status_code == 404
    from app import config as cf
    assert not [p for p in cf.eingang_dir().iterdir() if p.name.startswith(".upload")]


def test_pfad_traversal_im_namen(c, data_dir):
    r = up(c, "/api/eingang", "../../../evil.pdf", PDF)
    assert r.status_code == 200
    from app import config
    assert (config.eingang_dir() / r.json()["dateiname"]).is_file()
    assert r.json()["dateiname"].endswith("-evil.pdf") and "/" not in r.json()["dateiname"]
    assert not (data_dir.parent / "evil.pdf").exists()


def test_eingang_vier_wege(c, data_dir):
    from app import config
    a = up(c, "/api/eingang", "scan1.pdf", PDF + b"1").json()
    b = up(c, "/api/eingang", "foto.jpg", JPG).json()
    n = up(c, "/api/eingang", "brief.pdf", PDF + b"2").json()
    l = up(c, "/api/eingang", "liegen.pdf", PDF + b"3").json()
    assert len(a["sha256"]) == 64 and up(c, "/api/eingang", "scan1b.pdf", PDF + b"1").json()["duplikat"] is True
    assert {x["id"] for x in c.get("/api/eingang").json()} == {a["id"], b["id"], n["id"], l["id"]}
    # 1) als Dokument
    r = c.post(f"/api/eingang/{a['id']}/dokument", json={"titel": "Scan eins", "kategorie": "Rechnung"})
    assert r.status_code == 200 and r.json()["dokument"]["titel"] == "Scan eins"
    assert not (config.eingang_dir() / a["dateiname"]).exists()
    assert (config.dokumente_dir() / (a["sha256"] + ".pdf")).is_file()
    # 2) an Vorgang
    vid = c.post("/api/vorgaenge", json={"titel": "Fall"}).json()["id"]
    r = c.post(f"/api/eingang/{b['id']}/vorgang", json={"vorgang_id": vid, "art": "vor Ort", "text": "Foto"})
    assert r.status_code == 200 and r.json()["eintrag"]["anhaenge"][0]["id"] == r.json()["dokument"]["id"]
    # 3) neuer Vorgang
    r = c.post(f"/api/eingang/{n['id']}/neuer-vorgang", json={"titel": "Aus Brief", "kategorie": "Vertrag"})
    assert r.status_code == 200 and r.json()["vorgang"]["titel"] == "Aus Brief"
    assert r.json()["vorgang"]["eintraege"][0]["art"] == "Dokument"
    # 4) liegen lassen
    assert [x["id"] for x in c.get("/api/eingang").json()] == [l["id"]]
    assert (config.eingang_dir() / l["dateiname"]).is_file()
    assert c.post(f"/api/eingang/{a['id']}/dokument", json={}).status_code == 422     # schon bearbeitet
    assert len(c.get("/api/eingang?erledigt=true").json()) == 3


def test_eingang_import_datei_nur_ansehen(c, data_dir):
    from app import config
    p = config.eingang_dir() / "import-1700000000.xlsx"
    p.write_bytes(b"PK\x03\x04" + b"0" * 20)
    (config.eingang_dir() / "notizen.txt").write_text("ignoriert")
    l = c.get("/api/eingang").json()
    assert [x["herkunft"] for x in l] == ["Import"] and l[0]["dateiname"] == p.name
    assert c.get(f"/api/eingang/{l[0]['id']}/download").content.startswith(b"PK")
    for w in ("dokument", "neuer-vorgang"):
        assert c.post(f"/api/eingang/{l[0]['id']}/{w}", json={}).status_code == 422
    assert p.exists()
    # von Hand im Ordner abgelegte Datei → „Ordner“
    (config.eingang_dir() / "scan.pdf").write_bytes(PDF)
    assert {x["herkunft"] for x in c.get("/api/eingang").json()} == {"Import", "Ordner"}


def test_neue_endpunkte_brauchen_login(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        for m, u in (("get", "/api/vorgaenge"), ("get", "/api/vorgaenge/fristen"), ("get", "/api/eingang"),
                     ("post", "/api/eingang"), ("post", "/api/vorgaenge"), ("get", "/api/eingang/1/download"),
                     ("post", "/api/vorgaenge/1/anhang")):
            assert getattr(cl, m)(u).status_code == 401, u


def test_erneuter_upload_nach_erledigt_ueberschreibt_nichts(c):
    from app import config
    a = up(c, "/api/eingang", "scan.pdf", PDF + b"9").json()
    r = c.post(f"/api/eingang/{a['id']}/dokument", json={"titel": "T"})
    assert r.status_code == 200
    alt = [x for x in c.get("/api/eingang?erledigt=true").json() if x["id"] == a["id"]][0]
    assert alt["status"] == "erledigt" and alt["ziel"] == f"dokument:{r.json()['dokument']['id']}"
    b = up(c, "/api/eingang", "scan.pdf", PDF + b"9")
    assert b.status_code == 200 and b.json()["duplikat"] is False and b.json()["id"] != a["id"]
    assert b.json()["dateiname"] != a["dateiname"] and (config.eingang_dir() / b.json()["dateiname"]).is_file()
    assert [x for x in c.get("/api/eingang?erledigt=true").json() if x["id"] == a["id"]][0] == alt   # unverändert
    assert [x["id"] for x in c.get("/api/eingang").json()] == [b.json()["id"]]


def test_beleg_nur_unverknuepft_oder_identisch(c):
    def zahl(n):
        return c.post("/api/ausgaben", json={"verwendung": n, "betrag": "10", "kategorie": "Reparatur", "steuerart": "Sofort",
                                             "datum_rechnung": "2026-12-05"}).json()["id"]
    z1, z2 = zahl("a"), zahl("b")
    r = up(c, f"/api/zahlungen/{z1}/beleg", "b.pdf", PDF + b"B")
    assert r.status_code == 200
    n_dok = len(c.get("/api/dokumente").json())
    # dieselbe Datei an anderer Buchung → abgelehnt, nichts verändert
    r2 = up(c, f"/api/zahlungen/{z2}/beleg", "b2.pdf", PDF + b"B")
    assert r2.status_code == 422
    assert c.get(f"/api/zahlungen/{z2}").json()["beleg_dokument_id"] is None
    assert len(c.get("/api/dokumente").json()) == n_dok
    # identische Zuordnung (gleiche Buchung, gleiche Datei) ist ok und idempotent
    assert up(c, f"/api/zahlungen/{z1}/beleg", "b.pdf", PDF + b"B").status_code == 200
    # Ausgabe mit fremdem beleg_dokument_id wird abgelehnt
    assert c.post("/api/ausgaben", json={"verwendung": "c", "betrag": "1", "kategorie": "Reparatur", "steuerart": "Sofort",
                                         "datum_rechnung": "2026-12-05", "beleg_dokument_id": r.json()["id"]}).status_code == 422
    assert not [x for x in c.get("/api/zahlungen?jahr=2026").json() if x["verwendung"] == "c"]       # keine halbe Buchung
