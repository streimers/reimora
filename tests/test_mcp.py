import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def mcp_client(data_dir, monkeypatch):
    monkeypatch.setenv("REIMORA_OPT_MCP_TOKEN", "mcp-test-token")
    from app import mcp
    mcp._rate.clear()
    from app.main import app
    with TestClient(app, base_url="http://testserver") as client:
        yield client


def test_initialize_mit_festgelegter_mcp_version(mcp_client):
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "test", "version": "1"}},
    })
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.json()["result"]["protocolVersion"] == "2025-06-18"


def test_mcp_get_nicht_erlaubt_und_token_erforderlich(mcp_client):
    assert mcp_client.get("/mcp").status_code == 405
    assert mcp_client.post("/mcp", json={}).status_code == 401
    assert mcp_client.post("/mcp", headers={"X-Api-Key": "falsch"}, json={}).status_code == 401


def test_mcp_deaktiviert_wenn_option_leer(mcp_client, monkeypatch):
    monkeypatch.setenv("REIMORA_OPT_MCP_TOKEN", "")
    assert mcp_client.post("/mcp", json={}).status_code == 404


def test_mcp_werkzeugkatalog_ohne_app_login(mcp_client):
    r = mcp_client.post("/mcp", headers={"X-Api-Key": "mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {},
    })
    assert r.status_code == 200
    names = {t["name"] for t in r.json()["result"]["tools"]}
    assert names == {
        "suche", "uebersicht", "auswertung", "kontakte", "objekte", "mietverhaeltnisse",
        "zahlungen", "zahlung_detail", "vorgaenge", "vorgang_detail",
        "vorgang_neu", "eintrag_neu", "vorgang_aendern", "mieteingang_neu", "ausgabe_neu",
        "soll_aendern", "finanz_export", "vollexport",
        # Umbau 2: jede Schreibfunktion der Oberfläche
        "kontakt_neu", "kontakt_aendern", "objekt_neu", "objekt_aendern", "mietverhaeltnis_neu",
        "mietverhaeltnis_aendern", "person_neu", "person_aendern", "person_loeschen", "mietanpassung_neu",
        "sollstellung_neu", "eintrag_aendern", "anhang_loeschen", "zahlung_neu", "zahlung_aendern",
        "zahlung_ausblenden", "zahlung_wiederherstellen", "zahlung_storno", "zuordnung_setzen",
        "vorgang_status_setzen",
        # 0.11.0 (A-106): Wertelisten-Pflege; faelligkeitstag_setzen entfällt (W0)
        "wertelisten", "werteliste_neu", "werteliste_umbenennen", "werteliste_loeschen",
        # P5 (0.6.0): Ereignisse, Zähler, Zählerstände, Verträge, Detailansichten
        "mietverhaeltnis_detail", "objekt_detail", "ereignis_neu", "ereignis_aendern", "ereignis_loeschen",
        "zaehler_neu", "zaehler_aendern", "zaehler_loeschen", "zaehlerstand_neu", "zaehlerstand_aendern",
        "zaehlerstand_loeschen", "vertrag_neu", "vertrag_aendern", "vertrag_loeschen",
        # 0.7.0: Löschen mit Schranke für alle Datensätze
        "kontakt_loeschen", "objekt_loeschen", "mietverhaeltnis_loeschen", "mietanpassung_loeschen",
        "sollstellung_loeschen", "vorgang_loeschen", "eintrag_loeschen", "zahlung_loeschen",
        # 0.10.0: WEG und Monatsvorgänge (Block B)
        "wege", "weg_detail", "weg_neu", "weg_aendern", "weg_einheit_neu", "weg_einheit_aendern",
        "weg_loeschen", "weg_einheit_loeschen", "mieteingang_offen", "mieteingang_monat",
        "mieteingang_bestaetigen", "weg_monate_offen", "weg_soll_monat", "weg_zahlung_bestaetigen",
        # 0.14.0: Darlehen / Kreditraten (dritter Turnus)
        "darlehen", "darlehen_detail", "darlehen_neu", "darlehen_aendern", "darlehen_loeschen",
        "darlehen_offen", "darlehen_soll_monat", "darlehen_rate_bestaetigen",
    }
    # 0.13.0: 82 (0.12.0) − 4 (Rücklagen-Werkzeuge weg) = 78; 0.14.0: 78 + 8 (Darlehen) = 86
    # (die Paket-Rechnung „80 − 1 + 4 = 83“ ging von 80 aus — der 0.10.4-Katalog hatte 79)
    assert len(r.json()["result"]["tools"]) == 86
    assert not names & {"dokumente", "eingang", "fakten", "dokument_upload", "fakt_bestaetigen"}
    beschreibungen = " ".join(t["description"] for t in r.json()["result"]["tools"]).lower()
    import re
    assert not re.search(r"\b(dokument\w*|eingang|fakt\w*)\b", beschreibungen)             # „Mieteingang“ ist ein anderes Wort


