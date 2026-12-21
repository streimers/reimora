"""P3a-1: Betrieb — Dump, Spiegel (mit Geheim-Ausnahme), Drive-Eingang, Status/Webhook, Scheduler, Google-OAuth."""
import io
import json
import os
import sqlite3
import threading
import urllib.parse
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from app import betrieb, config, db, dokumente, google
from app.core import Fehler
from pdfhelper import pdf_mit_text

PW = "test-passwort-123"
PDF = pdf_mit_text([["Rechnung 4711"]])


@pytest.fixture
def opt(monkeypatch):
    def setze(**kw):
        for k, v in kw.items():
            monkeypatch.setenv("REIMORA_OPT_" + k.upper(), str(v))
    return setze


def _tz(y, m, d, h, mi):
    return datetime(y, m, d, h, mi, tzinfo=config.TZ)


# ---------------------------------------------------------------- Dump
def test_dump_konsistent_integrity_und_aufbewahrung(data_dir, conn):
    conn.execute("INSERT INTO objekt(bezeichnung) VALUES ('Wohnung im WAL')")   # steht (noch) im WAL, nicht in der Hauptdatei
    assert (config.db_path().parent / "reimora.sqlite-wal").exists()
    p = betrieb.dump_erstellen(tag=date(2026, 12, 1))
    assert p.name == "reimora-20261201.sqlite" and p.is_file()
    d = sqlite3.connect(p)
    assert d.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert d.execute("SELECT bezeichnung FROM objekt").fetchone()[0] == "Wohnung im WAL"
    assert d.execute("PRAGMA user_version").fetchone()[0] == 4
    d.close()
    for tag in range(2, 21):
        betrieb.dump_erstellen(tag=date(2026, 12, tag))
    namen = sorted(x.name for x in config.backup_dir().glob("reimora-*.sqlite"))
    assert len(namen) == 14 and namen[0] == "reimora-20261207.sqlite" and namen[-1] == "reimora-20261220.sqlite"
    assert not list(config.backup_dir().glob(".*"))                              # kein Temp-Rest


def test_dump_defekte_quelle_wirft(data_dir, tmp_path):
    kaputt = tmp_path / "x.sqlite"
    kaputt.write_bytes(b"das ist keine datenbank" * 100)
    with pytest.raises(Exception):
        betrieb.dump_erstellen(quelle=kaputt, ziel_dir=tmp_path / "b")
    assert not list((tmp_path / "b").glob("reimora-*"))


# ---------------------------------------------------------------- Spiegel
def _baum(basis):
    for rel, inhalt in {"Dokumente/a.pdf": b"A", "Dokumente/.upload-xyz": b"tmp", "Exporte/e.xlsx": b"E", "Fotos/f.jpg": b"F",
                        "Backup/reimora-20261201.sqlite": b"B", "Backup/.reimora-x.tmp": b"t",
                        ".geheim/google_token.json": b"GEHEIM", ".geheim/hermes.json": b"GEHEIM",
                        "Datenbank/reimora.sqlite": b"DB", "Eingang/neu.pdf": b"E", "Sonstiges/x.txt": b"S",
                        "Dokumente/unter/ordner/b.pdf": b"BB"}.items():
        p = basis / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(inhalt)


def test_spiegel_filter_laesst_geheimes_nie_durch(data_dir):
    _baum(data_dir)
    rels = {r for r, _ in betrieb._spiegel_dateien(data_dir)}
    assert rels == {"Dokumente/a.pdf", "Dokumente/unter/ordner/b.pdf", "Exporte/e.xlsx", "Fotos/f.jpg",
                    "Backup/reimora-20261201.sqlite"}
    for tabu in (".geheim/google_token.json", "Datenbank/reimora.sqlite", "Eingang/x.pdf", "Dokumente/.geheim/x", "x/y"):
        assert not betrieb.spiegel_pfad_erlaubt(tabu)
    assert betrieb.spiegel_pfad_erlaubt("Backup/reimora-20261201.sqlite")
    (data_dir / "Dokumente" / "link").symlink_to(data_dir / ".geheim" / "google_token.json")   # Symlink raus aus dem Baum
    assert "Dokumente/link" not in {r for r, _ in betrieb._spiegel_dateien(data_dir)}


