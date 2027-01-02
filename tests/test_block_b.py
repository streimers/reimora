"""0.10.0/0.10.1 (Block B): Monatsvorgänge — Mieteingang bestätigen (B2), WEG-Eintrag mit Einheiten,
Ereignissen und WEG-Zahlung (B4/B5), Soll-Horizont ein Monat (B1), Vorgangs-Sperren (A7),
Verlauf (B6), MCP-Werkzeuge (B7); 0.10.1: Buchungsansicht Miete (B3), WEG-Teilzahlung (N2),
Soll-Feld Monatsansicht (N3). Läuft nur auf der Temp-DB der Fixtures — echte Daten bleiben unberührt."""
import pytest

PW = "test-passwort-123"


@pytest.fixture
def mcp_client(data_dir, monkeypatch):
    monkeypatch.setenv("REIMORA_OPT_MCP_TOKEN", "mcp-test-token")
    from fastapi.testclient import TestClient
    from app import mcp as _mcp
    _mcp._rate.clear()
    from app.main import app
    with TestClient(app, base_url="http://testserver") as client:
        yield client


@pytest.fixture
def client(data_dir):
    from fastapi.testclient import TestClient
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as c:
        yield c


@pytest.fixture
def c(client):
    assert client.post("/api/login", json={"passwort": PW}).status_code == 200
    return client


def _mv(c, beginn="2026-06-01"):
    o = c.post("/api/objekte", json={"bezeichnung": "Whg 20"}).json()
    k = c.post("/api/kontakte", json={"name": "Krüger, Pascal", "rolle": "Mieter"}).json()
    m = c.post("/api/mietverhaeltnisse", json={"objekt_id": o["id"], "mieter": [{"kontakt_id": k["id"]}], "beginn": beginn,
                                               "grundmiete": "1200", "stellplatz": "50", "kueche": "75", "nebenkosten_vz": "180"}).json()
    return {"objekt": o, "kontakt": k, "mv": m}


def _positionen(c, mv_id, periode):
    return c.get(f"/api/mieteingang/{mv_id}/{periode}").json()["positionen"]


def _weg(c, client_kontakt=None):
    from app import config
    body = {"bezeichnung": "WEG Musterweg 1", "anschrift": "Musterweg 1, 12345 Stadt", "beginn": "2026-01-01",
            "einheiten": [{"bezeichnung": "Wohnung Nr. 20", "nummer": "20", "anteil_tsd": "62",
                           "hausgeld": "299,00", "ruecklage": "37,18"},
                          {"bezeichnung": "Tiefgarage Nr. 44", "nummer": "44", "anteil_tsd": "6",
                           "hausgeld": "38,00", "ruecklage": "4,73"}]}
    if client_kontakt:
        body["verwaltung_kontakt_id"] = client_kontakt["id"]
    return c.post("/api/wege", json=body).json()


# ---------------------------------------------------------------- B1: Soll-Horizont + Aufräumen
def test_b1_horizont_ein_monat(c):
    from app import config
    m = _mv(c)["mv"]
    heute = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/mietverhaeltnisse/{m['id']}").json()
    perioden = sorted({z["periode"] for z in c.get(f"/api/mietverhaeltnisse/{m['id']}/abgleich").json()["zeilen"]})
    assert perioden[-1] <= _naechster_monat(heute)                     # laufender + Folgemonat, nie mehr


def _naechster_monat(p):
    j, m = int(p[:4]), int(p[5:7])
    return f"{j + m // 12}-{(m % 12) + 1:02d}"


def test_b1_ueberzaehlige_zeilen_werden_ausgeblendet(conn):
    from datetime import date
    from app import core
    conn.execute("INSERT INTO objekt(bezeichnung) VALUES ('Whg 21')")
    conn.execute("INSERT INTO kontakt(name,rolle_id) "
                 "SELECT 'Mieter B', (SELECT id FROM werteliste WHERE liste='kontakt_rolle' AND schluessel='mieter')")
    cur = conn.execute("INSERT INTO mietverhaeltnis(objekt_id,mieter_kontakt_id,beginn,grundmiete_cent,stellplatz_cent,kueche_cent,"
                       "nebenkosten_vz_cent) VALUES (1,1,'2026-06-01',120000,5000,7500,18000)")
    mid = cur.lastrowid
    core.sollstellungen_erzeugen(conn, mid, bis="2027-06", heute=date(2026, 6, 15))   # alter Horizont simulieren: viele Monate
    gesamt = conn.execute("SELECT COUNT(*) FROM sollstellung WHERE mietverhaeltnis_id=? AND ausgeblendet=0", (mid,)).fetchone()[0]
    assert gesamt > 8                                                  # 2 Monate × 4 Arten reichen nicht
    r = core.sollstellungen_erzeugen(conn, mid, heute=date(2026, 9, 20))
    aktiv = conn.execute("SELECT COUNT(*) FROM sollstellung WHERE mietverhaeltnis_id=? AND ausgeblendet=0", (mid,)).fetchone()[0]
    assert aktiv == 5 * 4                                              # Jun–Okt bleiben, ab Nov ausgeblendet
    letzte = conn.execute("SELECT MAX(periode) FROM sollstellung WHERE mietverhaeltnis_id=? AND ausgeblendet=0", (mid,)).fetchone()[0]
    assert letzte == "2026-10"
    assert r["ausgeblendet"] > 0