def test_mcp_lesewerkzeug_nutzt_backend_ohne_app_login(mcp_client):
    assert mcp_client.post("/api/login", json={"passwort": "test-passwort-123"}).status_code == 200
    objekt = mcp_client.post("/api/objekte", json={"bezeichnung": "MCP-Wohnung"}).json()
    # Cookie der TestClient-Session wieder entfernen: MCP braucht nur seinen eigenen Token.
    mcp_client.cookies.clear()
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "objekte", "arguments": {}},
    })
    assert r.status_code == 200 and r.json()["result"]["isError"] is False
    daten = __import__("json").loads(r.json()["result"]["content"][0]["text"])
    assert any(x["id"] == objekt["id"] and x["bezeichnung"] == "MCP-Wohnung" for x in daten)


def test_mcp_schreibwerkzeug_protokolliert_und_setzt_quelle(mcp_client, data_dir):
    r = mcp_client.post("/mcp", headers={"X-Api-Key": "mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 4, "method": "tools/call",
        "params": {"name": "vorgang_neu", "arguments": {"titel": "MCP-Vorgang"}},
    })
    assert r.status_code == 200 and r.json()["result"]["isError"] is False
    daten = __import__("json").loads(r.json()["result"]["content"][0]["text"])
    assert daten["titel"] == "MCP-Vorgang"
    from app import db
    conn = db.connect()
    try:
        aufruf = conn.execute("SELECT werkzeug, quelle, ok, fehlermeldung FROM mcp_aufruf ORDER BY id DESC LIMIT 1").fetchone()
        aenderung = conn.execute("SELECT wer FROM aenderung WHERE tabelle='vorgang' ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        conn.close()
    assert tuple(aufruf) == ("vorgang_neu", "mcp", 1, None)
    assert aenderung["wer"] == "mcp"


def test_mcp_audit_speichert_keine_inhalte_in_fehlermeldung(mcp_client, data_dir, monkeypatch):
    from app import db, vorgaenge
    geheimnis = "SECRET-MIETBETRAG-4711"

    def boom(*a, **k):
        raise ValueError(geheimnis)
    monkeypatch.setattr(vorgaenge, "anlegen", boom)
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 8, "method": "tools/call",
        "params": {"name": "vorgang_neu", "arguments": {"titel": "x"}},
    })
    error = r.json()["error"]
    assert error["code"] == -32000 and geheimnis in error["message"]          # der Aufrufer sieht den Fehler …
    c = db.connect()
    try:
        message = c.execute("SELECT fehlermeldung FROM mcp_aufruf ORDER BY id DESC LIMIT 1").fetchone()[0]
    finally:
        c.close()
    assert message == "ValueError" and geheimnis not in message              # … das Protokoll nur den Typ


def test_mcp_version_verhandelt_und_notification_204(mcp_client):
    h = {"Authorization": "Bearer mcp-test-token"}
    # MCP-Spec: unbekannte/andere angebotene Version → Antwort nennt die eigene (2025-06-18), kein Fehler
    for angeboten in ("2024-11-05", "2025-11-25"):
        r = mcp_client.post("/mcp", headers=h, json={
            "jsonrpc": "2.0", "id": 5, "method": "initialize",
            "params": {"protocolVersion": angeboten},
        })
        assert r.status_code == 200
        assert r.json()["result"]["protocolVersion"] == "2025-06-18"
    notice = mcp_client.post("/mcp", headers=h, json={
        "jsonrpc": "2.0", "method": "notifications/initialized", "params": {},
    })
    assert notice.status_code == 204 and not notice.content


def test_mcp_requestgroesse_auf_ein_mib_begrenzt(mcp_client):
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token",
                                          "Content-Type": "application/json"},
                        content=b" " * ((1 << 20) + 1))
    assert r.status_code == 413


