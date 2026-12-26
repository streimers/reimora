"""0.14.0 (Runde 1, Backend): Dritter Turnus — Kreditraten. Migration 017, Darlehen-Modul, Routen,
Lösch-Kaskade, Suche, Storno komponentenweise, MCP, Vollexport (PAKET-0.14.0 §10 Punkte 1–15).
Läuft nur auf der Temp-DB der Fixtures — echte Daten bleiben unberührt."""
import pytest

PW = "test-passwort-123"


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


@pytest.fixture
def mcp_client(data_dir, monkeypatch):
    monkeypatch.setenv("REIMORA_OPT_MCP_TOKEN", "mcp-test-token")
    from fastapi.testclient import TestClient
    from app import mcp as _mcp
    _mcp._rate.clear()
    from app.main import app
    with TestClient(app, base_url="http://testserver") as mc:
        yield mc


def _month_add(ym, n=1):
    y, m = int(ym[:4]), int(ym[5:7])
    t = y * 12 + (m - 1) + n
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def _objekt(c, name="Wohnung G24"):
    return c.post("/api/objekte", json={"bezeichnung": name}).json()


def _bank(c, name="Commerzbank"):
    return c.post("/api/kontakte", json={"name": name, "rolle": "Bank", "email": "auszahlung@commerzbank.com"}).json()


def _darlehen(c, objekt_id, bank_kontakt_id=None, bezeichnung="355K Kredit", rate="1.363,79",
              start_zins="1.011,75", start_tilgung="352,04", erste_rate="2026-12"):
    body = {"objekt_id": objekt_id, "bezeichnung": bezeichnung, "rate": rate, "erste_rate": erste_rate,
            "darlehensbetrag": bezeichnung.split()[0].replace("K", "") + ".000,00", "beginn": "2025-09-30",
            "faellig_tag": 28, "start_zins": start_zins, "start_tilgung": start_tilgung,
            "sollzins": "3,42 %", "tilgungssatz": "1,19 %", "zinsbindung": "10 Jahre",
            "laufzeit": "40 Jahre", "sondertilgung": "5 % p. a."}
    if bank_kontakt_id:
        body["bank_kontakt_id"] = bank_kontakt_id
    return c.post("/api/darlehen", json=body).json()


def _zwei_kredite(c):
    from app import config
    o = _objekt(c)
    b = _bank(c)
    d1 = _darlehen(c, o["id"], b["id"], "355K Kredit", "1.363,79", "1.011,75", "352,04")
    d2 = _darlehen(c, o["id"], b["id"], "100K Kredit", "484,17", "285,00", "199,17")
    return {"objekt": o, "bank": b, "d1": d1, "d2": d2, "heute": config.heute().isoformat()}


def _bestaetigen(c, did, periode="2026-12", zins="1.011,75", tilgung="352,04", akzeptiert=False,
                 notiz=None, datum="2026-12-28"):
    body = {"darlehen_id": did, "periode": periode, "datum": datum, "zins": zins, "tilgung": tilgung}
    if akzeptiert:
        body["akzeptiert"] = True
    if notiz:
        body["notiz"] = notiz
    return c.post("/api/darlehen/rate", json=body)


def _sollstellen(conn, did):
    return conn.execute("SELECT * FROM darlehen_sollstellung WHERE darlehen_id=? ORDER BY periode", (did,)).fetchall()


# ---------------------------------------------------------------- 1. Migration 017
def test_0140_migration_tabellen_und_version(conn):
    tabs = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"darlehen", "darlehen_sollstellung", "darlehen_zahlung"} <= tabs
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 17


# ---------------------------------------------------------------- 2. neu: Sollzeilen, UNIQUE, fällig 28.
def test_0140_neu_erzeugt_sollzeilen_bis_horizont(c, conn):
    from app import config
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    von, bis = "2026-12", _month_add(config.heute().strftime("%Y-%m"), 1)
    rows = _sollstellen(conn, did)
    assert [r["periode"] for r in rows] == [p for p in _perioden(von, bis)]
    assert all(r["rate_cent"] == 136379 and r["faellig"].endswith("-28") for r in rows)
    assert not any(r["manuell"] or r["ausgeblendet"] for r in rows)
    # UNIQUE (darlehen_id, periode): zweiter Lauf ändert nichts (idempotent)
    from app import darlehen
    res = darlehen.soll_erzeugen(conn, did)
    assert res["neu"] == 0 and res["angepasst"] == 0
    assert len(_sollstellen(conn, did)) == len(rows)