# ---------------------------------------------------------------- B2: Mieteingang bestätigen
def test_b2_monat_vollstaendig_bestaetigen(c):
    from app import config
    m = _mv(c)["mv"]
    periode = config.heute().strftime("%Y-%m")
    pos = _positionen(c, m["id"], periode)
    assert len(pos) == 4 and all(p["rest_cent"] == p["soll_cent"] for p in pos)
    r = c.post("/api/mieteingang/bestaetigen", json={"mietverhaeltnis_id": m["id"], "periode": periode,
        "datum": config.heute().isoformat(), "grund": "Test",
        "positionen": [{"sollstellung_id": p["id"], "betrag": f"{p['soll_cent'] / 100:.2f}"} for p in pos]})
    assert r.status_code == 200, r.text
    z = r.json()
    assert z["zuordnungen"] == 4 and z["steuerjahr"] == config.heute().year and not z["offen"]
    det = c.get(f"/api/zahlungen/{z['id']}").json()
    assert det["richtung"] == "Einnahme" and det["kategorie"] == "Miete" and det["bezahlt"] == "ja"
    assert det["betrag_cent"] < 0                                       # Einnahmen negativ (Kostensicht)
    assert det["vorgangsbuchung"] is True
    assert len(det["zuordnungen"]) == 4
    # Offen-Liste: Monat ist weg
    offen = [x for x in c.get("/api/mieteingang/offen").json() if x["periode"] == periode]
    assert not offen


def test_b2_haken_weg_und_differenz(c):
    from app import config
    m = _mv(c)["mv"]
    periode = config.heute().strftime("%Y-%m")
    pos = {p["art"]: p for p in _positionen(c, m["id"], periode)}
    r = c.post("/api/mieteingang/bestaetigen", json={"mietverhaeltnis_id": m["id"], "periode": periode,
        "datum": config.heute().isoformat(),
        "positionen": [
            {"sollstellung_id": pos["Miete"]["id"], "betrag": "1000,00"},          # Teilzahlung, Rest bleibt offen
            {"sollstellung_id": pos["Stellplatz"]["id"], "haken": False, "grund": "Stellplatz entfällt"},   # Haken weg: Soll 0
            {"sollstellung_id": pos["Küche"]["id"], "betrag": "60,00", "akzeptiert": 1, "grund": "Minderung"},
            {"sollstellung_id": pos["Nebenkosten"]["id"], "betrag": "180,00"}]})
    assert r.status_code == 200, r.text
    monat = c.get(f"/api/mieteingang/{m['id']}/{periode}").json()
    by = {p["art"]: p for p in monat["positionen"]}
    assert by["Stellplatz"]["soll_cent"] == 0 and by["Stellplatz"]["manuell"] == 1
    assert by["Küche"]["soll_cent"] == 6000 and by["Küche"]["manuell"] == 1
    assert by["Miete"]["rest_cent"] > 0 and monat["offen"] is True   # Teilzahlung hält den Monat offen
    # Grund Pflicht bei Haken weg
    r2 = c.post("/api/mieteingang/bestaetigen", json={"mietverhaeltnis_id": m["id"], "periode": periode,
        "datum": config.heute().isoformat(),
        "positionen": [{"sollstellung_id": pos["Miete"]["id"], "haken": False}]})
    assert r2.status_code == 422


def test_b2_fremde_sollstellung_wird_abgelehnt(c):
    from app import config
    m1, m2 = _mv(c)["mv"], _mv(c, beginn="2026-07-01")["mv"]
    periode = config.heute().strftime("%Y-%m")
    pos = _positionen(c, m2["id"], periode)
    r = c.post("/api/mieteingang/bestaetigen", json={"mietverhaeltnis_id": m1["id"], "periode": periode,
        "datum": config.heute().isoformat(), "positionen": [{"sollstellung_id": pos[0]["id"]}]})
    assert r.status_code in (404, 422)


