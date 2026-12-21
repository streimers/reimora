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
        "zahlungen", "zahlung_detail", "dokumente", "vorgaenge", "vorgang_detail", "eingang", "fakten",
        "vorgang_neu", "eintrag_neu", "vorgang_aendern", "mieteingang_neu", "ausgabe_neu",
        "dokument_upload", "fakt_bestaetigen", "soll_aendern",
    }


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


def test_mcp_audit_speichert_keine_faktwerte_in_fehlermeldung(mcp_client, data_dir):
    import io
    from app import db, dokumente
    geheimnis = "SECRET-MIETBETRAG-4711"
    c = db.connect()
    d = dokumente.speichern(c, io.BytesIO(b"%PDF-1.4\\n%%EOF"), "fakt.pdf", kategorie="Rechnung")
    c.execute("INSERT INTO dokument_fakt(dokument_id,art,feld,wert,beleg_seite,beleg_zitat,quelle) "
              "VALUES (?,?,?,?,?,?,?)", (d["id"], "Rechnung/Beleg", "brutto", geheimnis, 1, "Betrag", "bestaetigt"))
    c.execute("INSERT INTO dokument_fakt(dokument_id,art,feld,wert,beleg_seite,beleg_zitat,quelle) "
              "VALUES (?,?,?,?,?,?,?)", (d["id"], "Rechnung/Beleg", "brutto", "9,90 €", 1, "Betrag", "vorschlag"))
    c.close()
    r = mcp_client.post("/mcp", headers={"Authorization": "Bearer mcp-test-token"}, json={
        "jsonrpc": "2.0", "id": 8, "method": "tools/call",
        "params": {"name": "fakt_bestaetigen", "arguments": {"dokument_id": d["id"], "feld": "brutto", "wert": "9,90"}},
    })
    error = r.json()["error"]
    assert error["code"] == -32000 and geheimnis in error["message"]
    c = db.connect()
    try:
        message = c.execute("SELECT fehlermeldung FROM mcp_aufruf ORDER BY id DESC LIMIT 1").fetchone()[0]
    finally:
        c.close()
    assert message and geheimnis not in message


def test_mcp_version_unknown_rejected_und_notification_204(mcp_client):
    h = {"Authorization": "Bearer mcp-test-token"}
    bad = mcp_client.post("/mcp", headers=h, json={
        "jsonrpc": "2.0", "id": 5, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05"},
    })
    assert bad.status_code == 400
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
    import base64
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
    assert any(z["id"] == miete["id"] for z in call("zahlungen", {"jahr": 2026}))
    assert call("zahlung_detail", {"id": miete["id"]})["id"] == miete["id"]
    assert ausgabe["richtung"] == "Ausgabe"

    vorgang = call("vorgang_neu", {"titel": "MCP Vorgang"})
    eintrag = call("eintrag_neu", {"vorgang_id": vorgang["id"], "text": "MCP Notiz"})
    assert eintrag["vorgang_id"] == vorgang["id"]
    geaendert = call("vorgang_aendern", {"id": vorgang["id"], "titel": "MCP geändert", "grund": "Test"})
    assert geaendert["titel"] == "MCP geändert"
    assert call("vorgang_detail", {"id": vorgang["id"]})["titel"] == "MCP geändert"
    assert any(v["id"] == vorgang["id"] for v in call("vorgaenge", {}))
    assert call("suche", {"q": "MCP"})
    assert call("eingang", {"erledigt": False}) == []

    pdf = b"%PDF-1.4\\n1 0 obj<<>>endobj\\ntrailer<<>>\\n%%EOF\\n"
    dokument = call("dokument_upload", {"name": "mcp.pdf", "mime": "application/pdf",
                                         "base64": base64.b64encode(pdf).decode(), "kategorie": "Rechnung"})
    assert any(d["id"] == dokument["id"] for d in call("dokumente", {}))
    c = db.connect()
    try:
        c.execute("INSERT INTO dokument_fakt(dokument_id,art,feld,wert,beleg_seite,beleg_zitat,quelle) "
                  "VALUES (?,?,?,?,?,?,?)", (dokument["id"], "Rechnung/Beleg", "brutto", "10,00", 1, "10,00", "vorschlag"))
        soll_id = c.execute("SELECT id FROM sollstellung WHERE mietverhaeltnis_id=? ORDER BY id LIMIT 1", (mv["id"],)).fetchone()[0]
    finally:
        c.close()
    fakt = call("fakt_bestaetigen", {"dokument_id": dokument["id"], "feld": "brutto", "wert": "10,00"})
    assert fakt["quelle"] == "bestaetigt"
    assert call("fakten", {"dokument_id": dokument["id"]})["bestaetigt"]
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