def _perioden(von, bis):
    out = []
    m = von
    while m <= bis:
        out.append(m)
        m = _month_add(m)
    return out


# ---------------------------------------------------------------- 3. offen: Stichtag, zwei Einträge, ueberfaellig (11.)
def test_0140_offen_stichtag_und_ueberfaellig(c):
    x = _zwei_kredite(c)
    assert c.get("/api/darlehen/offen?stand=2026-12-26").json() == []
    dez26 = c.get("/api/darlehen/offen?stand=2026-12-26").json()
    dez28 = c.get("/api/darlehen/offen?stand=2026-12-28").json()
    assert not dez26
    assert len(dez28) == 2                                   # je Kredit ein Dezember-Eintrag
    assert {e["periode"] for e in dez28} == {"2026-12"}
    assert {e["bezeichnung"] for e in dez28} == {"355K Kredit", "100K Kredit"}
    offen = {e["bezeichnung"]: e for e in dez28}
    assert offen["355K Kredit"]["offen_cent"] == 136379
    assert all(e["ueberfaellig"] is False for e in dez28)    # fällig == Stichtag → nicht überfällig (Punkt 11)
    dez29 = c.get("/api/darlehen/offen?stand=2026-12-29").json()
    assert len(dez29) == 2 and all(e["ueberfaellig"] is True for e in dez29)


# ---------------------------------------------------------------- 4. Bestätigen: zwei Buchungen mit Namen
def test_0140_bestaetigen_zins_tilgung_gleich_rate(c, conn):
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    r = _bestaetigen(c, did)
    assert r.status_code == 200, r.text
    out = r.json()
    assert len(out["buchungen"]) == 2
    arts = {b["art"]: b for b in out["buchungen"]}
    zins_id, tilgung_id = arts["Zinsen"]["id"], arts["Tilgung"]["id"]
    z, t = (conn.execute("SELECT z.*, wk.text AS kategorie, wk.schluessel AS kategorie_schluessel FROM zahlung z "
                         "JOIN werteliste wk ON wk.id=z.kategorie_id WHERE z.id=?", (i,)).fetchone()
            for i in (zins_id, tilgung_id))
    assert z["verwendung"] == "Zinsen 355K Kredit Dezember 2026"
    assert t["verwendung"] == "Tilgung 355K Kredit Dezember 2026"
    assert z["kategorie"] == "Zinsen" and z["kategorie_schluessel"] == "zinsen" and z["steuerart"] == "Finanzierung"
    assert t["kategorie"] == "Tilgung" and t["kategorie_schluessel"] == "tilgung" and t["steuerart"] == "keine"
    for b in (z, t):
        assert b["betrag_cent"] > 0 and b["richtung"] == "Ausgabe" and b["bezahlt"] == "ja"
        assert b["quelle"] is None and b["rechnungsnr"] is None and b["vorgangsbuchung"] == 1
        assert b["datum_zahlung"] == "2026-12-28" and b["empfaenger"] == "Commerzbank"
    assert z["betrag_cent"] == 101175 and t["betrag_cent"] == 35204
    dz = conn.execute("SELECT * FROM darlehen_zahlung WHERE zins_zahlung_id=?", (zins_id,)).fetchone()
    assert dz["tilgung_zahlung_id"] == tilgung_id and dz["zins_cent"] == 101175 and dz["tilgung_cent"] == 35204
    # Monat bezahlt, nicht mehr offen
    dez = [e for e in c.get("/api/darlehen/offen?stand=2026-12-28").json() if e["darlehen_id"] == did]
    assert dez == []