class FakeDrive:
    """Ersetzt die Drive-Funktionen von google.py; merkt sich Uploads."""
    def __init__(self, mp):
        self.ordner, self.dateien, self.uploads, self.eingang = {}, {}, [], []
        self.inhalt = {}
        self.defekt = set()
        mp.setattr(google, "ordner_sicherstellen", self.ordner_sicherstellen)
        mp.setattr(google, "hochladen", self.hochladen)
        mp.setattr(google, "liste", lambda q, felder="": self.eingang)
        mp.setattr(google, "herunterladen", self.herunterladen)

    def ordner_sicherstellen(self, name, eltern="root"):
        return self.ordner.setdefault((eltern, name), f"F{len(self.ordner) + 1}")

    def hochladen(self, pfad, name, eltern, datei_id, mime):
        if name in self.defekt:
            raise google.GoogleFehler("Drive HTTP 500: kaputt")
        if datei_id and datei_id not in self.dateien:
            raise google.GoogleFehler("Drive HTTP 404: weg")
        fid = datei_id or f"D{len(self.dateien) + 1}"
        self.dateien[fid] = open(pfad, "rb").read()
        self.uploads.append((name, eltern, "update" if datei_id else "neu", open(pfad, "rb").read()))
        return fid

    def herunterladen(self, fid, ziel):
        open(ziel, "wb").write(self.inhalt[fid])
        return len(self.inhalt[fid])


def test_spiegel_laeuft_inkrementell_ohne_loeschen_und_ohne_geheimnis(data_dir, conn, monkeypatch):
    _baum(data_dir)
    fd = FakeDrive(monkeypatch)
    t = betrieb.lauf_spiegel()
    assert t == "Spiegel: 5 neu, 0 geändert, 0 unverändert"
    hochgeladen = b"".join(u[3] for u in fd.uploads)
    assert b"GEHEIM" not in hochgeladen and b"DB" not in hochgeladen
    assert {u[0] for u in fd.uploads} == {"a.pdf", "b.pdf", "e.xlsx", "f.jpg", "reimora-20261201.sqlite"}
    assert betrieb.lauf_spiegel() == "Spiegel: 0 neu, 0 geändert, 5 unverändert"                 # zweiter Lauf: nichts
    (data_dir / "Dokumente" / "a.pdf").write_bytes(b"A-neu")
    assert betrieb.lauf_spiegel() == "Spiegel: 0 neu, 1 geändert, 4 unverändert"
    assert fd.uploads[-1][:3] == ("a.pdf", fd.uploads[0][1], "update")                           # gleiche Drive-Datei, kein Duplikat
    (data_dir / "Dokumente" / "a.pdf").unlink()                                                  # lokal gelöscht → Drive bleibt
    assert betrieb.lauf_spiegel().startswith("Spiegel: 0 neu, 0 geändert")
    assert "D1" in fd.dateien
    st = json.loads((config.geheim_dir() / "spiegel-letzte.json").read_text())
    assert st["fehler"] == 0 and (config.geheim_dir() / "spiegel-stand.json").stat().st_mode & 0o777 == 0o600


def test_spiegel_fehler_einzelner_datei_wird_gemeldet_rest_laeuft(data_dir, conn, monkeypatch):
    _baum(data_dir)
    fd = FakeDrive(monkeypatch)
    fd.defekt = {"e.xlsx"}
    with pytest.raises(Fehler, match="1 Fehler.*e.xlsx"):
        betrieb.lauf_spiegel()
    assert len(fd.uploads) == 4
    fd.defekt = set()
    assert betrieb.lauf_spiegel() == "Spiegel: 1 neu, 0 geändert, 4 unverändert"                 # nachgeholt


def test_spiegel_datei_in_drive_geloescht_wird_neu_angelegt(data_dir, conn, monkeypatch):
    _baum(data_dir)
    fd = FakeDrive(monkeypatch)
    betrieb.lauf_spiegel()
    fd.dateien.clear()                                                                           # jemand hat in Drive aufgeräumt
    (data_dir / "Exporte" / "e.xlsx").write_bytes(b"E2")
    assert "1 geändert" in betrieb.lauf_spiegel() and fd.uploads[-1][2] == "neu"


# ---------------------------------------------------------------- Drive-Eingang
def _dfile(i, name, size=10):
    return {"id": i, "name": name, "mimeType": "application/pdf", "size": str(size)}