def test_mcp_rate_limit_60_pro_minute(mcp_client):
    h = {"Authorization": "Bearer mcp-test-token"}
    body = {"jsonrpc": "2.0", "method": "ping", "id": 6}
    replies = [mcp_client.post("/mcp", headers=h, json=body) for _ in range(61)]
    assert all(r.status_code == 200 for r in replies[:60])
    assert replies[60].status_code == 429


def test_mcp_antwort_bleibt_unter_64_kib(mcp_client):
    body = {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
            "params": {"name": "vorgang_neu", "arguments": {"titel": "x" * 70_000}}}
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json=body)
    assert r.status_code == 200 and len(r.content) <= 64 * 1024
    result = r.json()["result"]
    assert result["isError"] is False
    assert "Aufruf ist ausgeführt" in result["content"][0]["text"]
    from app import db
    c = db.connect()
    try:
        assert c.execute("SELECT ok FROM mcp_aufruf ORDER BY id DESC LIMIT 1").fetchone()[0] == 1
        assert c.execute("SELECT COUNT(*) FROM vorgang WHERE titel=?", ("x" * 70_000,)).fetchone()[0] == 1
    finally:
        c.close()


def test_mcp_alle_werkzeuge_ueber_gepruefte_backendfunktionen(mcp_client, data_dir):
    import json
    from app import db

    def call(name, arguments):
        r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
            "jsonrpc": "2.0", "id": 20, "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        })
        assert r.status_code == 200 and "result" in r.json(), (name, r.text)
        result = r.json()["result"]
        assert result["isError"] is False, (name, result)
        return json.loads(result["content"][0]["text"])

    # Stammdaten über die geschützte App-API anlegen, danach nur noch MCP-Token verwenden.
    assert mcp_client.post("/api/login", json={"passwort": "test-passwort-123"}).status_code == 200
    objekt = mcp_client.post("/api/objekte", json={"bezeichnung": "MCP Haus"}).json()
    kontakt = mcp_client.post("/api/kontakte", json={"name": "MCP Mieter", "rolle": "Mieter"}).json()
    mv = mcp_client.post("/api/mietverhaeltnisse", json={
        "objekt_id": objekt["id"], "mieter_kontakt_id": kontakt["id"], "beginn": "2026-01-01",
        "grundmiete": "1200", "nebenkosten_vz": "180",
    }).json()
    mcp_client.cookies.clear()

    assert any(x["id"] == objekt["id"] for x in call("objekte", {}))
    assert any(x["id"] == kontakt["id"] for x in call("kontakte", {}))
    assert any(x["id"] == mv["id"] for x in call("mietverhaeltnisse", {}))
    call("uebersicht", {"jahr": 2026})
    call("auswertung", {"jahr": 2026})

    miete = call("mieteingang_neu", {"datum": "2026-12-03", "betrag": "1380", "mietverhaeltnis_id": mv["id"]})
    ausgabe = call("ausgabe_neu", {"verwendung": "MCP Reparatur", "betrag": "10", "kategorie": "Reparatur",
                                    "steuerart": "Sofort", "datum_rechnung": "2026-12-01"})
    assert any(z["id"] == miete["id"] for z in call("zahlungen", {"jahr": 2026})["daten"])
    assert call("zahlung_detail", {"id": miete["id"]})["id"] == miete["id"]
    assert ausgabe["richtung"] == "Ausgabe"

    vorgang = call("vorgang_neu", {"titel": "MCP Vorgang"})
    eintrag = call("eintrag_neu", {"vorgang_id": vorgang["id"], "text": "MCP Notiz"})
    assert eintrag["vorgang_id"] == vorgang["id"]
    geaendert = call("vorgang_aendern", {"id": vorgang["id"], "titel": "MCP geändert", "grund": "Test"})
    assert geaendert["titel"] == "MCP geändert"
    assert call("vorgang_detail", {"id": vorgang["id"]})["titel"] == "MCP geändert"
    assert any(v["id"] == vorgang["id"] for v in call("vorgaenge", {})["daten"])
    assert call("suche", {"q": "MCP"})["daten"]

    from app import config, db
    c = db.connect()
    try:
        # WP4a: laufender Monat (zeitunabhängig); ist der bezahlt oder fehlt er, die späteste
        # offene Zeile ab heute — der Soll-Guard weist bezahlte/vergangene Zeilen ab.
        jetzt = config.heute().strftime("%Y-%m")
        r = c.execute(
            "SELECT s.id FROM sollstellung s LEFT JOIN (SELECT sollstellung_id, SUM(betrag_cent) AS summe "
            "FROM zuordnung GROUP BY sollstellung_id) z ON z.sollstellung_id=s.id "
            "WHERE s.mietverhaeltnis_id=? AND s.periode>=? AND COALESCE(z.summe,0)=0 "
            "ORDER BY s.periode, s.id LIMIT 1", (mv["id"], jetzt)).fetchone()
        assert r, "keine offene Soll-Zeile ab dem laufenden Monat"
        soll_id = r[0]
    finally:
        c.close()
    fin = call("finanz_export", {})
    voll = call("vollexport", {"von": "2026-01-01", "bis": "2026-12-31"})
    from app import config
    assert set(fin) == set(voll) == {"datei", "groesse", "zeilen"} and "base64" not in fin
    assert fin["datei"].startswith("Reimora-Finanz-export-") and voll["datei"].startswith("Reimora-Vollexport-")
    assert (config.exporte_dir() / fin["datei"]).stat().st_size == fin["groesse"] > 0 and voll["zeilen"] > 0
    assert call("soll_aendern", {"id": soll_id, "grund": "MCP Test", "betrag": "1200"})["manuell"] == 1


