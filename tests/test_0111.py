"""A-124 (0.11.1): Buchungskategorien sind seit 0.11.0 pflegbar — interne Pfade dürfen nicht am
festen Text „Miete“/„Hausgeld“ hängen. Probe: „Miete“ → „Wohnungsmiete“, „Hausgeld“ →
„Hausgeld HH“ umbenennen; danach müssen Mieteingang-Formular, Mieteingang bestätigen,
WEG-Zahlung, Listenfilter (?kategorie=) und MCP-Zahlung weiter funktionieren. Unbekannter
Filtertext (alte Links/Bookmarks) liefert eine leere Liste statt Fehler."""
from app import config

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


def _login(client):
    assert client.post("/api/login", json={"passwort": PW}).status_code == 200
    return client


def _basis(c):
    o = c.post("/api/objekte", json={"bezeichnung": "Whg 20"}).json()
    k = c.post("/api/kontakte", json={"name": "Krüger, Pascal", "rolle": "Mieter"}).json()
    m = c.post("/api/mietverhaeltnisse", json={"objekt_id": o["id"], "mieter": [{"kontakt_id": k["id"]}],
                                               "beginn": "2026-06-01", "grundmiete": "1200", "stellplatz": "50",
                                               "kueche": "75", "nebenkosten_vz": "180"}).json()
    return m


def _umbenennen(c):
    wl = c.get("/api/wertelisten").json()
    ids = {e["text"]: e["id"] for e in wl["zahlung_kategorie"]}
    assert c.put(f"/api/wertelisten/{ids['Miete']}", json={"text": "Wohnungsmiete"}).status_code == 200
    assert c.put(f"/api/wertelisten/{ids['Hausgeld']}", json={"text": "Hausgeld HH"}).status_code == 200


def test_kategorie_umbenannt_mieteingang_bestaetigen_weg_filter(client):
    c = _login(client)
    m = _basis(c)
    _umbenennen(c)

    # 1) Mieteingang bestätigen (Monatsvorgang) — Positionen hängen an der Sollstellungs-Art, nicht am Kategorietext
    periode = "2026-12"
    pos = c.get(f"/api/mieteingang/{m['id']}/{periode}").json()["positionen"]
    r = c.post("/api/mieteingang/bestaetigen",
               json={"mietverhaeltnis_id": m["id"], "periode": periode, "datum": "2026-12-05",
                     "positionen": [{"sollstellung_id": p["id"], "betrag": f"{p['rest_cent'] / 100:.2f}"} for p in pos]})
    assert r.status_code == 200, r.text
    det = c.get(f"/api/zahlungen/{r.json()['id']}").json()
    assert det["kategorie"] == "Wohnungsmiete" and det["kategorie_schluessel"] == "miete"

    # 2) Mieteingang-Formular: Buchung trägt den neuen Text, intern den Schlüssel miete
    z = c.post("/api/mieteingaenge",
               json={"datum": "2026-12-03", "betrag": "1505", "mietverhaeltnis_id": m["id"]}).json()
    assert z["kategorie"] == "Wohnungsmiete" and z["kategorie_schluessel"] == "miete"
    assert z["richtung"] == "Einnahme" and z["betrag_cent"] == -150500

    # 3) Listenfilter: neuer Text findet die Buchung, alter Text liefert leer statt Fehler
    neu = c.get("/api/zahlungen?jahr=2026&kategorie=Wohnungsmiete").json()
    assert neu and all(x["kategorie"] == "Wohnungsmiete" for x in neu)
    alt = c.get("/api/zahlungen?jahr=2026&kategorie=Miete")
    assert alt.status_code == 200 and alt.json() == []
    assert c.get("/api/auswertung/2026").status_code == 200       # Jahreswerte laufen über kategorie_id weiter

    # 4) WEG-Zahlung nach Umbenennen von „Hausgeld“
    k = c.post("/api/kontakte", json={"name": "Verwaltung Süd", "rolle": "Verwalter"}).json()
    w = c.post("/api/wege", json={"bezeichnung": "WEG Musterweg 1", "anschrift": "Musterweg 1, 12345 Stadt",
                                  "beginn": "2026-01-01", "verwaltung_kontakt_id": k["id"],
                                  "einheiten": [{"bezeichnung": "Wohnung Nr. 20", "nummer": "20", "anteil_tsd": "62",
                                                 "hausgeld": "299,00", "ruecklage": "37,18"}]}).json()
    soll = c.get(f"/api/wege/{w['id']}/soll/2026-12").json()["einheiten"]
    r = c.post("/api/wege/zahlung", json={"weg_id": w["id"], "periode": "2026-12", "datum": "2026-12-05",
        "einheiten": [{"einheit_id": e["weg_einheit_id"], "hausgeld": e["hausgeld"].rstrip(" €").replace(".", ""),
                       "ruecklage": e["ruecklage"].rstrip(" €").replace(".", "")} for e in soll]})
    assert r.status_code == 200, r.text
    hg = [b for b in r.json()["buchungen"] if b["art"] == "Hausgeld"][0]
    zhg = c.get(f"/api/zahlungen/{hg['id']}").json()
    assert zhg["kategorie"] == "Hausgeld HH" and zhg["kategorie_schluessel"] == "hausgeld"