# ---------------------------------------------------------------- 5. Dezember-Fall: Differenz akzeptiert
def test_0140_dezember_differenz_akzeptiert_tilgung_null(c, conn):
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    r = _bestaetigen(c, did, zins="1.011,75", tilgung="0", akzeptiert=True, notiz="Tilgung noch nicht gestartet")
    assert r.status_code == 200, r.text
    assert len(r.json()["buchungen"]) == 1 and r.json()["buchungen"][0]["art"] == "Zinsen"
    row = conn.execute("SELECT * FROM darlehen_sollstellung WHERE darlehen_id=? AND periode='2026-12'",
                       (did,)).fetchone()
    assert row["rate_cent"] == 101175 and row["manuell"] == 1
    verl = [dict(v) for v in conn.execute(
        "SELECT aktion, grund FROM aenderung WHERE tabelle='darlehen_sollstellung' AND datensatz_id=? "
        "ORDER BY id DESC", (row["id"],))]
    assert verl[0]["aktion"] == "Soll geändert (Differenz akzeptiert)"
    assert verl[0]["grund"] == "Tilgung noch nicht gestartet"
    # Rate am Darlehen bleibt; nur diese Sollzeile ist gesetzt (manuell bleibt bei späterem aendern stehen)


# ---------------------------------------------------------------- 6. Teilzahlung über zwei Zeilen
def test_0140_teilzahlung_zwei_zeilen(c, conn):
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    r1 = _bestaetigen(c, did, zins="500,00", tilgung="0")
    assert r1.status_code == 200
    offen = [e for e in c.get("/api/darlehen/offen?stand=2026-12-28").json() if e["darlehen_id"] == did]
    assert offen and offen[0]["offen_cent"] == 136379 - 50000
    r2 = _bestaetigen(c, did, zins="511,75", tilgung="352,04")
    assert r2.status_code == 200, r2.text
    zeilen = conn.execute("SELECT * FROM darlehen_zahlung dz JOIN darlehen_sollstellung s "
                          "ON s.id=dz.darlehen_sollstellung_id WHERE s.darlehen_id=? AND s.periode='2026-12'",
                          (did,)).fetchall()
    assert len(zeilen) == 2 and sum(z["zins_cent"] + z["tilgung_cent"] for z in zeilen) == 136379
    assert not [e for e in c.get("/api/darlehen/offen?stand=2026-12-28").json() if e["darlehen_id"] == did]


# ---------------------------------------------------------------- 7. Fehlerfälle
def test_0140_fehlerfaelle(c):
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    assert _bestaetigen(c, did, zins="1.400,00", tilgung="100,00").status_code == 422      # Überzahlung
    assert _bestaetigen(c, did, zins="500,00", tilgung="0", akzeptiert=True).status_code == 422  # akzeptiert ohne Grund
    assert _bestaetigen(c, did, zins="0", tilgung="0").status_code == 422                  # nichts zu buchen
    assert _bestaetigen(c, did, periode="2025-11").status_code == 422                     # keine Sollzeile
    r = _bestaetigen(c, did, zins="1.011,75", tilgung="352,04")
    assert r.status_code == 200
    nochmal = _bestaetigen(c, did, zins="1,00", tilgung="0")
    assert nochmal.status_code == 422 and "bereits bezahlt" in nochmal.json()["detail"]
    d2 = _bestaetigen(c, x["d2"]["id"], periode="2026-12", zins="1.000,00", tilgung="0")
    assert d2.status_code == 422 and "übersteigt das Soll" in d2.json()["detail"]


# ---------------------------------------------------------------- 8. Vorbelegung
def test_0140_vorbelegung_start_dann_letzte(c, conn):
    from app import darlehen
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    v = darlehen.vorbelegung(conn, did)
    assert v == {"zins_cent": 101175, "tilgung_cent": 35204}          # Startwerte
    assert _bestaetigen(c, did, zins="1.020,00", tilgung="343,79").status_code == 200
    v = darlehen.vorbelegung(conn, did)
    assert v == {"zins_cent": 102000, "tilgung_cent": 34379}         # zuletzt bestätigte Aufteilung


# ---------------------------------------------------------------- 9. aendern: Rate nachziehen, erste_rate zurück
def test_0140_aendern_rate_und_erste_rate(c, conn):
    from app import darlehen
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    assert _bestaetigen(c, did).status_code == 200                   # Dezember bezahlt (alte Rate)
    r = c.put(f"/api/darlehen/{did}", json={"rate": "1.400,00", "grund": "Zinsanpassung"}).json()
    rows = {r_["periode"]: r_ for r_ in _sollstellen(conn, did)}
    assert rows["2026-12"]["rate_cent"] == 136379                    # bezahlt: bleibt
    assert all(r_["rate_cent"] == 140000 for p, r_ in rows.items() if p > "2026-12")
    res = darlehen.soll_erzeugen(conn, did)
    assert res["abweichung"] and res["abweichung"][0]["periode"] == "2026-12"   # Abweichung gemeldet
    # erste_rate in die Vergangenheit → neue Zeilen, idempotent
    c.put(f"/api/darlehen/{did}", json={"erste_rate": "2026-10", "grund": "Test"})
    assert [r_["periode"] for r_ in _sollstellen(conn, did)][:3] == ["2026-10", "2026-11", "2026-12"]
    res = darlehen.soll_erzeugen(conn, did)
    assert res["neu"] == 0                                        # idempotent


