"""Umbau 2 (0.5.0): Suche über Stammdaten, Vorschläge, Ticket mit Anhang in einem Schritt, Daten-Endpunkte,
MCP-Schreibwerkzeuge, Schutz vor Schreiben in /share/reimora."""
import io
import json

import pytest
from fastapi.testclient import TestClient

from app import config, db, suche

PW = "test-passwort-123"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
TOKEN = "mcp-test-token"


@pytest.fixture
def client(data_dir, monkeypatch):
    monkeypatch.setenv("REIMORA_OPT_MCP_TOKEN", TOKEN)
    from app import auth, mcp
    from app.main import app
    auth.reset_limiter()
    mcp._rate.clear()
    with TestClient(app, base_url="http://testserver") as c:
        assert c.post("/api/login", json={"passwort": PW}).status_code == 200
        yield c


def stamm(client):
    o = client.post("/api/objekte", json={"bezeichnung": "Wohnung 12", "adresse": "Hauptstr. 5"}).json()
    k = client.post("/api/kontakte", json={"name": "Krüger, Pascal", "rolle": "Mieter", "email": "pk@example.de"}).json()
    mv = client.post("/api/mietverhaeltnisse", json={"objekt_id": o["id"], "beginn": "2026-01-01", "grundmiete": "1200",
                                                     "nebenkosten_vz": "180", "mieter": [{"kontakt_id": k["id"]}]}).json()
    return o, k, mv


# ------------------------------------------------------------------ Schutz
def test_tests_schreiben_nie_nach_share_reimora(data_dir):
    assert not str(config.data_dir()).startswith("/share/reimora")
    assert not str(config.db_path()).startswith("/share/reimora")
    assert not str(config.anhaenge_dir()).startswith("/share/reimora")
    assert not str(config.backup_dir()).startswith("/share/reimora")


def test_basis_datenverzeichnis_der_suite_ist_temp():
    import os
    assert not os.environ["REIMORA_DATA_DIR"].startswith("/share/reimora")


# ------------------------------------------------------------------ Suche
def test_suche_findet_kontakte_objekte_mietverhaeltnisse_und_zieht_nach(client):
    o, k, mv = stamm(client)
    def typen(q):
        return {(x["typ"], x["id"]) for x in client.get("/api/suche", params={"q": q}).json()}
    assert ("kontakt", k["id"]) in typen("Krüger")
    assert ("mietverhaeltnis", mv["id"]) in typen("Krüger")          # Mieter-Name steckt im Mietverhältnis
    assert ("objekt", o["id"]) in typen("Hauptstr")
    assert ("mietverhaeltnis", mv["id"]) in typen("Hauptstr")       # Objekt-Adresse auch
    # Umbenennen zieht Kontakt, Mietverhältnis nach; kein Geistertreffer
    assert client.put(f"/api/kontakte/{k['id']}", json={"name": "Meier, Pascal"}).status_code == 200
    assert typen("Krüger") == set()
    assert ("kontakt", k["id"]) in typen("Meier") and ("mietverhaeltnis", mv["id"]) in typen("Meier")
    assert client.put(f"/api/objekte/{o['id']}", json={"adresse": "Nebenweg 9"}).status_code == 200
    assert typen("Hauptstr") == set() and ("objekt", o["id"]) in typen("Nebenweg")


def test_kontakt_umbenennen_zieht_mieternamen_im_mietverhaeltnis_nach(client):
    o, k, mv = stamm(client)
    assert client.get(f"/api/mietverhaeltnisse/{mv['id']}").json()["mieter"] == "Pascal"
    client.put(f"/api/kontakte/{k['id']}", json={"name": "Meier, Paul"})
    d = client.get(f"/api/mietverhaeltnisse/{mv['id']}").json()
    assert d["mieter"] == "Paul" and d["mieter_namen"] == ["Meier, Paul"]


def test_suche_ticket_und_buchungstreffer_bleiben(client):
    t = client.post("/api/vorgaenge", json={"titel": "Heizung kalt"}).json()
    client.post("/api/zahlungen", json={"verwendung": "Heizungswartung", "betrag": "50", "datum_zahlung": "2026-03-01",
                                         "bezahlt": "ja", "steuerart": "Sofort", "kategorie": "Reparatur"})
    r = client.get("/api/suche", params={"q": "Heizung"}).json()
    assert {x["typ"] for x in r} >= {"vorgang", "zahlung"}
    assert [v["id"] for v in client.get("/api/vorgaenge", params={"q": "Heizung"}).json()] == [t["id"]]