def test_kategorie_umbenannt_mcp_und_reparatur_schluessel(client, data_dir, monkeypatch):
    monkeypatch.setenv("REIMORA_OPT_MCP_TOKEN", "mcp-test-token")
    from app import mcp as mcp_mod
    mcp_mod._rate.clear()
    c = _login(client)
    m = _basis(c)
    wl = c.get("/api/wertelisten").json()
    ids = {e["text"]: e["id"] for e in wl["zahlung_kategorie"]}
    assert c.put(f"/api/wertelisten/{ids['Miete']}", json={"text": "Wohnungsmiete"}).status_code == 200

    # MCP-Werkzeuge laufen über denselben Pfad (erfassung.mieteingang)
    c.cookies.clear()
    import json
    r = c.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 7, "method": "tools/call",
        "params": {"name": "mieteingang_neu",
                   "arguments": {"datum": "2026-12-03", "betrag": "1505", "mietverhaeltnis_id": m["id"]}}})
    assert r.status_code == 200 and not r.json()["result"]["isError"], r.text
    z = json.loads(r.json()["result"]["content"][0]["text"])
    assert z["kategorie"] == "Wohnungsmiete" and z["kategorie_schluessel"] == "miete"

    # Reparatur hat seit 0.11.1 einen Schlüssel (Icon-Wahl im Frontend, A-124)
    from app import db
    conn = db.connect()
    try:
        assert conn.execute("SELECT schluessel FROM werteliste WHERE liste='zahlung_kategorie' AND text='Reparatur'"
                            ).fetchone()[0] == "reparatur"
    finally:
        conn.close()


def test_keine_festen_kategorietexte_im_backend():
    """\"kategorie\": \"<Text>\" im Backend wäre nach dem Umbenennen (0.11.0, pflegbar) kaputt —
    interne Pfade geben den Schlüssel mit (kategorie_schluessel). Statische Prüfung wie der
    €-Test aus 0.10.3, über alle reimora/app/*.py. Ausnahmen: wertelisten.py (Seed) und
    Migrationen (db.py, migrations/) — dort stehen Texte definitionsgemäß drin."""
    import re
    import glob
    from pathlib import Path
    dateien = glob.glob(str(Path(__file__).resolve().parent.parent / "reimora" / "app" / "*.py"))
    assert len(dateien) >= 15
    for f in dateien:
        name = Path(f).name
        if name in ("wertelisten.py", "db.py"):
            continue
        src = Path(f).read_text(encoding="utf-8")
        treffer = re.findall(r'"kategorie":\s*"[^"]+"', src)
        assert not treffer, f"{name}: feste Kategorietexte ({treffer}) — kategorie_schluessel statt Text"