# ---------------------------------------------------------------- 10. Storno komponentenweise
def test_0140_storno_komponentenweise(c, conn):
    from app import core
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    out = _bestaetigen(c, did).json()
    arts = {b["art"]: b["id"] for b in out["buchungen"]}
    zins_id, tilgung_id = arts["Zinsen"], arts["Tilgung"]
    # (a) nur Zins storniert → Tilgungsanteil bleibt, Monat teilweise bezahlt
    core.storno(conn, zins_id, "Test Storno Zins")
    dz = conn.execute("SELECT * FROM darlehen_zahlung WHERE tilgung_zahlung_id=?", (tilgung_id,)).fetchone()
    assert dz is not None and dz["zins_zahlung_id"] is None and dz["zins_cent"] == 0 and dz["tilgung_cent"] == 35204
    # (d) Verlaufseintrag
    verl = [v["aktion"] for v in core.verlauf(conn, "zahlung", zins_id)]
    assert "darlehen_verknuepfung_geloest" in verl
    # (b) auch Tilgung storniert → Zeile weg, Monat wieder offen
    core.storno(conn, tilgung_id, "Test Storno Tilgung")
    assert conn.execute("SELECT COUNT(*) FROM darlehen_zahlung").fetchone()[0] == 0
    offen = [e for e in c.get("/api/darlehen/offen?stand=2026-12-28").json() if e["darlehen_id"] == did]
    assert offen and offen[0]["offen_cent"] == 136379
    # Vorgangsbuchung gesperrt: Meldung nennt Kreditrate
    out = _bestaetigen(c, did).json()
    neu_zins = {b["art"]: b["id"] for b in out["buchungen"]}["Zinsen"]
    with pytest.raises(Exception) as e:
        core.zahlung_aendern(conn, neu_zins, {"bezahlt": "nein"}, "Test")
    assert "Kreditrate" in str(e.value)
    with pytest.raises(Exception) as e2:
        core.zahlung_aendern(conn, neu_zins, {"betrag": "10,00"}, "Test")
    assert "Kreditrate" in str(e2.value)


# ---------------------------------------------------------------- 12. objekt_detail, Löschen-Kaskaden
def test_0140_objekt_detail_und_loeschen(c, conn):
    from app import core, loeschen
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    od = c.get(f"/api/objekte/{x['objekt']['id']}").json()
    assert [d["id"] for d in od["darlehen"]] == [did, x["d2"]["id"]]
    assert od["darlehen"][0]["bank"] == "Commerzbank" and od["darlehen"][0]["rate"] == "1.363,79"
    out = _bestaetigen(c, did).json()
    neu_zins = {b["art"]: b["id"] for b in out["buchungen"]}["Zinsen"]
    # Darlehen löschen: Sollzeilen kaskadiert, Buchungen bleiben vorgangsbuchung, Storno ohne Verknüpfung
    r = c.request("DELETE", f"/api/darlehen/{did}", json={"grund": "Testkredit weg"}).json()
    assert r["geloescht"]["darlehen"] == 1 and r["geloescht"]["darlehen_sollstellung"] >= 1
    assert conn.execute("SELECT COUNT(*) FROM darlehen_sollstellung WHERE darlehen_id=?", (did,)).fetchone()[0] == 0
    assert conn.execute("SELECT vorgangsbuchung FROM zahlung WHERE id=?", (neu_zins,)).fetchone()[0] == 1
    core.storno(conn, neu_zins, "Storno ohne Verknüpfung")           # funktioniert (kein Fehler)
    assert not [v for v in core.verlauf(conn, "zahlung", neu_zins) if v["aktion"] == "darlehen_verknuepfung_geloest"]
    # Kontakt löschen (Commerzbank): bank_kontakt_id wird auf NULL gelöst, Verlauf verweis_geloest
    kid = x["bank"]["id"]
    loeschen.loeschen(conn, "kontakt", kid, "Bankkontakt weg", "App")
    rest = conn.execute("SELECT bank_kontakt_id FROM darlehen WHERE id=?", (x["d2"]["id"],)).fetchone()
    assert rest["bank_kontakt_id"] is None
    assert conn.execute("SELECT COUNT(*) FROM aenderung WHERE tabelle='darlehen' AND aktion='verweis_geloest' "
                        "AND grund IS NOT NULL").fetchone()[0] >= 1
    # Objekt löschen nimmt die Darlehen mit
    loeschen.loeschen(conn, "objekt", x["objekt"]["id"], "Objekt weg", "App")
    assert conn.execute("SELECT COUNT(*) FROM darlehen").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM darlehen_sollstellung").fetchone()[0] == 0