def test_eingang_kollision_nie_ueberschreiben_dedupe_und_filter(data_dir, conn, monkeypatch):
    fd = FakeDrive(monkeypatch)
    (data_dir / "Eingang").mkdir(exist_ok=True)
    (data_dir / "Eingang" / "rechnung.pdf").write_bytes(b"%PDF-vorhanden")           # liegt schon da
    fd.inhalt = {"d1": PDF, "d2": PDF + b"\n%zwei", "d3": b"nicht pdf", "d4": b"%PDF-4", "d5": b"MZ"}
    fd.eingang = [_dfile("d1", "rechnung.pdf"), _dfile("d2", "rechnung.pdf"), _dfile("d3", "kaputt.pdf"),
                  _dfile("d4", "ordner.exe"), {"id": "d6", "name": "Unterordner", "mimeType": "application/vnd.google-apps.folder"},
                  _dfile("d7", "riesig.pdf", size=99_000_000)]
    t = betrieb.lauf_eingang()
    assert t.startswith("Eingang: 2 neu, 0 bekannt, 3 übersprungen")
    namen = sorted(p.name for p in (data_dir / "Eingang").iterdir())
    assert namen == ["rechnung-2.pdf", "rechnung-3.pdf", "rechnung.pdf"]                # nichts überschrieben
    assert (data_dir / "Eingang" / "rechnung.pdf").read_bytes() == b"%PDF-vorhanden"
    rows = conn.execute("SELECT dateiname, drive_datei_id, herkunft, status FROM eingang ORDER BY id").fetchall()
    assert [(r["dateiname"], r["drive_datei_id"], r["herkunft"], r["status"]) for r in rows] == [
        ("rechnung-2.pdf", "d1", "Ordner", "offen"), ("rechnung-3.pdf", "d2", "Ordner", "offen")]
    assert not [p for p in (data_dir / "Eingang").iterdir() if p.name.startswith(".")]  # kein Temp-Rest
    # zweiter Lauf: Erfolg steht in eingang.drive_datei_id → nichts doppelt
    assert betrieb.lauf_eingang().startswith("Eingang: 0 neu, 2 bekannt")
    assert conn.execute("SELECT COUNT(*) FROM eingang").fetchone()[0] == 2


def test_eingang_bekanntes_dokument_wird_nicht_nochmal_angelegt(data_dir, conn, monkeypatch):
    fd = FakeDrive(monkeypatch)
    dok = dokumente.speichern(conn, io.BytesIO(PDF), "alt.pdf", None, "Rechnung")
    fd.inhalt = {"d1": PDF}
    fd.eingang = [_dfile("d1", "neu.pdf")]
    assert betrieb.lauf_eingang().startswith("Eingang: 0 neu, 1 bekannt")
    r = conn.execute("SELECT * FROM eingang").fetchone()
    assert r["status"] == "erledigt" and r["ziel"] == f"dokument:{dok['id']}" and r["drive_datei_id"] == "d1"
    assert not list((data_dir / "Eingang").glob("*.pdf"))
    assert betrieb.lauf_eingang().startswith("Eingang: 0 neu, 1 bekannt")


def test_eingang_gleicher_inhalt_wie_upload_vermerkt_nur_drive_id(data_dir, conn, monkeypatch):
    from app import eingang
    e = eingang.hochladen(conn, io.BytesIO(PDF), "scan.pdf")
    fd = FakeDrive(monkeypatch)
    fd.inhalt = {"d1": PDF}
    fd.eingang = [_dfile("d1", "scan.pdf")]
    assert betrieb.lauf_eingang().startswith("Eingang: 0 neu, 1 bekannt")
    assert conn.execute("SELECT drive_datei_id FROM eingang WHERE id=?", (e["id"],)).fetchone()[0] == "d1"
    assert conn.execute("SELECT COUNT(*) FROM eingang").fetchone()[0] == 1


# ---------------------------------------------------------------- Status, Webhook, Scheduler

def test_lauf_melden_unterscheidet_schnelle_wiederholungen(data_dir, conn, monkeypatch):
    momente = iter([_tz(2026, 12, 21, 3, 0).replace(microsecond=1),
                    _tz(2026, 12, 21, 3, 0).replace(microsecond=2)])
    monkeypatch.setattr(config, "jetzt", lambda: next(momente))
    monkeypatch.setattr(config, "heute", lambda: date(2026, 12, 21))
    a = betrieb.lauf_melden("dump", True, "eins")
    b = betrieb.lauf_melden("dump", True, "zwei")
    assert a["zeit"] != b["zeit"]