# ---------------------------------------------------------------- U-27/U-33
def test_u27_vorschlaege_alle_und_u33_differenz_zurueck(c):
    from app import config
    m = _mv(c)["mv"]
    periode = config.heute().strftime("%Y-%m")
    pos = {p["art"]: p for p in _positionen(c, m["id"], periode)}
    z = c.post("/api/ausgaben", json={"verwendung": "x", "betrag": "100", "kategorie": "Reparatur", "steuerart": "Sofort"}).json()  # Jahr erzeugen
    e = c.post("/api/mieteingaenge", json={"datum": config.heute().isoformat(), "betrag": "1000", "mietverhaeltnis_id": m["id"]}).json()
    v = c.get(f"/api/zahlungen/{e['id']}/vorschlaege?alle=1").json()
    assert len(v) == 4 and all(x["periode"] == periode for x in v)     # alle offenen Zeilen des Monats
    # U-33: differenz akzeptieren braucht gezahlten Teilbetrag, zurück stellt Vertragswert her
    sid = pos["Miete"]["id"]
    r = c.put(f"/api/sollstellungen/{sid}", json={"grund": "g", "differenz": "akzeptiert"})
    assert r.status_code == 422                                        # noch nichts zugeordnet
    c.post(f"/api/zahlungen/{e['id']}/zuordnung", json={"zuordnungen": [{"sollstellung_id": sid, "betrag_cent": 50000}]})
    r = c.put(f"/api/sollstellungen/{sid}", json={"grund": "Differenz akzeptiert", "differenz": "akzeptiert"})
    assert r.status_code == 200 and r.json()["soll_cent"] == 50000 and r.json()["manuell"] == 1
    r = c.put(f"/api/sollstellungen/{sid}", json={"grund": "zurück", "differenz": "zurueck"})
    assert r.status_code == 200 and r.json()["soll_cent"] == 120000 and r.json()["manuell"] == 0


# ---------------------------------------------------------------- B4: WEG-Eintrag, Einheiten, Ereignis-Wirkungen
def test_b4_weg_mit_einheiten_und_soll(c):
    from app import config
    w = _weg(c)
    assert w["einheiten"][0]["hausgeld"] == "299,00"
    heute = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{heute}").json()
    assert len(soll["einheiten"]) == 2
    e = soll["einheiten"][0]
    assert e["hausgeld_cent"] == 29900 and e["ruecklage_cent"] == 3718
    assert e["offen"] is True and e["bezahlt"] is False
    # Suche findet den WEG
    treffer = c.get("/api/suche?q=Musterweg").json()
    assert any(t["typ"] == "weg" and t["id"] == w["id"] for t in treffer)
    # Detail hat Verlauf und offene Monate
    det = c.get(f"/api/wege/{w['id']}").json()
    assert det["offene_monate"] and det["verlauf"] == det["verlauf"]


def test_b4_verwalterwechsel_und_wirtschaftsplan(c):
    from app import config
    k = c.post("/api/kontakte", json={"name": "Hausverwaltung Nord", "rolle": "Verwalter"}).json()
    w = _weg(c)
    # Verwalterwechsel schreibt am WEG-Eintrag, alt→neu im Verlauf
    r = c.post("/api/ereignisse", json={"weg_id": w["id"], "art": "Verwalterwechsel", "datum": "2026-06-30",
        "notiz": "Wechsel zur Nord", "verwaltung_kontakt_id": k["id"], "iban": "DE02120300000000202051", "bic": "BYLADEM1001",
        "kontoinhaber": "WEG Musterweg 1"})
    assert r.status_code == 200, r.text
    det = c.get(f"/api/wege/{w['id']}").json()
    assert det["verwaltung_kontakt_id"] == k["id"] and det["iban"] == "DE02120300000000202051"
    assert any(v["aktion"] == "Verwalterwechsel" for v in det["verlauf"])
    # Wirtschaftsplan: unbezahlte Zeilen werden angepasst, bezahlte gemeldet
    heute = config.heute()
    frueher = "2026-06" if heute.strftime("%Y-%m") > "2026-06" else None
    if frueher:
        alte = c.get(f"/api/wege/{w['id']}/soll/2026-06").json()["einheiten"][0]
        c.post("/api/wege/zahlung", json={"weg_id": w["id"], "periode": "2026-06", "datum": "2026-06-30",
            "einheiten": [{"einheit_id": alte["weg_einheit_id"], "hausgeld": "299,00", "ruecklage": "37,18"}]})
    r2 = c.post("/api/ereignisse", json={"weg_id": w["id"], "art": "Wirtschaftsplan", "datum": heute.isoformat(),
        "notiz": "Plan 2027", "ab_monat": heute.strftime("%Y-%m"),
        "einheiten": [{"einheit_id": w["einheiten"][0]["id"], "hausgeld": "310,00", "ruecklage": "40,00"},
                      {"einheit_id": w["einheiten"][1]["id"], "hausgeld": "40,00", "ruecklage": "5,00"}]})
    assert r2.status_code == 200, r2.text
    wirkung = r2.json().get("wirkung")
    assert wirkung and wirkung["angepasst"] >= 2                          # unbezahlte Zeilen ab diesem Monat
    soll = c.get(f"/api/wege/{w['id']}/soll/{heute.strftime('%Y-%m')}").json()["einheiten"][0]
    assert soll["hausgeld_cent"] == 31000 and soll["ruecklage_cent"] == 4000
    if frueher:                                                        # bezahlte Zeile vor ab_monat bleibt unverändert
        alt = c.get(f"/api/wege/{w['id']}/soll/2026-06").json()["einheiten"][0]
        assert alt["hausgeld_cent"] == 29900 and not any(a["periode"] == "2026-06" for a in wirkung["abweichung"])