def test_idlose_tools_call_fuehrt_keinen_schreibaufruf_aus(mcp_client, data_dir):
    from app import db
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
        "jsonrpc": "2.0", "method": "tools/call",
        "params": {"name": "vorgang_neu", "arguments": {"titel": "ID-loser Schreibversuch"}},
    })
    assert r.status_code == 204 and not r.content
    c = db.connect()
    try:
        assert c.execute("SELECT COUNT(*) FROM vorgang WHERE titel=?", ("ID-loser Schreibversuch",)).fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM mcp_aufruf").fetchone()[0] == 0
    finally:
        c.close()


def test_mcp_fehlerantworten_bleiben_unter_64_kib(mcp_client):
    riesiger_feldname = "x" * 70_000
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 21, "method": "tools/call",
        "params": {"name": "suche", "arguments": {"q": "test", riesiger_feldname: "wert"}},
    })
    assert r.status_code == 200 and len(r.content) <= 64 * 1024
    assert r.json()["error"]["code"] == -32602
    assert "x" * 100 not in r.json()["error"]["message"]


def test_mcp_grosse_listen_80_50_und_offset_50_gibt_rest(mcp_client, data_dir):
    import json
    from app import core, db, vorgaenge

    c = db.connect()
    try:
        for i in range(80):
            vorgaenge.anlegen(c, {"titel": f"Vorgang-{i:03d}"})
            core.zahlung_anlegen(c, {
                "verwendung": f"MCPLIST {i:03d}", "betrag": "1,00", "kategorie": "Sonstiges",
                "steuerart": "keine", "datum_rechnung": "2026-01-01",
            })
    finally:
        c.close()

    def page(name, filters, offset):
        args = {**filters, "offset": offset}
        r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
            "jsonrpc": "2.0", "id": 30 + offset, "method": "tools/call",
            "params": {"name": name, "arguments": args},
        })
        assert r.status_code == 200 and "result" in r.json(), r.text
        return json.loads(r.json()["result"]["content"][0]["text"])

    for name, filters in (("zahlungen", {}), ("suche", {"q": "MCPLIST"}), ("vorgaenge", {})):
        erste, zweite = page(name, filters, 0), page(name, filters, 50)
        assert len(erste["daten"]) == 50, name
        assert erste["gesamt"] == zweite["gesamt"] == 80, name
        assert erste["offset"] == 0 and erste["gekuerzt"] is True and erste["mehr"] is True, name
        assert erste["naechster_offset"] == 50, name
        assert len(zweite["daten"]) == 30, name
        assert zweite["offset"] == 50 and zweite["gekuerzt"] is True and zweite["mehr"] is False, name
        assert zweite["naechster_offset"] is None, name
        ids = [x.get("id") for x in erste["daten"] + zweite["daten"]]
        assert len(set(ids)) == 80, name