def test_suche_index_wird_beim_start_nachgezogen(client, data_dir):
    stamm(client)
    c = db.connect()
    try:
        c.execute("DELETE FROM suche WHERE typ IN ('kontakt','objekt','mietverhaeltnis')")
        assert suche.sicherstellen(c) is True
        assert suche.sicherstellen(c) is False
        assert {r["typ"] for r in c.execute("SELECT DISTINCT typ FROM suche")} >= {"kontakt", "objekt", "mietverhaeltnis"}
    finally:
        c.close()


def test_ausgeblendeter_kontakt_nicht_im_index(client, data_dir):
    k = client.post("/api/kontakte", json={"name": "Zeta Handwerk", "rolle": "Handwerker"}).json()
    c = db.connect()
    try:
        c.execute("UPDATE kontakt SET ausgeblendet=1 WHERE id=?", (k["id"],))
        suche.reindex_kontakt(c, k["id"])
    finally:
        c.close()
    assert client.get("/api/suche", params={"q": "Zeta"}).json() == []


# ------------------------------------------------------------------ Daten (Detail, Pflege)
def test_kontakt_und_objekt_detail_mit_verknuepfungen(client):
    o, k, mv = stamm(client)
    t = client.post("/api/vorgaenge", json={"titel": "Rauchmelder", "kontakt_id": k["id"], "objekt_id": o["id"]}).json()
    kd = client.get(f"/api/kontakte/{k['id']}").json()
    assert kd["name"] == "Krüger, Pascal" and [m["id"] for m in kd["mietverhaeltnisse"]] == [mv["id"]]
    assert kd["mietverhaeltnisse"][0]["aktiv"] is True and [x["id"] for x in kd["tickets"]] == [t["id"]]
    od = client.get(f"/api/objekte/{o['id']}").json()
    assert [m["id"] for m in od["mietverhaeltnisse"]] == [mv["id"]] and [x["id"] for x in od["tickets"]] == [t["id"]]
    assert client.get("/api/kontakte/999").status_code == 404 and client.get("/api/objekte/999").status_code == 404


def test_kontakt_objekt_pflege_form_und_fehler(client):
    k = client.post("/api/kontakte", json={"name": " Elektro Brandt ", "rolle": "Handwerker", "telefon": ""}).json()
    assert k["name"] == " Elektro Brandt ".strip() or k["name"].strip() == "Elektro Brandt"
    assert k["telefon"] is None and k["rolle"] == "Handwerker"
    assert client.post("/api/kontakte", json={"name": "  "}).status_code == 422
    assert client.put(f"/api/kontakte/{k['id']}", json={"rolle": ""}).status_code == 422
    r = client.put(f"/api/kontakte/{k['id']}", json={"telefon": "0170 1", "grund": "Nummer"}).json()
    assert r["telefon"] == "0170 1" and r["rolle"] == "Handwerker"
    assert client.post("/api/objekte", json={"bezeichnung": "X", "typ": "kaputt"}).status_code == 422
    assert client.post("/api/objekte", json={"bezeichnung": "X", "typ": ""}).json()["typ"] == "vermietet"


def test_uebersicht_liefert_dashboard_felder(client):
    o, k, mv = stamm(client)
    u = client.get("/api/uebersicht").json()
    m = u["mietverhaeltnisse"][0]
    assert m["aktiv"] is True and m["beginn"] == "2026-01-01" and m["faellig_tag"] and "heute" in u
    assert "offen_gesamt" in u["vorgaenge"]