def test_b4_objekt_jahresversammlung_bleibt(c):
    o = c.post("/api/objekte", json={"bezeichnung": "Haus"}).json()
    r = c.post("/api/ereignisse", json={"objekt_id": o["id"], "art": "Jahresversammlung", "datum": "2026-05-20"})
    assert r.status_code == 200


# ---------------------------------------------------------------- B5: WEG-Zahlung bestätigen + Storno-Regel
def test_b5_weg_zahlung_bestaetigen_und_storno_loesst_verknuepfung(c):
    from app import config
    k = c.post("/api/kontakte", json={"name": "Verwaltung Süd", "rolle": "Verwalter"}).json()
    w = _weg(c, client_kontakt=k)
    periode = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"]
    r = c.post("/api/wege/zahlung", json={"weg_id": w["id"], "periode": periode, "datum": config.heute().isoformat(),
        "einheiten": [{"einheit_id": e["weg_einheit_id"], "hausgeld": e["hausgeld"].rstrip(" €").replace(".", ""),
                       "ruecklage": e["ruecklage"].rstrip(" €").replace(".", "")} for e in soll]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert len([b for b in out["buchungen"] if b.get("art")]) == 4        # 2 Einheiten × Hausgeld + Rücklage
    hg = [b for b in out["buchungen"] if b["art"] == "Hausgeld"][0]
    rl = [b for b in out["buchungen"] if b["art"] == "Erhaltungsrücklage"][0]
    zhg = c.get(f"/api/zahlungen/{hg['id']}").json()
    zrl = c.get(f"/api/zahlungen/{rl['id']}").json()
    # 0.13.0 (A3): zweizeilig — Hausgeld ohne Rücklagenanteil (Sofort), Rücklage positiv ('keine')
    assert zhg["betrag_cent"] == 29900 - 3718 and zhg["steuerart"] == "Sofort"
    assert zrl["betrag_cent"] == 3718 and zrl["steuerart"] == "keine" and not zrl["weg_topf"]
    assert "Hausgeld Wohnung Nr. 20" in zhg["verwendung"] and "Erhaltungsrücklage Wohnung Nr. 20" in zrl["verwendung"]
    assert zhg["empfaenger"] == "WEG Musterweg 1" and "Wirtschaftsplan" in zhg["rechnungsnr"]   # 1.0.0 (WP7): Empfänger = WEG-Bezeichnung
    # Monat ist zu; zweite Zahlung wird abgelehnt
    assert not [x for x in c.get("/api/wege/offen").json() if x["periode"] == periode]
    r2 = c.post("/api/wege/zahlung", json={"weg_id": w["id"], "periode": periode, "datum": config.heute().isoformat(),
        "einheiten": [{"einheit_id": soll[0]["weg_einheit_id"]}]})
    assert r2.status_code == 422
    # A7: Vorgangsbuchung — bezahlt/kategorie/datum_zahlung gesperrt
    for feld, wert in (("bezahlt", "nein"), ("kategorie", "Sonstiges")):
        r3 = c.put(f"/api/zahlungen/{hg['id']}", json={feld: wert, "grund": "x"})
        assert r3.status_code == 422
    # Storno löst die Verknüpfung (beide IDs) — Monat wieder offen
    st = c.post(f"/api/zahlungen/{hg['id']}/storno", json={"grund": "Teststorno"})
    assert st.status_code == 200
    after = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"][0]
    assert after["bezahlt"] is False and after["offen"] is True
    assert [x for x in c.get("/api/wege/offen").json() if x["periode"] == periode]


def test_b5_haken_weg_braucht_grund(c):
    from app import config
    w = _weg(c)
    periode = config.heute().strftime("%Y-%m")
    e = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"][0]
    r = c.post("/api/wege/zahlung", json={"weg_id": w["id"], "periode": periode, "datum": config.heute().isoformat(),
        "einheiten": [{"einheit_id": e["weg_einheit_id"], "haken": False}]})
    assert r.status_code == 422
    r2 = c.post("/api/wege/zahlung", json={"weg_id": w["id"], "periode": periode, "datum": config.heute().isoformat(),
        "einheiten": [{"einheit_id": e["weg_einheit_id"], "haken": False, "grund": "Schuldet nichts"}]})
    assert r2.status_code == 200
    zeile = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"][0]
    assert zeile["hausgeld_cent"] == 0 and zeile["manuell"] == 1


# ---------------------------------------------------------------- B6: Verlauf in der App
def test_b6_verlauf_endpunkte(c):
    m = _mv(c)["mv"]
    r = c.get("/api/verlauf?tabelle=mietverhaeltnis&id=" + str(m["id"]))
    assert r.status_code == 200 and isinstance(r.json(), list) and r.json()
    assert c.get("/api/verlauf?tabelle=unsinn&id=1").status_code in (404, 422)


# ---------------------------------------------------------------- B7: MCP-Werkzeuge
def test_b7_mcp_weg_werkzeugkette(mcp_client):
    import json as _json
    def call(name, args):
        r = mcp_client.post("/mcp", headers={"X-Api-Key": "mcp-test-token"},
                            json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                  "params": {"name": name, "arguments": args}})
        body = r.json()
        return body.get("result") or {"content": [{"text": _json.dumps(body.get("error", {}))}], "isError": True}

    w = call("weg_neu", {"bezeichnung": "WEG Testweg", "beginn": "2026-01-01",
                         "einheiten": [{"bezeichnung": "Wohnung", "hausgeld": "299,00", "ruecklage": "37,18"}]})
    wid = w["structuredContent"]["id"] if "structuredContent" in w else _json.loads(w["content"][0]["text"])["id"]
    det = call("weg_detail", {"id": wid})
    text = det["content"][0]["text"] if "content" in det else ""
    assert "WEG Testweg" in _json.dumps(det)
    monat = call("weg_soll_monat", {"weg_id": wid, "periode": "2026-01"})
    assert "einheiten" in _json.dumps(monat)
    # Grund Pflicht beim Ändern
    fehler = call("weg_aendern", {"id": wid, "notiz": "neu"})
    assert fehler.get("isError") or "Grund" in _json.dumps(fehler)
    ok = call("weg_aendern", {"id": wid, "notiz": "neu", "grund": "Test"})
    assert "ok" in _json.dumps(ok)
    # Monatsvorgang über MCP — Haken weg (keine Buchung, nur Soll 0)
    soll = call("weg_soll_monat", {"weg_id": wid, "periode": "2026-01"})
    eid = None
    d = _json.loads(soll["content"][0]["text"]) if "content" in soll else soll
    eid = d["einheiten"][0]["weg_einheit_id"]
    r = call("weg_zahlung_bestaetigen", {"weg_id": wid, "periode": "2026-01", "datum": "2026-01-28",
        "einheiten": [{"einheit_id": eid, "haken": False, "grund": "Schuldet nichts"}]})
    assert "ok" in _json.dumps(r)
    assert call("weg_loeschen", {"id": wid, "grund": "Testbau"}).get("isError") is not True


# ---------------------------------------------------------------- 0.10.1/N2: WEG-Teilzahlung
def _weg_zahlung(c, wid, periode, eintraege):
    from app import config
    return c.post("/api/wege/zahlung", json={"weg_id": wid, "periode": periode,
                                             "datum": config.heute().isoformat(),
                                             "einheiten": eintraege})


def _soll_zeile(c, wid, periode, einheit_id):
    return [e for e in c.get(f"/api/wege/{wid}/soll/{periode}").json()["einheiten"]
            if e["weg_einheit_id"] == einheit_id][0]


def test_n2_teilzahlung_haelt_monat_offen(c):
    from app import config
    w = _weg(c)
    periode = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"]
    e1, e2 = soll[0]["weg_einheit_id"], soll[1]["weg_einheit_id"]
    r = _weg_zahlung(c, w["id"], periode, [
        {"einheit_id": e1, "hausgeld": "100,00", "ruecklage": "10,00"},
        {"einheit_id": e2, "hausgeld": "38,00", "ruecklage": "4,73"}])
    assert r.status_code == 200, r.text
    assert len([b for b in r.json()["buchungen"] if b.get("art")]) == 4          # 2 Einheiten × Hausgeld + Rücklage
    zeile = _soll_zeile(c, w["id"], periode, e1)
    assert zeile["gezahlt_hausgeld_cent"] == 10000 and zeile["gezahlt_ruecklage_cent"] == 1000
    assert zeile["rest_hausgeld_cent"] == 19900 and zeile["bezahlt"] is False and zeile["offen"] is True
    offen = [x for x in c.get("/api/wege/offen").json() if x["periode"] == periode]
    assert offen == [{"weg_id": w["id"], "bezeichnung": "WEG Musterweg 1", "periode": periode, "offen_cent": 19900}]
    # Überzahlung bleibt ein Fehler
    r2 = _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "200,00", "ruecklage": "30,00"}])
    assert r2.status_code == 422


