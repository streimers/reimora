"""MCP über JSON-RPC 2.0 und Streamable HTTP."""
import base64
import hashlib
import hmac
import json
import logging
import time
from collections import defaultdict, deque
from io import BytesIO
from pathlib import Path

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from . import config, db

PROTOCOL_VERSION = "2025-06-18"
MAX_REQUEST_BYTES = 1 << 20
MAX_RESPONSE_BYTES = 64 << 10
MAX_RECORDS = 50
RATE_LIMIT = 60
RATE_WINDOW = 60
OFFSET = {"type": "integer", "minimum": 0, "multipleOf": MAX_RECORDS}
router = APIRouter()
_rate: dict[bytes, deque] = defaultdict(deque)
log = logging.getLogger(__name__)


def _error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _schema(properties=None, required=()):
    return {"type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}


STRING = {"type": "string"}
INTEGER = {"type": "integer"}
BOOLEAN = {"type": "boolean"}


TOOLS = [
    {"name": "suche", "description": "Lokale Volltextsuche über Reimora-Daten.",
     "inputSchema": _schema({"q": STRING, "offset": OFFSET}, ("q",))},
    {"name": "uebersicht", "description": "Jahresübersicht und Mietstatus.",
     "inputSchema": _schema({"jahr": INTEGER})},
    {"name": "auswertung", "description": "Jahresauswertung der Buchungen.",
     "inputSchema": _schema({"jahr": INTEGER}, ("jahr",))},
    {"name": "kontakte", "description": "Sichtbare Kontakte auflisten.", "inputSchema": _schema()},
    {"name": "objekte", "description": "Objekte auflisten.", "inputSchema": _schema()},
    {"name": "mietverhaeltnisse", "description": "Mietverhältnisse auflisten.", "inputSchema": _schema()},
    {"name": "zahlungen", "description": "Zahlungen nach Jahr, Kategorie oder Steuerart filtern.",
     "inputSchema": _schema({"jahr": INTEGER, "kategorie": STRING, "steuerart": STRING, "offset": OFFSET})},
    {"name": "zahlung_detail", "description": "Eine Zahlung mit Änderungsverlauf laden.",
     "inputSchema": _schema({"id": INTEGER}, ("id",))},
    {"name": "dokumente", "description": "Sichtbare Dokumente auflisten.",
     "inputSchema": _schema({"kategorie": STRING, "offset": OFFSET})},
    {"name": "vorgaenge", "description": "Vorgänge filtern und auflisten.",
     "inputSchema": _schema({"status": STRING, "kategorie": STRING, "q": STRING, "offset": OFFSET})},
    {"name": "vorgang_detail", "description": "Einen Vorgang mit Einträgen und Verlauf laden.",
     "inputSchema": _schema({"id": INTEGER}, ("id",))},
    {"name": "eingang", "description": "Dateien im Eingang auflisten.",
     "inputSchema": _schema({"erledigt": BOOLEAN})},
    {"name": "fakten", "description": "Faktenvorschläge und bestätigte Fakten eines Dokuments laden.",
     "inputSchema": _schema({"dokument_id": INTEGER}, ("dokument_id",))},
    {"name": "vorgang_neu", "description": "Einen Vorgang anlegen.",
     "inputSchema": _schema({"titel": STRING, "kategorie": STRING, "frist": STRING, "fristhinweis": STRING,
                              "kontakt_id": INTEGER, "objekt_id": INTEGER, "beschreibung": STRING, "status": STRING,
                              "tags": {"type": "array", "items": STRING}}, ("titel",))},
    {"name": "eintrag_neu", "description": "Einen Verlaufseintrag an einen Vorgang anhängen.",
     "inputSchema": _schema({"vorgang_id": INTEGER, "datum": STRING, "zeit": STRING, "art": STRING,
                              "richtung": STRING, "text": STRING, "dokument_ids": {"type": "array", "items": INTEGER}},
                             ("vorgang_id", "text"))},
    {"name": "vorgang_aendern", "description": "Einen Vorgang mit Änderungsverlauf aktualisieren.",
     "inputSchema": _schema({"id": INTEGER, "titel": STRING, "kategorie": STRING, "status": STRING,
                              "frist": STRING, "fristhinweis": STRING, "kontakt_id": INTEGER,
                              "objekt_id": INTEGER, "beschreibung": STRING, "tags": {"type": "array", "items": STRING},
                              "grund": STRING}, ("id",))},
    {"name": "mieteingang_neu", "description": "Mieteingang erfassen; Zuordnung berechnet das Backend.",
     "inputSchema": _schema({"datum": STRING, "betrag": STRING, "von": STRING, "notiz": STRING,
                              "mietverhaeltnis_id": INTEGER}, ("datum", "betrag"))},
    {"name": "ausgabe_neu", "description": "Ausgabe mit Steuerzuordnung erfassen.",
     "inputSchema": _schema({"verwendung": STRING, "betrag": STRING, "kategorie": STRING, "steuerart": STRING,
                              "datum_rechnung": STRING, "rechnungsnr": STRING, "faellig": STRING, "bezahlt": STRING,
                              "datum_zahlung": STRING, "empfaenger": STRING, "notiz": STRING, "vorgang_id": INTEGER,
                              "steuerjahr": INTEGER, "quelle": STRING}, ("verwendung", "betrag", "kategorie", "steuerart"))},
    {"name": "dokument_upload", "description": "Ein Dokument per Base64 hochladen und im Backend registrieren.",
     "inputSchema": _schema({"name": STRING, "mime": STRING, "base64": STRING, "titel": STRING, "kategorie": STRING,
                              "datum": STRING, "zuordnung_typ": STRING, "zuordnung_id": INTEGER},
                             ("name", "mime", "base64", "kategorie"))},
    {"name": "fakt_bestaetigen", "description": "Einen Faktvorschlag für ein Dokument bestätigen.",
     "inputSchema": _schema({"dokument_id": INTEGER, "feld": STRING, "wert": STRING},
                             ("dokument_id", "feld", "wert"))},
    {"name": "soll_aendern", "description": "Eine Sollstellung mit Grund als Betrag oder Prozent anpassen.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING, "betrag": STRING, "prozent": STRING},
                             ("id", "grund"))},
]
_TOOL_MAP = {tool["name"]: tool for tool in TOOLS}