# ------------------------------------------------------------------ Vorschläge (A-091)
def test_zahlungen_vorschlaege(client):
    for verw, emp, kat, st, d in (("Sanitär Reparatur", "Meyer", "Reparatur", "Sofort", "2026-03-01"),
                                  ("Hausgeld Dezember", "WEG Nord", "Hausgeld", "Sofort", "2026-12-04"),
                                  ("Sanitär Reparatur", "Meyer GmbH", "Reparatur", "Sofort", "2026-05-01")):
        assert client.post("/api/ausgaben", json={"verwendung": verw, "betrag": "10", "kategorie": kat, "steuerart": st,
                                                  "datum_zahlung": d, "bezahlt": "ja", "empfaenger": emp}).status_code == 200
    r = client.get("/api/zahlungen/vorschlaege")
    assert r.status_code == 200                                    # Route kollidiert nicht mit /zahlungen/{zid}
    v = r.json()
    assert v["verwendungen"].count("Sanitär Reparatur") == 1 and set(v["verwendungen"]) == {"Sanitär Reparatur", "Hausgeld Dezember"}
    assert "Meyer" in v["empfaenger"] and "WEG Nord" in v["empfaenger"]
    assert v["letzte"]["verwendung"] == "Hausgeld Dezember" and v["letzte"]["steuerart"] == "Sofort"
    assert v["vorlagen"]["Sanitär Reparatur"]["empfaenger"] == "Meyer GmbH"      # jüngste Buchung zur Verwendung
    assert "Reparatur" in v["kategorien_ausgabe"] and "Sofort" in v["steuerarten"]


def test_vorschlaege_ohne_buchungen_und_ohne_storno(client):
    v = client.get("/api/zahlungen/vorschlaege").json()
    assert v["verwendungen"] == [] and v["letzte"] is None
    z = client.post("/api/ausgaben", json={"verwendung": "Falsch", "betrag": "5", "kategorie": "Sonstiges", "steuerart": "Sofort",
                                           "datum_zahlung": "2026-02-01", "bezahlt": "ja"}).json()
    assert client.post(f"/api/zahlungen/{z['id']}/storno", json={"grund": "Irrtum"}).status_code == 200
    assert client.get("/api/zahlungen/vorschlaege").json()["verwendungen"] == []


# ------------------------------------------------------------------ Ticket mit Anhang in einem Schritt (A-094)
def test_ticket_mit_foto_in_einem_schritt(client, data_dir):
    r = client.post("/api/vorgaenge", data={"titel": "Wasserfleck", "kategorie": "Schaden", "tags": "feucht, akut"},
                    files=[("datei", ("fleck.jpg", io.BytesIO(JPG), "image/jpeg")),
                           ("datei", ("brief.pdf", io.BytesIO(PDF), "application/pdf"))])
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["titel"] == "Wasserfleck" and t["tags"] == ["akut", "feucht"] and len(t["eintraege"]) == 1
    assert sorted(a["dateiname"] for a in t["eintraege"][0]["anhaenge"]) == ["brief.pdf", "fleck.jpg"]
    aid = t["eintraege"][0]["anhaenge"][0]["id"]
    assert client.get(f"/api/anhaenge/{aid}").status_code == 200
    assert len(list(config.anhaenge_dir().glob("*.jpg"))) == 1
    # Suche findet das Ticket weiter
    assert any(x["typ"] == "vorgang" for x in client.get("/api/suche", params={"q": "Wasserfleck"}).json())


def test_ticket_ohne_datei_bleibt_json_und_multipart_ohne_datei_geht(client):
    assert client.post("/api/vorgaenge", json={"titel": "Nur JSON"}).json()["eintraege"] == []
    r = client.post("/api/vorgaenge", data={"titel": "Nur Formular", "kontakt_id": ""})
    assert r.status_code == 200 and r.json()["eintraege"] == []


def test_ticket_mit_ungueltiger_datei_legt_nichts_an(client, data_dir):
    r = client.post("/api/vorgaenge", data={"titel": "Kaputt"},
                    files=[("datei", ("ok.jpg", io.BytesIO(JPG), "image/jpeg")),
                           ("datei", ("boese.exe", io.BytesIO(b"MZ"), "application/octet-stream"))])
    assert r.status_code == 422
    assert client.get("/api/vorgaenge").json() == []
    assert list(config.anhaenge_dir().glob("*")) == []                # erste Datei wieder entfernt
    c = db.connect()
    try:
        assert c.execute("SELECT COUNT(*) FROM dokument").fetchone()[0] == 0
    finally:
        c.close()


def test_ticket_ohne_titel_mit_datei_speichert_keine_datei(client, data_dir):
    r = client.post("/api/vorgaenge", data={"titel": ""}, files=[("datei", ("a.jpg", io.BytesIO(JPG), "image/jpeg"))])
    assert r.status_code == 422 and list(config.anhaenge_dir().glob("*")) == []