def test_n2_zweite_teilzahlung_summiert_und_schliesst(c):
    from app import config
    w = _weg(c)
    periode = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"]
    e1, e2 = soll[0]["weg_einheit_id"], soll[1]["weg_einheit_id"]
    assert _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "100,00", "ruecklage": "10,00"},
                                              {"einheit_id": e2, "hausgeld": "38,00", "ruecklage": "4,73"}]).status_code == 200
    r = _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "199,00", "ruecklage": "27,18"}])
    assert r.status_code == 200, r.text
    assert len([b for b in r.json()["buchungen"] if b.get("art")]) == 2
    zeile = _soll_zeile(c, w["id"], periode, e1)
    assert zeile["gezahlt_hausgeld_cent"] == 29900 and zeile["gezahlt_ruecklage_cent"] == 3718
    assert zeile["bezahlt"] is True and zeile["offen"] is False
    assert not [x for x in c.get("/api/wege/offen").json() if x["periode"] == periode]
    det = c.get(f"/api/wege/{w['id']}").json()
    assert periode not in [m["periode"] for m in det["offene_monate"]]   # dieser Monat ist zu


def test_n2_storno_teilzahlung_macht_rest_wieder_offen(c, conn):
    from app import config
    w = _weg(c)
    periode = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"]
    e1 = soll[0]["weg_einheit_id"]
    assert _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "100,00", "ruecklage": "10,00"}]).status_code == 200
    r = _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "199,00", "ruecklage": "27,18"}])
    hg2 = [b for b in r.json()["buchungen"] if b["art"] == "Hausgeld"][0]["id"]
    assert conn.execute("SELECT COUNT(*) FROM weg_zahlung").fetchone()[0] == 2
    assert c.post(f"/api/zahlungen/{hg2}/storno", json={"grund": "Teststorno"}).status_code == 200
    zeile = _soll_zeile(c, w["id"], periode, e1)
    assert zeile["gezahlt_hausgeld_cent"] == 10000 and zeile["rest_hausgeld_cent"] == 19900
    assert zeile["bezahlt"] is False and zeile["offen"] is True
    assert conn.execute("SELECT COUNT(*) FROM weg_zahlung").fetchone()[0] == 1        # kein doppelter Eintrag
    offen = [x for x in c.get("/api/wege/offen").json() if x["periode"] == periode]
    assert offen and offen[0]["offen_cent"] == 19900 + 3800                          # Einheit 2 bleibt offen