def test_mcp_offset_schema_und_vielfaches_von_50(mcp_client):
    h = {"Authorization": "Bearer mcp-test-token"}
    r = mcp_client.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 31, "method": "tools/list"})
    tools = {x["name"]: x for x in r.json()["result"]["tools"]}
    for name in ("zahlungen", "suche", "vorgaenge"):
        assert tools[name]["inputSchema"]["properties"]["offset"] == {
            "type": "integer", "minimum": 0, "multipleOf": 50,
        }
    bad = mcp_client.post("/mcp", headers=h, json={
        "jsonrpc": "2.0", "id": 32, "method": "tools/call",
        "params": {"name": "vorgaenge", "arguments": {"offset": 25}},
    })
    negativ = mcp_client.post("/mcp", headers=h, json={
        "jsonrpc": "2.0", "id": 33, "method": "tools/call",
        "params": {"name": "vorgaenge", "arguments": {"offset": -50}},
    })
    assert bad.json()["error"]["code"] == -32602
    assert negativ.json()["error"]["code"] == -32602


def test_mcp_markiert_verschachtelte_listenkuerzung(mcp_client):
    from app import mcp
    result = mcp._tool_result({"vorgang": {"eintraege": [{"id": i} for i in range(80)]}})
    daten = __import__("json").loads(result["content"][0]["text"])
    assert len(daten["vorgang"]["eintraege"]) == 50
    hinweis = " ".join(x["text"] for x in result["content"][1:])
    assert "vorgang.eintraege" in hinweis and "50 von 80 Datensätzen" in hinweis


def test_mcp_auditfehler_nach_schreibaufruf_verhindert_erfolg_nicht(mcp_client, data_dir, monkeypatch):
    from app import db, mcp

    def audit_fehler(*args, **kwargs):
        raise RuntimeError("audit nicht verfügbar")

    monkeypatch.setattr(mcp, "_audit", audit_fehler)
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 33, "method": "tools/call",
        "params": {"name": "vorgang_neu", "arguments": {"titel": "Trotz Auditfehler gespeichert"}},
    })
    assert r.status_code == 200 and r.json()["result"]["isError"] is False
    c = db.connect()
    try:
        assert c.execute("SELECT COUNT(*) FROM vorgang WHERE titel=?", ("Trotz Auditfehler gespeichert",)).fetchone()[0] == 1
    finally:
        c.close()


def test_access_password_ist_kein_mcp_token(mcp_client):
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer test-passwort-123"}, json={
        "jsonrpc": "2.0", "id": 34, "method": "tools/list",
    })
    assert r.status_code == 401


def test_session_cookie_ist_kein_mcp_token(mcp_client):
    assert mcp_client.post("/api/login", json={"passwort": "test-passwort-123"}).status_code == 200
    r = mcp_client.post("/mcp", json={"jsonrpc": "2.0", "id": 35, "method": "tools/list"})
    assert r.status_code == 401


def test_mcp_tools_call_rate_limit_zaehlt_pro_token(mcp_client, monkeypatch):
    h = {"Authorization": "Bearer mcp-test-token"}
    body = {"jsonrpc": "2.0", "id": 36, "method": "tools/call",
            "params": {"name": "suche", "arguments": {"q": "nichts"}}}
    replies = [mcp_client.post("/mcp", headers=h, json=body) for _ in range(61)]
    assert all(r.status_code == 200 for r in replies[:60])
    assert replies[60].status_code == 429
    monkeypatch.setenv("REIMORA_OPT_MCP_TOKEN", "zweiter-test-token")
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer zweiter-test-token"}, json=body)
    assert r.status_code == 200


def test_mcp_64k_kuerzung_behaelt_paginierungsmetadaten(mcp_client):
    import json
    from app import mcp
    value = {"daten": [{"text": "x" * 70_000}], "offset": 0, "gesamt": 80,
             "gekuerzt": True, "mehr": True, "naechster_offset": 50}
    response = mcp._response(40, mcp._tool_result(value))
    result = json.loads(response.body)["result"]
    assert len(response.body) <= 64 * 1024
    assert result["structuredContent"] == {
        "offset": 0, "gesamt": 80, "gekuerzt": True, "mehr": True, "naechster_offset": 50,
    }
    assert "Antwort gekürzt" in result["content"][0]["text"]
