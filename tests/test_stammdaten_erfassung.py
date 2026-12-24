import io
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import auswertung, core, erfassung, stammdaten as sd

PW = "test-passwort-123"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


@pytest.fixture
def c(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        assert cl.post("/api/login", json={"passwort": PW}).status_code == 200
        yield cl


def basis(c, mieter=("Max Mustermann",), mitbew=()):
    oid = c.post("/api/objekte", json={"bezeichnung": "Wohnung 12"}).json()["id"]
    ks = [c.post("/api/kontakte", json={"name": n, "rolle": "Mieter"}).json()["id"] for n in mieter]
    r = c.post("/api/mietverhaeltnisse", json={
        "objekt_id": oid, "beginn": "2026-12-01", "grundmiete": "1200,00", "nebenkosten_vz": "230,00",
        "stellplatz": "50", "mieter": [{"kontakt_id": k} for k in ks],
        "mitbewohner": [{"name": n, "verhaeltnis": v} for n, v in mitbew]})
    assert r.status_code == 200, r.text
    return oid, ks, r.json()


def test_mehrere_mieter_und_mitbewohner_anzeigename(c):
    _, ks, mv = basis(c, ("Max Mustermann", "Müller, Anna", "Tom Beispiel"), (("Lisa", "Kind"),))
    assert mv["mieter"] == "Max, Anna und Tom"
    assert [(p["rolle"], p["name"]) for p in mv["personen"]] == [
        ("Mieter", "Max Mustermann"), ("Mieter", "Müller, Anna"), ("Mieter", "Tom Beispiel"), ("Mitbewohner", "Lisa")]
    assert mv["personen"][3]["verhaeltnis"] == "Kind" and mv["personen"][3]["kontakt_id"] is None
    assert mv["mieter_kontakt_id"] == ks[0]
    assert c.get("/api/uebersicht").json()["mietverhaeltnisse"][0]["mieter"] == "Max, Anna und Tom"


def test_pflichtfelder_und_ein_vertrag_je_objekt(c):
    oid, ks, mv = basis(c)
    body = {"objekt_id": oid, "beginn": "2027-01-01", "mieter": [{"kontakt_id": ks[0]}]}
    assert c.post("/api/mietverhaeltnisse", json=body).status_code == 422          # überlappt
    assert c.post("/api/mietverhaeltnisse", json={**body, "mieter": []}).status_code == 422
    assert c.post("/api/mietverhaeltnisse", json={**body, "mieter": [{"kontakt_id": 999}]}).status_code == 422
    o2 = c.post("/api/objekte", json={"bezeichnung": "Zweit"}).json()["id"]
    assert c.post("/api/mietverhaeltnisse", json={**body, "objekt_id": o2, "mitbewohner": [{"name": "Kind"}]}).status_code == 422
    assert c.post("/api/mietverhaeltnisse", json={**body, "objekt_id": o2,
                                                  "mitbewohner": [{"name": "Kind", "verhaeltnis": ""}]}).status_code == 422
    assert c.post("/api/mietverhaeltnisse", json={**body, "objekt_id": o2,
                                                  "mieter": [{"kontakt_id": ks[0]}, {"kontakt_id": ks[0]}]}).status_code == 422
    # genau ein aktives (ende leer) Mietverhältnis je Objekt, auch ohne Datumsüberlappung zum Beginn davor
    assert c.post("/api/mietverhaeltnisse", json={**body, "beginn": "2020-01-01", "ende": "2020-12-31"}).status_code == 200   # Vergangenes ok
    assert c.post("/api/mietverhaeltnisse", json={**body, "beginn": "2019-01-01"}).status_code == 422                         # offen ab 2019 überlappt
    # nach Mietende darf ein neuer Vertrag folgen
    assert c.put(f"/api/mietverhaeltnisse/{mv['id']}", json={"ende": "2026-12-31"}).status_code == 200
    assert c.post("/api/mietverhaeltnisse", json=body).status_code == 200


def test_personen_verwalten(c):
    _, ks, mv = basis(c)
    mid = mv["id"]
    k2 = c.post("/api/kontakte", json={"name": "Anna Beispiel"}).json()["id"]
    r = c.post(f"/api/mietverhaeltnisse/{mid}/personen", json={"rolle": "Mieter", "kontakt_id": k2}).json()
    assert r["mieter"] == "Max und Anna"
    assert c.post(f"/api/mietverhaeltnisse/{mid}/personen", json={"rolle": "Mieter", "kontakt_id": k2}).status_code == 422
    r = c.post(f"/api/mietverhaeltnisse/{mid}/personen", json={"name": "Bello", "verhaeltnis": "Hund"}).json()
    pid = [p for p in r["personen"] if p["name"] == "Bello"][0]["id"]
    assert c.delete(f"/api/mietverhaeltnisse/{mid}/personen/{pid}").status_code == 422        # Grund fehlt
    assert c.delete(f"/api/mietverhaeltnisse/{mid}/personen/{pid}?grund=ausgezogen").status_code == 200
    ids = [p["id"] for p in c.get(f"/api/mietverhaeltnisse/{mid}").json()["personen"] if p["rolle"] == "Mieter"]
    assert c.delete(f"/api/mietverhaeltnisse/{mid}/personen/{ids[0]}?grund=x").status_code == 200
    assert c.delete(f"/api/mietverhaeltnisse/{mid}/personen/{ids[1]}?grund=x").status_code == 422   # letzter Mieter
    assert c.get(f"/api/mietverhaeltnisse/{mid}").json()["mieter_kontakt_id"] == k2          # Altspalte folgt


def test_faelligkeit_1_standard_und_einstellung(c):
    """W0 (0.11.0): „Miete fällig am“ ist keine Einstellung mehr — der Endpunkt entfällt; Vorbelegung
    neuer Mietverhältnisse ist fest 1, der Tag steht am Mietverhaeltnis (faellig_tag 1–28)."""
    assert c.get("/api/einstellungen/faelligkeitstag").status_code == 404
    _, _, mv = basis(c)
    assert mv["faellig_tag"] == 1
    a = c.get(f"/api/mietverhaeltnisse/{mv['id']}/abgleich?stand=2026-12-10").json()
    assert {z["faellig"] for z in a["zeilen"] if z["periode"] == "2026-12"} == {"2026-12-01"}
    assert c.put(f"/api/mietverhaeltnisse/{mv['id']}", json={"faellig_tag": 5, "grund": "Monatsmitte"}).json()["faellig_tag"] == 5
    assert c.put(f"/api/mietverhaeltnisse/{mv['id']}", json={"faellig_tag": 31, "grund": "x"}).status_code == 422


def test_rueckstandswarnung_ab_monatsmitte(c):
    _, _, mv = basis(c)
    mid = mv["id"]
    a = c.get(f"/api/mietverhaeltnisse/{mid}/abgleich?stand=2026-12-14").json()
    assert a["rueckstand_cent"] == 148000 and a["warnung_cent"] == 0                # fällig, aber vor dem 15.
    a = c.get(f"/api/mietverhaeltnisse/{mid}/abgleich?stand=2026-12-15").json()
    assert a["warnung_cent"] == 148000
    a = c.get(f"/api/mietverhaeltnisse/{mid}/abgleich?stand=2027-01-02").json()
    assert a["warnung_cent"] == 148000                                               # Dezember ist alt genug; Jan erst ab 15.


def test_soll_zeile_per_betrag_und_prozent(c):
    _, _, mv = basis(c)
    mid = mv["id"]
    zl = c.get(f"/api/mietverhaeltnisse/{mid}/abgleich?stand=2026-12-10").json()["zeilen"]
    miete = [z for z in zl if z["periode"] == "2026-12" and z["art"] == "Miete"][0]
    assert miete["soll_cent"] == 120000
    assert c.put(f"/api/sollstellungen/{miete['id']}", json={"prozent": -10}).status_code == 422        # Grund fehlt
    assert c.put(f"/api/sollstellungen/{miete['id']}", json={"grund": "x"}).status_code == 422           # nichts angegeben
    assert c.put(f"/api/sollstellungen/{miete['id']}", json={"grund": "x", "betrag": "1", "prozent": 1}).status_code == 422
    r = c.put(f"/api/sollstellungen/{miete['id']}", json={"prozent": "-12,5", "grund": "Mietminderung Heizung"}).json()
    assert r["soll_cent"] == 105000 and r["manuell"] == 1
    r = c.put(f"/api/sollstellungen/{miete['id']}", json={"betrag": "999,99", "grund": "Vergleich"}).json()
    assert r["soll_cent"] == 99999
    # Nachziehen/Mieterhöhung überschreibt die Handänderung nicht
    c.post(f"/api/mietverhaeltnisse/{mid}/sollstellungen", json={})
    c.post(f"/api/mietverhaeltnisse/{mid}/anpassungen", json={"ab_monat": "2026-12", "grundmiete": "1300"})
    zl = c.get(f"/api/mietverhaeltnisse/{mid}/abgleich?stand=2026-12-10").json()["zeilen"]
    assert [z for z in zl if z["periode"] == "2026-12" and z["art"] == "Miete"][0]["soll_cent"] == 99999
    assert [z for z in zl if z["periode"] == "2027-01" and z["art"] == "Miete"][0]["soll_cent"] == 130000
    from app import db
    conn = db.connect()
    v = conn.execute("SELECT grund, vorher_json FROM aenderung WHERE tabelle='sollstellung' AND datensatz_id=? ORDER BY id",
                     (miete["id"],)).fetchall()
    assert [x["grund"] for x in v] == ["Mietminderung Heizung", "Vergleich"] and "120000" in v[0]["vorher_json"]
    conn.close()


def test_mieteingang_nur_datum_und_betrag(c):
    _, _, mv = basis(c)
    r = c.post("/api/mieteingaenge", json={"datum": "2026-12-03", "betrag": "1480,00"})
    assert r.status_code == 200, r.text
    z = r.json()
    assert z["richtung"] == "Einnahme" and z["kategorie"] == "Miete" and z["betrag_cent"] == -148000
    assert z["verwendung"] == "Mieteingang Max Dezember 2026" and z["bezahlt"] == "ja" and z["steuerjahr"] == 2026
    assert z["mietverhaeltnis_id"] == mv["id"] and z["kostenwirksam"] == 0
    assert z["zuordnung"]["zugeordnet"] is True                                 # Summe aller offenen Zeilen des Monats
    a = c.get(f"/api/mietverhaeltnisse/{mv['id']}/abgleich?stand=2026-12-10").json()
    assert a["rueckstand_cent"] == 0 and a["ist_cent"] == 148000
    r2 = c.post("/api/mieteingaenge", json={"datum": "2027-01-02", "betrag": "1480", "von": "Max M.", "notiz": "Dauerauftrag"})
    assert r2.json()["empfaenger"] == "Max M." and r2.json()["notiz"] == "Dauerauftrag"
    for bad in ({"betrag": "1"}, {"datum": "2026-12-03"}, {"datum": "2026-12-03", "betrag": "0"}, {"datum": "kaputt", "betrag": "5"}):
        assert c.post("/api/mieteingaenge", json=bad).status_code == 422, bad
    # Mieteinnahmen zählen nicht in die Kostensummen
    assert auswertung.jahreswerte(db_conn(), 2026)["gesamt_cent"] == 0


def db_conn():
    from app import db
    return db.connect()


def test_mieteingang_ohne_mietverhaeltnis_klare_meldung(c):
    r = c.post("/api/mieteingaenge", json={"datum": "2026-12-03", "betrag": "5"})
    assert r.status_code == 422 and "Mietverhältnis" in r.json()["detail"]


def test_ausgabe_steuerart_muss_bestaetigt_werden(c):
    base = {"verwendung": "Wasserhahn", "betrag": "89,90", "kategorie": "Reparatur", "datum_rechnung": "2026-12-05"}
    r = c.post("/api/ausgaben", json=base)
    assert r.status_code == 422 and "steuerart" in r.json()["detail"]
    r = c.post("/api/ausgaben", json={**base, "steuerart": "Sofort", "bezahlt": "nein", "faellig": "2026-12-19"})
    assert r.status_code == 200, r.text
    z = r.json()
    assert (z["richtung"], z["betrag_cent"], z["steuerart"], z["bezahlt"], z["steuerjahr"], z["jahr"]) == \
           ("Ausgabe", 8990, "Sofort", "nein", None, 2026)
    r = c.post("/api/ausgaben", json={**base, "steuerart": "Sofort", "bezahlt": "ja"})
    assert r.status_code == 422                                                   # bezahlt ja ohne Zahlungsdatum
    r = c.post("/api/ausgaben", json={**base, "steuerart": "Sofort", "bezahlt": "ja", "datum_zahlung": "2026-12-28"})
    assert r.json()["steuerjahr"] == 2026 and r.json()["steuerjahr_hinweis"]["alternative"] == 2027


def test_ausgabe_mit_vorgang_und_beleg(c):
    vid = c.post("/api/vorgaenge", json={"titel": "Wasserhahn defekt"}).json()["id"]
    r = c.post("/api/ausgaben", json={"verwendung": "Hahn", "betrag": "10", "kategorie": "Reparatur", "steuerart": "Sofort",
                                      "datum_rechnung": "2026-12-05", "vorgang_id": vid, "rechnungsnr": "R-1"})
    z = r.json()
    assert z["vorgang_id"] == vid and z["rechnungsnr"] == "R-1"
    assert c.post("/api/ausgaben", json={"verwendung": "H", "betrag": "10", "kategorie": "Reparatur", "steuerart": "Sofort",
                                         "datum_rechnung": "2026-12-05", "vorgang_id": 999}).status_code == 404
    b = c.post(f"/api/zahlungen/{z['id']}/beleg", files={"datei": ("beleg.pdf", io.BytesIO(PDF))})
    assert b.status_code == 200 and b.json()["zuordnung_typ"] == "zahlung" and b.json()["kategorie"] == "Beleg"
    d = c.get(f"/api/zahlungen/{z['id']}").json()
    assert d["beleg_dokument_id"] == b.json()["id"] and d["dokumente"][0]["id"] == b.json()["id"]
    assert c.post(f"/api/zahlungen/{z['id']}/beleg", files={"datei": ("x.pdf", io.BytesIO(b"nope"))}).status_code == 422
    for bad in ({"betrag": "10", "kategorie": "Reparatur", "steuerart": "Sofort", "datum_rechnung": "2026-12-05"},     # ohne Verwendung
                {"verwendung": "x", "betrag": "-5", "kategorie": "Reparatur", "steuerart": "Sofort", "datum_rechnung": "2026-12-05"},
                {"verwendung": "x", "betrag": "5", "steuerart": "Sofort", "datum_rechnung": "2026-12-05"},        # ohne Kategorie
                {"verwendung": "x", "betrag": "5", "kategorie": "Reparatur", "steuerart": "Sofort"}):             # ohne Datum
        assert c.post("/api/ausgaben", json=bad).status_code == 422, bad


def test_beleg_und_neue_endpunkte_brauchen_login(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        for m, u in (("post", "/api/mieteingaenge"), ("post", "/api/ausgaben"), ("get", "/api/mietverhaeltnisse/1"),
                     ("put", "/api/sollstellungen/1"), ("get", "/api/wertelisten"),
                     ("post", "/api/zahlungen/1/beleg"), ("post", "/api/mietverhaeltnisse/1/personen")):
            assert getattr(cl, m)(u).status_code == 401, u