def test_n2_differenz_akzeptiert_bei_teilzahlung(c, conn):
    from app import config
    from app import core
    w = _weg(c)
    periode = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"]
    e1 = soll[0]["weg_einheit_id"]
    r = _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "100,00", "ruecklage": "10,00",
                                            "akzeptiert": 1, "grund": "Minderung lt. Abrechnung"}])
    assert r.status_code == 200, r.text
    zeile = _soll_zeile(c, w["id"], periode, e1)
    assert zeile["hausgeld_cent"] == 10000 and zeile["ruecklage_cent"] == 1000 and zeile["manuell"] == 1
    assert zeile["bezahlt"] is True and zeile["offen"] is False
    verlauf = core.verlauf(conn, "weg_sollstellung", zeile["id"])
    assert any(v["aktion"] == "Soll geändert (Differenz akzeptiert)" for v in verlauf)
    # Grund Pflicht
    r2 = _weg_zahlung(c, w["id"], periode, [{"einheit_id": soll[1]["weg_einheit_id"],
                                             "hausgeld": "30,00", "ruecklage": "4,00", "akzeptiert": 1}])
    assert r2.status_code == 422


def test_n2_a7_teilzahlungsbuchungen_gesperrt(c):
    from app import config
    w = _weg(c)
    periode = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"]
    e1 = soll[0]["weg_einheit_id"]
    r = _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "100,00", "ruecklage": "10,00"}])
    ids = [b["id"] for b in r.json()["buchungen"] if b.get("art")]
    for zid in ids:
        det = c.get(f"/api/zahlungen/{zid}").json()
        assert det["vorgangsbuchung"] is True
        for feld, wert in (("bezahlt", "nein"), ("datum_zahlung", "2026-12-01"), ("kategorie", "Sonstiges")):
            assert c.put(f"/api/zahlungen/{zid}", json={feld: wert, "grund": "x"}).status_code == 422