# ---------------------------------------------------------------- 13. Suche
def test_0140_suche_typ_darlehen(c, conn):
    from app import suche
    x = _zwei_kredite(c)
    treffer = [t for t in c.get("/api/suche", params={"q": "355K"}).json() if t["typ"] == "darlehen"]
    assert len(treffer) == 1 and treffer[0]["titel"] == "355K Kredit" and treffer[0]["objekt_id"] == x["objekt"]["id"]
    c.request("DELETE", f"/api/darlehen/{x['d1']['id']}", json={"grund": "Suchtest"})
    assert not [t for t in c.get("/api/suche", params={"q": "355K"}).json() if t["typ"] == "darlehen"]
    # rebuild/sicherstellen: Typ in der Zählprüfung, Index bleibt konsistent
    conn.execute("BEGIN IMMEDIATE")
    suche.rebuild(conn)
    conn.execute("COMMIT")
    assert not suche.sicherstellen(conn)
    ist = conn.execute("SELECT COUNT(*) FROM suche WHERE typ='darlehen'").fetchone()[0]
    assert ist == conn.execute("SELECT COUNT(*) FROM darlehen").fetchone()[0] == 1


# ---------------------------------------------------------------- 14. MCP
def test_0140_mcp_werkzeuge(mcp_client):
    import json
    assert mcp_client.post("/api/login", json={"passwort": PW}).status_code == 200
    x = _zwei_kredite(mcp_client)
    mcp_client.cookies.clear()

    def call(name, arguments, rid=41):
        r = mcp_client.post("/mcp", headers={"X-Api-Key": "mcp-test-token"}, json={
            "jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        assert r.status_code == 200 and r.json()["result"]["isError"] is False, (name, r.text)
        return json.loads(r.json()["result"]["content"][0]["text"])

    assert [d["id"] for d in call("darlehen", {})] == [x["d1"]["id"], x["d2"]["id"]]
    assert call("darlehen_detail", {"id": x["d1"]["id"]})["bezeichnung"] == "355K Kredit"
    dez = call("darlehen_offen", {"stand": "2026-12-28"})
    assert {e["bezeichnung"] for e in dez} == {"355K Kredit", "100K Kredit"}
    monat = call("darlehen_soll_monat", {"darlehen_id": x["d1"]["id"], "periode": "2026-12"})
    assert monat["rate_cent"] == 136379 and monat["vorbelegung"] == {"zins_cent": 101175, "tilgung_cent": 35204}
    r = call("darlehen_rate_bestaetigen", {"darlehen_id": x["d1"]["id"], "periode": "2026-12",
                                           "datum": "2026-12-28", "zins": "1.011,75", "tilgung": "352,04"})
    assert len(r["buchungen"]) == 2 and not [e for e in call("darlehen_offen", {"stand": "2026-12-28"})
                                             if e["darlehen_id"] == x["d1"]["id"]]
    geaendert = call("darlehen_aendern", {"id": x["d2"]["id"], "notiz": "MCP Notiz", "grund": "MCP Test"})
    assert geaendert["ok"] is True and geaendert["id"] == x["d2"]["id"]
    assert call("darlehen_detail", {"id": x["d2"]["id"]})["notiz"] == "MCP Notiz"
    loesch = call("darlehen_loeschen", {"id": x["d2"]["id"], "grund": "MCP Test"})
    assert loesch["geloescht"]["darlehen"] == 1


# ---------------------------------------------------------------- 2a. Fixes aus Review Runde 1
def test_0140_r2_faellig_tag_zieht_faelligkeiten_nach(c, conn):
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    assert all(r["faellig"].endswith("-28") for r in _sollstellen(conn, did))
    c.put(f"/api/darlehen/{did}", json={"faellig_tag": 10, "grund": "Fälligkeit geändert"})
    rows = _sollstellen(conn, did)
    assert rows and all(r["faellig"].endswith("-10") for r in rows)   # unbezahlte, nicht manuelle Zeilen
    # idempotent: zweiter Lauf ändert nichts mehr
    from app import darlehen
    res = darlehen.soll_erzeugen(conn, did)
    assert res["angepasst"] == 0


def test_0140_r2_rollforward_beim_laden_ohne_detail(c):
    """Neue Monate erscheinen in /darlehen/offen, ohne dass vorher detail()/sollstellungen lief
    (Luna-Review Runde 1, Befund 2)."""
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    # Stichtag zwei Monate über dem heutigen Erzeugungshorizont: Februar muss erst erzeugt werden
    offen = [e for e in c.get("/api/darlehen/offen?stand=2027-02-28").json() if e["darlehen_id"] == did]
    assert {e["periode"] for e in offen} == {"2026-12", "2027-01", "2027-02"}   # 2027-02 neu ohne detail()
    assert all(e["ueberfaellig"] is True for e in offen if e["periode"] == "2027-01")


def test_0140_r2_kein_verlaufsspam(c, conn):
    from app import darlehen
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    n0 = conn.execute("SELECT COUNT(*) FROM aenderung WHERE tabelle='darlehen' AND datensatz_id=? "
                      "AND aktion='darlehen_sollstellungen_erzeugt'", (did,)).fetchone()[0]
    assert n0 == 1                                    # beim Anlegen gab es neue Zeilen
    res = darlehen.soll_erzeugen(conn, did)
    assert res == {"neu": 0, "angepasst": 0, "abweichung": [], "ausgeblendet": 0}
    n1 = conn.execute("SELECT COUNT(*) FROM aenderung WHERE tabelle='darlehen' AND datensatz_id=? "
                      "AND aktion='darlehen_sollstellungen_erzeugt'", (did,)).fetchone()[0]
    assert n1 == n0                                   # ohne Änderung kein neuer Verlaufseintrag


def test_0140_r2_mcp_loeschen_entfernt_suchtreffer(mcp_client, conn):
    assert mcp_client.post("/api/login", json={"passwort": PW}).status_code == 200
    x = _zwei_kredite(mcp_client)
    did = x["d2"]["id"]
    assert conn.execute("SELECT COUNT(*) FROM suche WHERE typ='darlehen' AND ref=?", (str(did),)).fetchone()[0] == 1
    mcp_client.post("/mcp", headers={"X-Api-Key": "mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 42, "method": "tools/call",
        "params": {"name": "darlehen_loeschen", "arguments": {"id": did, "grund": "MCP FTS-Test"}}})
    assert conn.execute("SELECT COUNT(*) FROM suche WHERE typ='darlehen' AND ref=?", (str(did),)).fetchone()[0] == 0


def test_0140_r2_ungueltiger_monat(c):
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    r = c.post("/api/darlehen", json={"objekt_id": x["objekt"]["id"], "bezeichnung": "X", "rate": "100,00",
                                      "erste_rate": "2025-13"})
    assert r.status_code == 422
    assert _bestaetigen(c, did, periode="2026-13").status_code == 422
    assert c.get(f"/api/darlehen/{did}/soll/2026-13").status_code == 422
    # gültiger Monat weiter ok
    assert c.get(f"/api/darlehen/{did}/soll/2026-12").status_code == 200


def test_0140_r2_monat_mit_anhang_abgelehnt(c):
    """Kein stilles Kürzen auf 7 Zeichen: angehängter Text ist ungültig (Luna-Review Runde 2)."""
    x = _zwei_kredite(c)
    did = x["d1"]["id"]
    r = c.post("/api/darlehen", json={"objekt_id": x["objekt"]["id"], "bezeichnung": "X", "rate": "100,00",
                                      "erste_rate": "2025-01xyz"})
    assert r.status_code == 422
    assert _bestaetigen(c, did, periode="2026-12xyz").status_code == 422
    assert c.get(f"/api/darlehen/{did}/soll/2026-12xyz").status_code == 422


def test_0140_r2_bankkontakt_umbenennen_reindexiert_darlehen(c, conn):
    """reindex_umfeld_kontakt indexiert Darlehen mit diesem Bankkontakt mit (Luna-Review Runde 1, Teil 2)."""
    x = _zwei_kredite(c)
    kid = x["bank"]["id"]
    assert not [t for t in c.get("/api/suche", params={"q": "Postbank"}).json() if t["typ"] == "darlehen"]
    assert c.put(f"/api/kontakte/{kid}", json={"name": "Postbank", "grund": "Umbenennung"}).status_code == 200
    treffer = [t for t in c.get("/api/suche", params={"q": "Postbank"}).json() if t["typ"] == "darlehen"]
    assert {t["titel"] for t in treffer} == {"355K Kredit", "100K Kredit"}
    alt = conn.execute("SELECT COUNT(*) FROM suche WHERE typ='darlehen' AND "
                       "text LIKE '%Commerzbank%'").fetchone()[0]
    assert alt == 0                                   # alter Bankname ist aus dem Index gewischt


# ---------------------------------------------------------------- 16. Frontend-Strings (statisch, wie test_ui_u41.py)
def test_0140_frontend_strings():
    from pathlib import Path
    static = Path(__file__).resolve().parent.parent / "reimora" / "static"
    lies = lambda n: (static / n).read_text(encoding="utf-8")
    p6, app_js, p5, p4 = lies("p6.js"), lies("app.js"), lies("p5.js"), lies("p4.js")
    # Offen-Integration: Router, art, Treffer, Sprungmarke
    assert "case \"kreditrate\":" in app_js and "viewKreditrate(+p[1], p[2])" in app_js
    assert 'art: "darlehen"' in p6 and "api(\"/darlehen/offen\")" in p6
    assert 'ueberfaellig: d.ueberfaellig' in p6                 # Server-Wert, kein Periodenvergleich
    assert "async function viewKreditrate(did, periode)" in p6
    assert 'darlehen: ["Finanzierung", (x) => "#/objekt/" + x.objekt_id + "?darlehen=" + x.id]' in app_js
    assert "Finanzierungen …" in app_js                          # Suchfeld-Platzhalter
    assert '"darlehen"' in p5.split("function springeZuEintrag")[1].split("}")[0]
    # Objekt-Block „Finanzierung“ zwischen Zählern und Verträgen
    assert "function darlehenBlock(o, kontakte, neuladen)" in p4
    assert 'h("h2", {}, "Finanzierung")' in p4
    assert 'id: "darlehen-" + d.id' in p4
    assert "zaehlerBlock(o, neu),\n      darlehenBlock(o, kontakte, neu), vertragBlock" in p4
    assert "loesche(\"darlehen\", d.id, \"Darlehen\", neuladen, msg)" in p4
    assert 'darlehen: "/darlehen/"' in p5                        # Löschpfad
    assert 'reimora-shell-v35' in lies("sw.js")


# ---------------------------------------------------------------- 15. Export
def test_0140_vollexport_blaetter(c, conn, data_dir):
    from app import exporter
    x = _zwei_kredite(c)
    _bestaetigen(c, x["d1"]["id"])
    wb, zeilen = exporter.vollexport_wb(conn)
    sheets = wb.sheetnames
    assert {"Darlehen", "Darlehen-Sollstellungen", "Darlehen-Zahlungen"} <= set(sheets)
    ws = wb["Darlehen"]
    assert ws.max_row >= 3                                     # Kopf + zwei Kredite
    assert ws.cell(2, 4).value == "355K Kredit" and ws.cell(3, 4).value == "100K Kredit"
    assert ws.cell(2, 5).value == "Commerzbank"
    wz = wb["Darlehen-Zahlungen"]
    assert wz.max_row == 2                                     # Kopf + eine Verknüpfung (Zins + Tilgung)
    from decimal import Decimal
    assert wz.cell(2, 5).value == Decimal("1011.75") and wz.cell(2, 6).value == Decimal("352.04")
    assert wz.cell(2, 3).value is not None and wz.cell(2, 4).value is not None   # Buchungs-IDs der Verknüpfung
    wsn = wb["Darlehen-Sollstellungen"]
    assert wsn.max_row == 1 + len(conn.execute("SELECT id FROM darlehen_sollstellung").fetchall())
    assert zeilen > 0