def test_anhang_am_eintrag_loeschen_mit_grund(client, data_dir):
    t = client.post("/api/vorgaenge", data={"titel": "Foto"}, files=[("datei", ("a.jpg", io.BytesIO(JPG), "image/jpeg"))]).json()
    aid = t["eintraege"][0]["anhaenge"][0]["id"]
    assert client.request("DELETE", f"/api/anhaenge/{aid}", json={"grund": ""}).status_code == 422
    assert client.request("DELETE", f"/api/anhaenge/{aid}", json={"grund": "aus UI"}).json()["datei_entfernt"] is True
    d = client.get(f"/api/vorgaenge/{t['id']}").json()
    assert d["eintraege"][0]["anhaenge"] == [] and list(config.anhaenge_dir().glob("*.jpg")) == []


# ------------------------------------------------------------------ MCP
def mcp_call(client, name, arguments, fehler=False):
    r = client.post("/mcp", headers={"Authorization": f"Bearer {TOKEN}"}, json={
        "jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
    j = r.json()
    if fehler:
        assert "error" in j or j["result"]["isError"], (name, j)
        return j
    assert "result" in j and j["result"]["isError"] is False, (name, j)
    return json.loads(j["result"]["content"][0]["text"])


@pytest.fixture
def mcp(client):
    """Client ohne App-Login (nur MCP-Token) — die App-Session wird gelöscht."""
    c = client
    c.cookies.clear()
    return c


def test_mcp_stammdaten_kette(mcp):
    k = mcp_call(mcp, "kontakt_neu", {"name": "Elektro Brandt", "rolle": "Handwerker", "telefon": "040 1"})
    assert k["ok"] and k["id"]
    mcp_call(mcp, "kontakt_aendern", {"id": k["id"], "email": "e@example.de", "grund": "Test"})
    o = mcp_call(mcp, "objekt_neu", {"bezeichnung": "Haus 1", "adresse": "Weg 3"})
    mcp_call(mcp, "objekt_aendern", {"id": o["id"], "keller": "K1", "grund": "Test"})
    m = mcp_call(mcp, "kontakt_neu", {"name": "Mieter Eins", "rolle": "Mieter"})
    mv = mcp_call(mcp, "mietverhaeltnis_neu", {"objekt_id": o["id"], "beginn": "2026-01-01", "mieter_kontakt_ids": [m["id"]],
                                                "mitbewohner": [{"name": "Kind", "verhaeltnis": "Kind"}], "grundmiete": "1.000,00",
                                                "nebenkosten_vz": "150"})
    assert mv["ok"] and mv["sollstellungen"] > 0
    mcp_call(mcp, "mietverhaeltnis_aendern", {"id": mv["id"], "notiz": "Hund", "faellig_tag": 3, "grund": "Test"})
    m2 = mcp_call(mcp, "kontakt_neu", {"name": "Mieter Zwei", "rolle": "Mieter"})
    p = mcp_call(mcp, "person_neu", {"mietverhaeltnis_id": mv["id"], "rolle": "Mieter", "kontakt_id": m2["id"]})
    assert p["personen"] == 3
    c = db.connect()
    try:
        pid = c.execute("SELECT id FROM mietverhaeltnis_person WHERE name='Kind'").fetchone()[0]
    finally:
        c.close()
    mcp_call(mcp, "person_aendern", {"mietverhaeltnis_id": mv["id"], "person_id": pid, "verhaeltnis": "Sohn", "grund": "Test"})
    r_p = mcp_call(mcp, "person_loeschen", {"mietverhaeltnis_id": mv["id"], "person_id": pid, "grund": "ausgezogen"})
    assert r_p["ok"] and r_p["id"] == pid
    a = mcp_call(mcp, "mietanpassung_neu", {"mietverhaeltnis_id": mv["id"], "ab_monat": "2026-07", "grundmiete": "1100", "grund": "Erhöhung"})
    assert a["ok"]
    s = mcp_call(mcp, "sollstellung_neu", {"mietverhaeltnis_id": mv["id"], "bis": "2027-12"})
    assert s["ok"] and s["sollstellungen"] is not None
    # 0.11.0 (W0): faelligkeitstag_setzen entfällt — stattdessen Wertelisten-Pflege über MCP
    neu_wl = mcp_call(mcp, "werteliste_neu", {"liste": "zahlung_kategorie", "text": "MCP-Kategorie", "gilt_fuer": "beide"})
    assert neu_wl["ok"] and neu_wl["text"] == "MCP-Kategorie"
    wl = mcp_call(mcp, "wertelisten", {})
    assert any(e["text"] == "MCP-Kategorie" for e in wl["zahlung_kategorie"])
    # Änderungsverlauf trägt wer=mcp
    c = db.connect()
    try:
        wer = {r["wer"] for r in c.execute("SELECT wer FROM aenderung WHERE tabelle IN ('kontakt','objekt','mietverhaeltnis')")}
        assert wer == {"mcp"}
    finally:
        c.close()
    # Suche über MCP kennt die neuen Typen
    typen = {x["typ"] for x in mcp_call(mcp, "suche", {"q": "Brandt"})["daten"]}
    assert typen == {"kontakt"}
    assert {"mietverhaeltnis", "kontakt"} <= {x["typ"] for x in mcp_call(mcp, "suche", {"q": "Mieter"})["daten"]}


def test_mcp_buchungen_tickets_anhang(mcp, client):
    z = mcp_call(mcp, "zahlung_neu", {"verwendung": "MCP Kauf", "betrag": "49,90", "kategorie": "Reparatur", "steuerart": "Sofort",
                                       "datum_zahlung": "2026-04-01"})
    assert z["ok"] and z["betrag"]
    mcp_call(mcp, "zahlung_aendern", {"id": z["id"], "notiz": "Quittung", "grund": "Nachtrag"})
    mcp_call(mcp, "zahlung_ausblenden", {"id": z["id"], "grund": "doppelt"})
    assert mcp_call(mcp, "zahlung_wiederherstellen", {"id": z["id"]})["status"] == "aktiv"
    st = mcp_call(mcp, "zahlung_storno", {"id": z["id"], "grund": "Irrtum"})
    assert st["storno_id"] and st["storno_id"] != z["id"]

    t = mcp_call(mcp, "vorgang_neu", {"titel": "MCP Ticket"})
    e = mcp_call(mcp, "eintrag_neu", {"vorgang_id": t["id"], "text": "alt"})
    assert mcp_call(mcp, "eintrag_aendern", {"id": e["id"], "text": "neu", "grund": "Tippfehler"})["vorgang_id"] == t["id"]
    s = mcp_call(mcp, "vorgang_status_setzen", {"id": t["id"], "status": "erledigt", "grund": "fertig"})
    assert s["status"] == "erledigt" and s["nummer"]
    mcp_call(mcp, "vorgang_status_setzen", {"id": t["id"], "status": "kaputt"}, fehler=True)

    # Anhang löschen: Upload nur über die App, Löschen per MCP mit Grund
    assert client.post("/api/login", json={"passwort": PW}).status_code == 200
    t2 = client.post("/api/vorgaenge", data={"titel": "Mit Foto"}, files=[("datei", ("a.jpg", io.BytesIO(JPG), "image/jpeg"))]).json()
    aid = t2["eintraege"][0]["anhaenge"][0]["id"]
    client.cookies.clear()
    mcp_call(mcp, "anhang_loeschen", {"id": aid}, fehler=True)                      # Grund fehlt (Pflichtfeld)
    mcp_call(mcp, "anhang_loeschen", {"id": aid, "grund": ""}, fehler=True)         # leerer Grund
    assert mcp_call(mcp, "anhang_loeschen", {"id": aid, "grund": "falsches Foto"})["datei_entfernt"] is True
    c = db.connect()
    try:
        assert c.execute("SELECT wer FROM aenderung WHERE aktion='gelöscht' AND tabelle='dokument'").fetchone()[0] == "mcp"
    finally:
        c.close()


def test_mcp_zuordnung_setzen(mcp, client):
    assert client.post("/api/login", json={"passwort": PW}).status_code == 200
    o, k, mv = stamm(client)
    ein = client.post("/api/mieteingaenge", json={"datum": "2026-02-03", "betrag": "50", "mietverhaeltnis_id": mv["id"]}).json()
    soll = client.get(f"/api/mietverhaeltnisse/{mv['id']}/abgleich").json()["zeilen"][1]
    client.cookies.clear()
    mcp_call(mcp, "zuordnung_setzen", {"zahlung_id": ein["id"], "zuordnungen": [{"sollstellung_id": soll["id"], "betrag_cent": 1000}]}, fehler=True)   # grund fehlt
    r = mcp_call(mcp, "zuordnung_setzen", {"zahlung_id": ein["id"], "zuordnungen": [{"sollstellung_id": soll["id"], "betrag_cent": 1000}], "grund": "Abgleich"})
    assert r == {"ok": True, "id": ein["id"], "zuordnungen": 1}
    mcp_call(mcp, "zuordnung_setzen", {"zahlung_id": ein["id"], "zuordnungen": ["kein objekt"], "grund": "t"}, fehler=True)
    mcp_call(mcp, "zuordnung_setzen", {"zahlung_id": ein["id"], "zuordnungen": [{"sollstellung_id": soll["id"], "betrag_cent": 99999999}], "grund": "t"}, fehler=True)


def test_mcp_fehlerfaelle_und_validierung(mcp):
    mcp_call(mcp, "kontakt_neu", {"rolle": "Mieter"}, fehler=True)                   # Pflichtfeld name
    mcp_call(mcp, "kontakt_neu", {"name": "X", "unbekannt": 1}, fehler=True)
    mcp_call(mcp, "kontakt_aendern", {"id": 999, "name": "Y"}, fehler=True)
    mcp_call(mcp, "objekt_neu", {"bezeichnung": "O", "typ": "kaputt"}, fehler=True)
    mcp_call(mcp, "mietverhaeltnis_neu", {"objekt_id": 1, "beginn": "2026-01-01", "mieter_kontakt_ids": "1"}, fehler=True)
    mcp_call(mcp, "mietverhaeltnis_neu", {"objekt_id": 1, "beginn": "2026-01-01", "mieter_kontakt_ids": []}, fehler=True)
    mcp_call(mcp, "zahlung_ausblenden", {"id": 1}, fehler=True)
    mcp_call(mcp, "zahlung_aendern", {"id": 1, "notiz": "x"}, fehler=True)           # Grund Pflicht
    mcp_call(mcp, "werteliste_loeschen", {"id": 999999}, fehler=True)                # unbekannter Eintrag
    mcp_call(mcp, "werteliste_neu", {"liste": "gibtsnicht", "text": "X"}, fehler=True)


def test_mcp_schreibwerkzeuge_ohne_token_abgelehnt(client):
    client.cookies.clear()
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                  "params": {"name": "kontakt_neu", "arguments": {"name": "Böse"}}})
    assert r.status_code == 401
    client.post("/api/login", json={"passwort": PW})
    assert client.get("/api/kontakte").json() == []