class Hook(BaseHTTPRequestHandler):
    empfangen = []

    def do_POST(self):
        Hook.empfangen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200); self.send_header("Content-Length", "0"); self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture
def webhook():
    Hook.empfangen = []
    srv = HTTPServer(("127.0.0.1", 0), Hook)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/api/webhook/reimora-test"
    srv.shutdown()


def test_fehlerlauf_status_datei_banner_und_webhook(data_dir, conn, opt, webhook):
    opt(google_aktiv="true", ha_webhook_url=webhook)
    r = betrieb.ausfuehren("eingang")                                         # Google nicht verbunden
    assert r["ok"] is False and "nicht verbunden" in r["meldung"] and r["webhook"] == "gesendet (HTTP 200)"
    assert Hook.empfangen[0]["lauf"] == "eingang" and "nicht verbunden" in Hook.empfangen[0]["meldung"] and Hook.empfangen[0]["zeit"]
    f = config.geheim_dir() / "lauf-status.json"
    d = json.loads(f.read_text())
    assert d["lauf"] == "eingang" and d["ok"] is False and d["zeit"] and d["meldung"] and f.stat().st_mode & 0o777 == 0o600
    s = betrieb.betrieb_status()
    assert [x["lauf"] for x in s["fehler"]] == ["eingang"]
    # später Erfolg desselben Laufs löscht den roten Hinweis
    opt(google_aktiv="false")
    assert betrieb.ausfuehren("eingang")["ok"] is True
    assert betrieb.betrieb_status()["fehler"] == []


def test_webhook_ausfall_kippt_den_lauf_nicht(data_dir, conn, opt):
    opt(google_aktiv="true", ha_webhook_url="http://127.0.0.1:9/nirgends")
    r = betrieb.ausfuehren("eingang")
    assert r["ok"] is False and r["webhook"].startswith("Fehler")
    opt(ha_webhook_url="")
    assert betrieb.ausfuehren("eingang")["webhook"] == "keine URL"


def test_schalter_aus_uebersprungen(data_dir, conn, opt):
    opt(dump_aktiv="false", google_aktiv="false")
    assert "übersprungen" in betrieb.ausfuehren("dump")["meldung"]
    assert "übersprungen" in betrieb.ausfuehren("spiegel")["meldung"]
    assert not list(config.backup_dir().glob("reimora-*"))
    assert betrieb.ausfuehren("dump", manuell=True)["ok"] is True                 # Knopf geht trotzdem


def test_scheduler_zeiten_nachholen_und_ein_lauf_pro_tag(data_dir, conn, opt, monkeypatch):
    opt(google_aktiv="false")
    monkeypatch.setattr(config, "heute", lambda: date(2026, 12, 21))
    gelaufen = []
    monkeypatch.setattr(betrieb, "ausfuehren", lambda lauf, manuell=False: (gelaufen.append(lauf), betrieb.lauf_melden(lauf, True, "ok"))[1])
    assert betrieb.tick(_tz(2026, 12, 21, 2, 59)) == []                           # vor 03:00 nichts
    assert betrieb.tick(_tz(2026, 12, 21, 3, 5)) == ["dump", "spiegel"]            # Dump zuerst, direkt danach Spiegel
    assert betrieb.tick(_tz(2026, 12, 21, 3, 20)) == ["eingang"]
    assert betrieb.tick(_tz(2026, 12, 21, 3, 21)) == []                           # nicht doppelt am selben Tag
    assert betrieb.tick(_tz(2026, 12, 21, 23, 59)) == []
    # Restart mittags nach verpasstem Lauf: alles wird nachgeholt
    s = betrieb.status_lesen(); s["laeufe"] = {}; betrieb._json_schreiben(betrieb._status_pfad(), s)
    assert betrieb.tick(_tz(2026, 12, 22, 12, 0)) == ["dump", "spiegel", "eingang"]


def test_ein_lauf_zur_zeit(data_dir, conn):
    assert betrieb._lock.acquire(blocking=False)
    try:
        with pytest.raises(Fehler, match="anderer Betriebslauf"):
            betrieb.ausfuehren("dump")
        assert betrieb.tick(_tz(2026, 12, 21, 4, 0)) == []                        # Tick weicht still aus
    finally:
        betrieb._lock.release()