def _rate_limited(token: str) -> bool:
    now = time.monotonic()
    key = hashlib.sha256(token.encode()).digest()
    calls = _rate[key]
    while calls and calls[0] <= now - RATE_WINDOW:
        calls.popleft()
    if len(calls) >= RATE_LIMIT:
        return True
    calls.append(now)
    return False


def _validate_args(schema, args):
    if not isinstance(args, dict):
        return "arguments muss ein Objekt sein"
    for key in schema.get("required", []):
        if key not in args:
            return f"Pflichtfeld fehlt: {key}"
    props = schema.get("properties", {})
    for key, value in args.items():
        spec = props.get(key)
        if spec is None:
            return f"Unbekanntes Feld: {key}"
        typ = spec.get("type")
        valid = (typ == "string" and isinstance(value, str)
                 or typ == "integer" and isinstance(value, int) and not isinstance(value, bool)
                 or typ == "boolean" and isinstance(value, bool)
                 or typ == "array" and isinstance(value, list))
        if not valid:
            return f"Ungültiger Typ für Feld: {key}"
        if key == "offset" and (value < 0 or value % MAX_RECORDS):
            return f"offset muss nichtnegativ und ein Vielfaches von {MAX_RECORDS} sein"
        if typ == "array":
            item_type = spec.get("items", {}).get("type")
            if not all(isinstance(x, str) if item_type == "string" else isinstance(x, int) and not isinstance(x, bool)
                       for x in value):
                return f"Ungültiger Listeneintrag in Feld: {key}"
    return None