def test_beschreibungen_nennen_tickets_und_pflichtfelder(mcp):
    r = mcp.post("/mcp", headers={"Authorization": f"Bearer {TOKEN}"}, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tools = {t["name"]: t for t in r.json()["result"]["tools"]}
    assert "Tickets" in tools["vorgang_neu"]["description"] and "Ticket" in tools["vorgang_status_setzen"]["description"]
    assert tools["anhang_loeschen"]["inputSchema"]["required"] == ["id", "grund"]
    assert "20 MB" in tools["anhang_loeschen"]["description"]
    assert all(t["description"].strip() for t in tools.values())


# ------------------------------------------------------------------ Service-Worker
def test_service_worker_cache_dateien_existieren():
    """Jede Datei in FILES muss unter static/ liegen, sonst scheitert cache.addAll() und der SW installiert nicht."""
    import re
    from pathlib import Path
    static = Path(__file__).resolve().parent.parent / "reimora" / "static"
    sw = (static / "sw.js").read_text(encoding="utf-8")
    dateien = re.search(r"const FILES = \[(.*?)\];", sw, re.S).group(1)
    pfade = re.findall(r'"([^"]*)"', dateien)
    assert len(pfade) >= 8 and "/" in pfade
    fehlen = [p for p in pfade if p != "/" and not (static / p.lstrip("/")).is_file()]
    assert fehlen == []
    assert "/index.html" not in pfade and (static / "index.html").is_file()   # "/" wird von der App ausgeliefert