def test_n2_migration_011_uebernimmt_vollzahlung(data_dir):
    from app import db as _db
    c = _db.connect()
    for n, sql in _db._migrations():
        if n > 10:
            break
        if n in _db.OHNE_FK:
            c.execute("PRAGMA foreign_keys=OFF")
        c.execute("BEGIN IMMEDIATE")
        for stmt in _db._split(sql):
            c.execute(stmt)
        if n in _db.NACH_MIGRATION:
            _db.NACH_MIGRATION[n](c)
        c.execute(f"PRAGMA user_version = {n}")
        c.execute("COMMIT")
        if n in _db.OHNE_FK:
            c.execute("PRAGMA foreign_keys=ON")
    # 0.10.0-Stand: WEG mit einer Vollzahlung
    c.execute("INSERT INTO weg(bezeichnung,beginn) VALUES ('Alt-WEG','2026-01-01')")
    c.execute("INSERT INTO weg_einheit(weg_id,bezeichnung,hausgeld_cent,ruecklage_cent) VALUES (1,'Whg 20',29900,3718)")
    c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,kategorie,steuerart,bezahlt,datum_zahlung) "
              "VALUES (2026,'Hausgeld',29900,'Ausgabe','Hausgeld','Sofort','ja','2026-06-30')")
    c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,kategorie,steuerart,bezahlt,datum_zahlung) "
              "VALUES (2026,'Rücklage',-3718,'Ausgabe','Erhaltungsrücklage','Sofort','ja','2026-06-30')")
    c.execute("INSERT INTO weg_sollstellung(weg_einheit_id,periode,hausgeld_cent,ruecklage_cent,faellig,"
              "bezahlt_hausgeld_id,bezahlt_ruecklage_id) VALUES (1,'2026-06',29900,3718,'2026-06-15',1,2)")
    assert _db.migrate(c) == 19
    assert c.execute("PRAGMA user_version").fetchone()[0] == 19
    cols = [r["name"] for r in c.execute("PRAGMA table_info(weg_sollstellung)")]
    assert "bezahlt_hausgeld_id" not in cols and "bezahlt_ruecklage_id" not in cols
    z = c.execute("SELECT * FROM weg_zahlung").fetchall()
    assert len(z) == 1
    assert z[0]["hausgeld_zahlung_id"] == 1 and z[0]["ruecklage_zahlung_id"] == 2
    assert (z[0]["hausgeld_cent"], z[0]["ruecklage_cent"]) == (29900, 3718)
    assert not c.execute("PRAGMA foreign_key_check").fetchall()
    assert _db.migrate(c) == 19                                                       # idempotent
    c.close()


# ---------------------------------------------------------------- 0.10.1/N1 + N3: Frontend statisch
def _lies(name):
    from pathlib import Path
    return (Path(__file__).resolve().parent.parent / "reimora" / "static" / name).read_text(encoding="utf-8")


def test_n1_b3_buchungsansicht_miete():
    src = _lies("app.js")
    assert 'z.richtung === "Einnahme" && z.kategorie_schluessel === "miete"' in src   # A-124: Schlüssel statt Text
    miete = src.split("const mieteRows")[1].split("const andereRows")[0]
    for feld in ("Steuerart", "Rechnungsnr.", "Fälligkeit", "WEG-Topf"):
        assert feld not in miete, feld
    assert '["Datum Zahlung", fmtD(z.datum_zahlung)]' in miete
    assert "nicht zugeordnet" in src                                   # Hinweiszeile, kein Fehler


def test_n3_soll_feld_in_der_monatsansicht():
    # 1.0.10 (A-231): „Soll setzen" ist aus der Monatsansicht entfernt — Solländerungen laufen über die
    # Mietanpassung am Mietverhältnis. Die Position nutzt den gemeinsamen Block turnusPosition().
    src = _lies("p6.js")
    assert "Soll setzen" not in src and "sollGrund" not in src and "sollFeld" not in src
    assert "turnusPosition(" in src and 'class: "turnus-pos"' in src
    assert "/sollstellungen/" not in src