def _dispatch(name, args, conn):
    from . import core, dokumente, eingang, erfassung, fakten, main, stammdaten, suche, vorgaenge
    offset = args.get("offset", 0)

    if name == "suche":
        page = suche.suchen(conn, args["q"], limit=MAX_RECORDS, offset=offset, mit_gesamt=True)
        return _page_result(page, offset)
    if name == "uebersicht":
        return main.uebersicht(args.get("jahr"), conn)
    if name == "auswertung":
        return main.auswertung_jahr(args["jahr"], conn)
    if name == "kontakte":
        return main.kontakte(conn)
    if name == "objekte":
        return main.objekte(conn)
    if name == "mietverhaeltnisse":
        return stammdaten.liste(conn)
    if name == "zahlungen":
        page = core.zahlungen_liste(conn, args.get("jahr"), args.get("kategorie"), args.get("steuerart"),
                                    limit=MAX_RECORDS, offset=offset, mit_gesamt=True)
        return _page_result(page, offset)
    if name == "zahlung_detail":
        return main.zahlung_detail(args["id"], conn)
    if name == "dokumente":
        page = dokumente.liste(conn, args.get("kategorie"), limit=MAX_RECORDS, offset=offset, mit_gesamt=True)
        return _page_result(page, offset)
    if name == "vorgaenge":
        page = vorgaenge.liste(conn, status=args.get("status"), kategorie=args.get("kategorie"), q=args.get("q"),
                               limit=MAX_RECORDS, offset=offset, mit_gesamt=True)
        return _page_result(page, offset)
    if name == "vorgang_detail":
        return vorgaenge.detail(conn, args["id"])
    if name == "eingang":
        return eingang.liste(conn, "erledigt" if args.get("erledigt", False) else "offen")
    if name == "fakten":
        return fakten.liste(conn, args["dokument_id"])
    if name == "vorgang_neu":
        return vorgaenge.anlegen(conn, args, wer="mcp")
    if name == "eintrag_neu":
        data = {k: v for k, v in args.items() if k != "vorgang_id"}
        return vorgaenge.eintrag_anlegen(conn, args["vorgang_id"], data, wer="mcp")
    if name == "vorgang_aendern":
        data = {k: v for k, v in args.items() if k not in ("id", "grund")}
        return vorgaenge.aendern(conn, args["id"], data, wer="mcp", grund=args.get("grund"))
    if name == "mieteingang_neu":
        return erfassung.mieteingang(conn, args, wer="mcp")
    if name == "ausgabe_neu":
        return erfassung.ausgabe(conn, args, wer="mcp")
    if name == "dokument_upload":
        try:
            data = base64.b64decode(args["base64"], validate=True)
        except (ValueError, TypeError):
            raise ValueError("base64 ist ungültig") from None
        ext = Path(args["name"]).suffix.lower()
        expected_mime = dokumente.ERLAUBT.get(ext)
        if not expected_mime or args["mime"] != expected_mime:
            raise ValueError("mime passt nicht zum Dateityp")
        return dokumente.speichern(conn, BytesIO(data), args["name"], args.get("titel"), args["kategorie"],
                                   args.get("datum"), args.get("zuordnung_typ"), args.get("zuordnung_id"), wer="mcp")
    if name == "fakt_bestaetigen":
        f = fakten.liste(conn, args["dokument_id"])
        v = next((x for x in f["vorschlaege"] if x["feld"] == args["feld"]), None)
        if not v:
            raise ValueError("Kein offener Vorschlag für dieses Feld")
        return fakten.bestaetigen(conn, args["dokument_id"], v["id"], args["wert"], wer="mcp")
    if name == "soll_aendern":
        return stammdaten.soll_aendern(conn, args["id"], args["grund"], args.get("betrag"),
                                       args.get("prozent"), wer="mcp")
    raise LookupError("Unbekanntes Werkzeug")


def _page_result(page, offset):
    daten, gesamt = page["daten"], page["gesamt"]
    naechster = offset + len(daten) if offset + len(daten) < gesamt else None
    return {"daten": daten, "offset": offset, "gesamt": gesamt, "gekuerzt": gesamt > len(daten),
            "mehr": naechster is not None, "naechster_offset": naechster}


def _trim_records(value, truncations=None, path=""):
    if truncations is None:
        truncations = []
    if isinstance(value, list):
        if len(value) > MAX_RECORDS:
            truncations.append((path or "Ergebnis", len(value)))
        return [_trim_records(item, truncations, f"{path}[{i}]") for i, item in enumerate(value[:MAX_RECORDS])]
    if isinstance(value, dict):
        return {key: _trim_records(item, truncations, f"{path}.{key}" if path else str(key))
                for key, item in value.items()}
    return value


def _bounded_json(body, status_code=200):
    encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_RESPONSE_BYTES:
        error = body.get("error") if isinstance(body, dict) else None
        code = error.get("code", -32000) if isinstance(error, dict) else -32000
        rid = body.get("id") if isinstance(body, dict) else None
        if isinstance(rid, bool) or not isinstance(rid, (str, int)) or len(str(rid)) > 128:
            rid = None
        body = {"jsonrpc": "2.0", "id": rid,
                "error": {"code": code, "message": "Fehlerantwort wegen Größenlimit gekürzt."}}
    return JSONResponse(body, status_code=status_code)


def _error_response(rid, code, message, status_code=200):
    return _bounded_json(_error(rid, code, message), status_code)


def _response(rid, result):
    body = {"jsonrpc": "2.0", "id": rid, "result": result}
    if len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_RESPONSE_BYTES:
        gekuerzt = {"content": [{"type": "text", "text": "Antwort gekürzt; der Aufruf ist ausgeführt. Bitte Ergebnis enger filtern."}],
                    "isError": False}
        if isinstance(result, dict) and "structuredContent" in result:
            gekuerzt["structuredContent"] = result["structuredContent"]
        body["result"] = gekuerzt
    return _bounded_json(body)