# ---------------------------------------------------------------- Google OAuth
def _client_secret():
    config.geheim_dir().mkdir(parents=True, exist_ok=True)
    (config.geheim_dir() / "client_secret.json").write_text(json.dumps({"installed": {"client_id": "cid", "client_secret": "csec"}}))


def test_oauth_url_pkce_code_token_refresh_abmelden(data_dir, monkeypatch):
    _client_secret()
    url = google.auth_url()
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert q["redirect_uri"] == ["http://localhost:8765/"] and q["scope"] == [google.SCOPE]
    assert q["code_challenge_method"] == ["S256"] and q["access_type"] == ["offline"] and q["client_id"] == ["cid"]
    pend = json.loads((config.geheim_dir() / "google_pending.json").read_text())
    import base64, hashlib
    assert q["code_challenge"][0] == base64.urlsafe_b64encode(hashlib.sha256(pend["code_verifier"].encode()).digest()).rstrip(b"=").decode()
    calls = []

    def fake(method, url, headers=None, data=None, timeout=60):
        calls.append(urllib.parse.parse_qs(data.decode()))
        return 200, json.dumps({"access_token": f"AT{len(calls)}", "refresh_token": "RT", "expires_in": 3600, "scope": google.SCOPE}).encode(), {}
    monkeypatch.setattr(google, "_http", fake)
    with pytest.raises(Fehler, match="state"):
        google.code_einloesen("http://localhost:8765/?state=falsch&code=4/0abc")
    assert not (config.geheim_dir() / "google_token.json").exists()
    st = google.code_einloesen(f"http://localhost:8765/?state={pend['state']}&code=4/0abc&scope=x")
    assert st["verbunden"] is True
    assert calls[0]["code"] == ["4/0abc"] and calls[0]["code_verifier"] == [pend["code_verifier"]] and calls[0]["grant_type"] == ["authorization_code"]
    tok = config.geheim_dir() / "google_token.json"
    assert tok.stat().st_mode & 0o777 == 0o600 and not (config.geheim_dir() / "google_pending.json").exists()
    assert google.access_token() == "AT1"                                       # noch gültig → kein Refresh
    t = json.loads(tok.read_text()); t["expires_at"] = 0; tok.write_text(json.dumps(t))
    assert google.access_token() == "AT2" and calls[1]["grant_type"] == ["refresh_token"] and calls[1]["refresh_token"] == ["RT"]
    assert google.abmelden()["verbunden"] is False and not tok.exists()


def test_oauth_fehlerfaelle(data_dir, monkeypatch):
    with pytest.raises(Fehler, match="client_secret"):
        google.auth_url()
    _client_secret()
    with pytest.raises(Fehler, match="Kein Anmeldevorgang"):
        google.code_einloesen("abc")
    google.auth_url()
    monkeypatch.setattr(google, "_http", lambda *a, **k: (400, b'{"error":"invalid_grant","error_description":"Bad Request"}', {}))
    with pytest.raises(Fehler, match="Google lehnt ab: Bad Request"):
        google.code_einloesen("4/0abc")
    monkeypatch.setattr(google, "_http", lambda *a, **k: (200, json.dumps({"access_token": "a", "refresh_token": "r", "scope": "nur-mail"}).encode(), {}))
    with pytest.raises(Fehler, match="Drive-Scope"):
        google.code_einloesen("4/0abc")
    with pytest.raises(Fehler, match="nicht verbunden"):
        google.access_token()


def test_drive_aufrufe_retry_und_401_refresh(data_dir, monkeypatch):
    _client_secret()
    config.geheim_dir().mkdir(parents=True, exist_ok=True)
    (config.geheim_dir() / "google_token.json").write_text(json.dumps({"refresh_token": "RT", "access_token": "A0", "expires_at": 9e12}))
    monkeypatch.setattr(google.time, "sleep", lambda s: None)
    seq = iter([(503, b"", {}), (401, b"", {}), (200, json.dumps({"files": [{"id": "x", "name": "n"}]}).encode(), {})])
    gesehen = []

    def fake(method, url, headers=None, data=None, timeout=60):
        if url == google.TOKEN_URL:
            return 200, json.dumps({"access_token": "A1", "expires_in": 3600}).encode(), {}
        gesehen.append(headers["Authorization"])
        return next(seq)
    monkeypatch.setattr(google, "_http", fake)
    assert google.liste("name='x'") == [{"id": "x", "name": "n"}]
    assert gesehen == ["Bearer A0", "Bearer A0", "Bearer A1"]                    # 503 → Retry, 401 → frisches Token