# ---------------------------------------------------------------- 0.10.2: Prüfung 0.10.1
def test_n1_bezahlte_einheit_bleibt_beim_zweiten_buchen_unberuehrt(c):
    from app import config
    w = _weg(c)
    periode = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"]
    e1, e2 = soll[0]["weg_einheit_id"], soll[1]["weg_einheit_id"]
    r1 = _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "299,00", "ruecklage": "37,18"}])
    assert r1.status_code == 200, r1.text
    nacherste = [b["id"] for b in r1.json()["buchungen"] if b.get("art")]
    r2 = _weg_zahlung(c, w["id"], periode, [{"einheit_id": e2, "hausgeld": "38,00", "ruecklage": "4,73"}])
    assert r2.status_code == 200, r2.text
    zeile = _soll_zeile(c, w["id"], periode, e1)
    assert (zeile["hausgeld_cent"], zeile["ruecklage_cent"]) == (29900, 3718)   # Soll unangetastet
    assert zeile["bezahlt"] is True
    ids = [b["id"] for b in r2.json()["buchungen"] if b.get("art")]
    assert not set(ids) & set(nacherste)                                        # keine neuen Buchungen für Einheit 1


def test_n1_haken_weg_bei_bezahlter_zeile_abgelehnt(c, conn):
    from app import config
    w = _weg(c)
    periode = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"]
    e1 = soll[0]["weg_einheit_id"]
    assert _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "100,00", "ruecklage": "10,00"}]).status_code == 200
    r = _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "haken": 0, "grund": "Test"}])
    assert r.status_code == 422
    zeile = _soll_zeile(c, w["id"], periode, e1)
    assert (zeile["hausgeld_cent"], zeile["ruecklage_cent"]) == (29900, 3718)
    assert zeile["gezahlt_hausgeld_cent"] == 10000
    assert conn.execute("SELECT COUNT(*) FROM zahlung WHERE kategorie_id IN (SELECT id FROM werteliste WHERE liste='zahlung_kategorie' AND schluessel IN ('hausgeld','erhaltungsruecklage'))").fetchone()[0] == 2
    # Haken weg auf unberührter Zeile (keine Zahlung, Soll > 0) bleibt erlaubt
    r0 = _weg_zahlung(c, w["id"], periode, [{"einheit_id": soll[1]["weg_einheit_id"], "haken": 0, "grund": "x"}])
    assert r0.status_code == 200


def test_n1_ui_sendet_bezahlte_zeilen_nicht():
    src = _lies("p6.js")
    assert "einheiten.filter((x) => !x.e.bezahlt)" in src


def test_n2_buchungsdetail_zeigt_weg_zahlungsummen(c):
    from app import config
    w = _weg(c)
    periode = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"]
    e1 = soll[0]["weg_einheit_id"]
    r = _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "100,00", "ruecklage": "10,00"}])
    hg, rl = [b["id"] for b in r.json()["buchungen"] if b.get("art")]
    for zid in (hg, rl):
        d = c.get(f"/api/zahlungen/{zid}").json()
        assert d["weg"]["einheit"] == "Wohnung Nr. 20"
        assert d["weg"]["periode"] == periode
        assert d["weg"]["soll_hausgeld_cent"] == 29900 and d["weg"]["soll_ruecklage_cent"] == 3718
        assert d["weg"]["gezahlt_hausgeld_cent"] == 10000 and d["weg"]["gezahlt_ruecklage_cent"] == 1000
    # nach der zweiten (Teil-)Zahlung summieren die Detail-Summen mit
    _weg_zahlung(c, w["id"], periode, [{"einheit_id": e1, "hausgeld": "199,00", "ruecklage": "27,18"}])
    d = c.get(f"/api/zahlungen/{hg}").json()
    assert d["weg"]["gezahlt_hausgeld_cent"] == 29900 and d["weg"]["gezahlt_ruecklage_cent"] == 3718
    # andere Buchung hat kein weg-Objekt
    r3 = c.post("/api/zahlungen", json={"richtung": "Ausgabe", "verwendung": "Test", "betrag": "1,00",
                                        "datum_rechnung": "2026-12-01", "bezahlt": "ja", "datum_zahlung": "2026-12-01"})
    assert "weg" not in c.get(f"/api/zahlungen/{r3.json()['id']}").json()


def test_n2_ui_zeigt_weg_zeile_im_buchungsdetail():
    src = _lies("app.js")
    assert "if (z.weg)" in src and "gezahlt ${euro(z.weg.gezahlt_hausgeld_cent)} von Soll" in src


def test_kein_doppeltes_eurozeichen():
    """euro() hängt das € selbst an (p4.js) — kein zusätzliches „ €“ nach einem euro(...)-Aufruf."""
    import re
    import glob
    from pathlib import Path
    dateien = glob.glob(str(Path(__file__).resolve().parent.parent / "reimora" / "static" / "*.js"))
    assert len(dateien) >= 8
    for f in dateien:
        src = Path(f).read_text(encoding="utf-8")
        treffer = re.findall(r"euro\([^()]*\)\s*\}?\s*€", src)
        assert not treffer, f"{Path(f).name}: doppeltes Eurozeichen ({treffer})"