def _tool_result(value, is_error=False):
    truncations = []
    value = _trim_records(value, truncations)
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    content = [{"type": "text", "text": text}]
    if truncations:
        content.append({"type": "text", "text": " ".join(
            f"Liste gekürzt: {MAX_RECORDS} von {gesamt} Datensätzen ({pfad})." for pfad, gesamt in truncations)})
    result = {"content": content, "isError": is_error}
    page_keys = ("offset", "gesamt", "gekuerzt", "mehr", "naechster_offset")
    if isinstance(value, dict) and all(key in value for key in page_keys):
        result["structuredContent"] = {key: value[key] for key in page_keys}
    return result


def _audit(name, started, ok, message=None):
    conn = db.connect()
    try:
        conn.execute("INSERT INTO mcp_aufruf(werkzeug,quelle,dauer_ms,ok,fehlermeldung) VALUES (?,?,?,?,?)",
                     (str(name)[:100], "mcp", max(0, int((time.monotonic() - started) * 1000)), int(ok),
                      str(message)[:300] if message else None))
    finally:
        conn.close()


def _audit_best_effort(name, started, ok, message=None):
    try:
        _audit(name, started, ok, message)
    except Exception as exc:
        log.warning("MCP-Aufruf konnte nicht protokolliert werden (%s)", type(exc).__name__)


def _call_tool(rid, params):
    name = params.get("name") if isinstance(params.get("name"), str) else "(unbekannt)"
    started = time.monotonic()
    tool = _TOOL_MAP.get(name)
    if not tool:
        _audit_best_effort("(unbekannt)", started, False, "Unbekanntes Werkzeug")
        return _error_response(rid, -32602, "Unbekanntes Werkzeug")
    args = params.get("arguments", {})
    invalid = _validate_args(tool["inputSchema"], args)
    if invalid:
        _audit_best_effort(name, started, False, "Ungültige Werkzeugparameter")
        return _error_response(rid, -32602, invalid)
    conn = db.connect()
    try:
        result = _dispatch(name, args, conn)
    except Exception as exc:
        from .core import Fehler
        message = str(exc) if isinstance(exc, (Fehler, ValueError, LookupError)) else type(exc).__name__
        _audit_best_effort(name, started, False, type(exc).__name__)
        return _error_response(rid, -32000, message)
    else:
        _audit_best_effort(name, started, True)
        return _response(rid, _tool_result(result))
    finally:
        conn.close()


@router.api_route("/mcp", methods=["GET", "POST"])
async def endpoint(request: Request):
    token = config.mcp_token()
    if not token:
        return Response(status_code=404)
    if request.method == "GET":
        return Response(status_code=405, headers={"Allow": "POST"})

    supplied = request.headers.get("authorization", "")
    if supplied.lower().startswith("bearer "):
        supplied = supplied[7:].strip()
    else:
        supplied = request.headers.get("x-api-key", "")
    if not hmac.compare_digest(supplied.encode(), token.encode()):
        return Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
    if _rate_limited(token):
        return Response(status_code=429, headers={"Retry-After": "60"})

    length = request.headers.get("content-length")
    if length and (not length.isdigit() or int(length) > MAX_REQUEST_BYTES):
        return Response(status_code=413)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_REQUEST_BYTES:
            return Response(status_code=413)
    try:
        body = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error_response(None, -32700, "Parse error", status_code=400)
    if not isinstance(body, dict) or body.get("jsonrpc") != "2.0" or not isinstance(body.get("method"), str):
        rid = body.get("id") if isinstance(body, dict) else None
        return _error_response(rid, -32600, "Invalid Request", status_code=400)

    # Notifications have no id. Only acknowledge them; never run tools without a request id.
    if "id" not in body:
        return Response(status_code=204)
    rid = body["id"]
    method = body["method"]
    params = body.get("params") or {}
    if not isinstance(params, dict):
        return _error_response(rid, -32600, "Invalid Request", status_code=400)
    if method == "notifications/initialized":
        return Response(status_code=204)
    if method == "initialize":
        if params.get("protocolVersion") != PROTOCOL_VERSION:
            return _error_response(rid, -32602, "Unsupported protocol version", status_code=400)
        result = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                  "serverInfo": {"name": "reimora", "version": config.VERSION}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        if not isinstance(params.get("name"), str):
            return _error_response(rid, -32602, "Tool name is required", status_code=400)
        return _call_tool(rid, params)
    else:
        return _error_response(rid, -32601, "Method not found")
    return _response(rid, result)