# ---------------------------------------------------------------- API
@pytest.fixture
def c(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        assert cl.post("/api/login", json={"passwort": PW}).status_code == 200
        yield cl


def test_api_betrieb_und_google(c, opt, webhook, monkeypatch):
    s = c.get("/api/betrieb/status").json()
    assert s["fehler"] == [] and s["schalter"]["dump"] is True
    assert c.get("/api/admin/google").json() == {"aktiviert": False, "client_vorhanden": False, "verbunden": False}
    r = c.post("/api/admin/google/url")
    assert r.status_code == 422 and "google_aktiv" in r.json()["detail"]
    opt(google_aktiv="true", ha_webhook_url=webhook)
    assert c.post("/api/admin/google/url").status_code == 422                     # client_secret fehlt
    _client_secret()
    assert c.post("/api/admin/google/url").json()["url"].startswith(google.AUTH_URL)
    assert c.post("/api/admin/google/abmelden").json()["verbunden"] is False
    # Dump per Knopf, Fehlerlauf → roter Hinweis
    assert c.post("/api/betrieb/lauf", json={"lauf": "dump"}).status_code == 202
    assert c.post("/api/betrieb/lauf", json={"lauf": "unfug"}).status_code == 422
    import time
    for _ in range(50):
        if "dump" in c.get("/api/betrieb/status").json()["laeufe"]:
            break
        time.sleep(0.1)
    assert c.get("/api/betrieb/status").json()["laeufe"]["dump"]["ok"] is True
    assert c.post("/api/betrieb/lauf", json={"lauf": "eingang"}).status_code == 202
    for _ in range(50):
        if c.get("/api/betrieb/status").json()["fehler"]:
            break
        time.sleep(0.1)
    f = c.get("/api/betrieb/status").json()["fehler"]
    assert f and f[0]["lauf"] == "eingang" and Hook.empfangen


def test_api_hermes_admin(c):
    assert c.get("/api/admin/hermes").json()["token_gesetzt"] is False
    assert c.put("/api/admin/hermes", json={"token": "kurz"}).status_code == 422
    r = c.put("/api/admin/hermes", json={"token": "x" * 24}).json()
    assert r["token_gesetzt"] is True and "x" * 24 not in json.dumps(r)
    assert c.post("/api/admin/hermes/pruefen").status_code == 422                 # CA fehlt


def test_migration_003_von_user_version_2_ohne_datenverlust(data_dir):
    c = db.connect()
    sql = db._migrations()
    assert [n for n, _ in sql] == [1, 2, 3, 4]
    for n, s in sql[:2]:
        c.execute("BEGIN IMMEDIATE")
        for stmt in db._split(s):
            c.execute(stmt)
        c.execute(f"PRAGMA user_version = {n}")
        c.execute("COMMIT")
    c.execute("INSERT INTO dokument(dateipfad,dateiname,sha256,groesse,mime,titel) VALUES ('a.pdf','a.pdf','s',1,'application/pdf','Alt')")
    c.execute("INSERT INTO eingang(dateiname,anzeigename,sha256,groesse,mime,herkunft) VALUES ('e.pdf','e.pdf','s2',1,'application/pdf','Upload')")
    assert db.migrate(c) == 4 and db.migrate(c) == 4
    d = c.execute("SELECT * FROM dokument").fetchone()
    assert d["titel"] == "Alt" and d["art"] is None and d["text_stand"] is None
    assert c.execute("SELECT drive_datei_id FROM eingang").fetchone()[0] is None
    assert c.execute("SELECT COUNT(*) FROM dokument_fakt").fetchone()[0] == 0
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    c.execute("INSERT INTO dokument_fakt(dokument_id,art,feld,wert,beleg_seite,beleg_zitat,quelle) VALUES (1,'Mietvertrag','miete','1',1,'z','bestaetigt')")
    with pytest.raises(sqlite3.IntegrityError):                                    # ein bestätigter Fakt je Feld
        c.execute("INSERT INTO dokument_fakt(dokument_id,art,feld,wert,beleg_seite,beleg_zitat,quelle) VALUES (1,'Mietvertrag','miete','2',1,'z','bestaetigt')")
    c.close()
