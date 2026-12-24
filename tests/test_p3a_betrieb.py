"""Umbau 1: Betrieb — Dump (Scheduler + Knopf), Dump einspielen, Export-Läufe, Status/Webhook, Altlasten."""
import io
import json
import sqlite3
import threading
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import betrieb, config, db
from app.core import Fehler

PW = "test-passwort-123"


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
    p = betrieb.dump_erstellen(zeit=_tz(2026, 12, 1, 3, 0))
    assert p.name == "reimora-20261201-030000.sqlite" and p.is_file()
    d = sqlite3.connect(p)
    assert d.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert d.execute("SELECT bezeichnung FROM objekt").fetchone()[0] == "Wohnung im WAL"
    assert d.execute("PRAGMA user_version").fetchone()[0] == db.neueste_version() == 12
    d.close()
    # gleiche Sekunde → eigener Name, nichts überschrieben
    assert betrieb.dump_erstellen(zeit=_tz(2026, 12, 1, 3, 0)).name == "reimora-20261201-030000-2.sqlite"
    for tag in range(2, 21):
        betrieb.dump_erstellen(zeit=_tz(2026, 12, tag, 3, 0))
    namen = sorted(x.name for x in config.backup_dir().glob("reimora-*.sqlite"))
    assert len(namen) == 14 and namen[0] == "reimora-20261207-030000.sqlite" and namen[-1] == "reimora-20261220-030000.sqlite"
    assert not list(config.backup_dir().glob(".*"))                              # kein Temp-Rest


def test_dump_defekte_quelle_wirft(data_dir, tmp_path):
    kaputt = tmp_path / "x.sqlite"
    kaputt.write_bytes(b"das ist keine datenbank" * 100)
    with pytest.raises(Exception):
        betrieb.dump_erstellen(quelle=kaputt, ziel_dir=tmp_path / "b")
    assert not list((tmp_path / "b").glob("reimora-*"))


def test_vor_restore_wird_nie_gekuerzt(data_dir, conn):
    s = betrieb.dump_erstellen(zeit=_tz(2026, 1, 1, 3, 0), praefix="vor-restore")
    for tag in range(1, 20):
        betrieb.dump_erstellen(zeit=_tz(2026, 12, tag, 3, 0))
    assert s.is_file() and s.name == "vor-restore-20260101-030000.sqlite"
    assert len(list(config.backup_dir().glob("reimora-*.sqlite"))) == 14


# ---------------------------------------------------------------- Status, Webhook
def test_lauf_melden_unterscheidet_schnelle_wiederholungen(data_dir, conn, monkeypatch):
    momente = iter([_tz(2026, 12, 21, 3, 0).replace(microsecond=1),
                    _tz(2026, 12, 21, 3, 0).replace(microsecond=2)])
    monkeypatch.setattr(config, "jetzt", lambda: next(momente))
    a = betrieb.lauf_melden("dump", True, "eins")
    b = betrieb.lauf_melden("dump", True, "zwei")
    assert a["zeit"] != b["zeit"] and a["tag"] == "2026-12-21"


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


_original_lauf_dump = betrieb.lauf_dump


def _kaputt(monkeypatch, name="lauf_dump"):
    def boom(*a, **k):
        raise Fehler("Platte voll")
    monkeypatch.setattr(betrieb, name, boom)


def test_fehlerlauf_status_datei_banner_und_webhook(data_dir, conn, opt, webhook, monkeypatch):
    opt(ha_webhook_url=webhook)
    _kaputt(monkeypatch)
    r = betrieb.ausfuehren("dump")
    assert r["ok"] is False and "Platte voll" in r["meldung"] and r["webhook"] == "gesendet (HTTP 200)"
    assert Hook.empfangen[0]["lauf"] == "dump" and Hook.empfangen[0]["zeit"]
    f = config.geheim_dir() / "lauf-status.json"
    d = json.loads(f.read_text())
    assert d["lauf"] == "dump" and d["ok"] is False and f.stat().st_mode & 0o777 == 0o600
    assert [x["lauf"] for x in betrieb.betrieb_status()["fehler"]] == ["dump"]
    monkeypatch.setattr(betrieb, "lauf_dump", _original_lauf_dump)             # nicht monkeypatch.undo(): das würde auch das Datenverzeichnis zurücksetzen
    opt(ha_webhook_url="")
    assert betrieb.ausfuehren("dump")["ok"] is True                           # späterer Erfolg löscht den roten Hinweis
    assert betrieb.betrieb_status()["fehler"] == []


def test_webhook_ausfall_kippt_den_lauf_nicht(data_dir, conn, opt, monkeypatch):
    opt(ha_webhook_url="http://127.0.0.1:9/nirgends")
    _kaputt(monkeypatch)
    r = betrieb.ausfuehren("dump")
    assert r["ok"] is False and r["webhook"].startswith("Fehler")
    opt(ha_webhook_url="")
    assert betrieb.ausfuehren("dump")["webhook"] == "keine URL"


def test_schalter_aus_uebersprungen(data_dir, conn, opt):
    opt(dump_aktiv="false", export_aktiv="false")
    assert "übersprungen" in betrieb.ausfuehren("dump")["meldung"]
    assert "übersprungen" in betrieb.ausfuehren("export")["meldung"]
    assert not list(config.backup_dir().glob("reimora-*")) and not list(config.exporte_dir().glob("*.xlsx"))
    assert betrieb.ausfuehren("dump", manuell=True)["ok"] is True                 # Knopf geht trotzdem
    assert betrieb.betrieb_status()["schalter"] == {"dump": False, "export": False}
    with pytest.raises(Fehler):
        betrieb.ausfuehren("spiegel")                                             # entfernte Läufe gibt es nicht mehr
    with pytest.raises(Fehler):
        betrieb.ausfuehren("eingang")


# ---------------------------------------------------------------- Scheduler
@pytest.fixture
def faelschung(monkeypatch):
    """ausfuehren schreibt nur den Status; die Uhr ist die übergebene."""
    gelaufen = []
    monkeypatch.setattr(betrieb, "ausfuehren", lambda lauf, manuell=False, jetzt=None:
                        (gelaufen.append(lauf), betrieb.lauf_melden(lauf, True, "ok", jetzt))[1])
    return gelaufen


def test_scheduler_dump_taeglich_ein_lauf_pro_tag(data_dir, conn, faelschung):
    assert betrieb.tick(_tz(2026, 12, 21, 2, 59)) == []                           # vor 03:00 nichts
    assert betrieb.tick(_tz(2026, 12, 21, 3, 5)) == ["dump"]                      # 21. → kein Export (nie gelaufen, nicht der 1.)
    assert betrieb.tick(_tz(2026, 12, 21, 3, 6)) == []                            # nicht doppelt am selben Tag
    assert betrieb.tick(_tz(2026, 12, 21, 23, 59)) == []
    assert betrieb.tick(_tz(2026, 12, 22, 3, 0)) == ["dump"]
    s = betrieb.status_lesen(); s["laeufe"] = {}; betrieb._json_schreiben(betrieb._status_pfad(), s)
    assert betrieb.tick(_tz(2026, 12, 23, 12, 0)) == ["dump"]                      # Restart mittags: verpassten Dump nachholen


def test_scheduler_export_am_ersten_nach_dem_dump_und_nur_einmal(data_dir, conn, faelschung):
    assert betrieb.tick(_tz(2027, 1, 1, 2, 59)) == []
    assert betrieb.tick(_tz(2027, 1, 1, 3, 0)) == ["dump", "export"]               # Reihenfolge: Dump zuerst
    assert faelschung == ["dump", "export"]
    assert betrieb.tick(_tz(2027, 1, 1, 3, 1)) == []
    assert betrieb.tick(_tz(2027, 1, 1, 23, 59)) == []
    assert betrieb.tick(_tz(2027, 1, 2, 3, 0)) == ["dump"]                         # 2.1.: nur Dump
    assert betrieb.tick(_tz(2027, 1, 31, 3, 0)) == ["dump"]
    assert betrieb.tick(_tz(2027, 2, 1, 3, 0)) == ["dump", "export"]               # nächster Monat


def test_scheduler_export_holt_verpassten_monat_nach(data_dir, conn, faelschung):
    betrieb.lauf_melden("export", True, "ok", _tz(2026, 12, 1, 3, 0))
    assert betrieb.tick(_tz(2027, 1, 15, 8, 0)) == ["dump", "export"]               # Add-on war am 1.1. aus
    assert betrieb.tick(_tz(2027, 1, 15, 9, 0)) == []


def test_ein_lauf_zur_zeit(data_dir, conn):
    assert betrieb._lock.acquire(blocking=False)
    try:
        with pytest.raises(Fehler, match="anderer Betriebslauf"):
            betrieb.ausfuehren("dump")
        assert betrieb.tick(_tz(2026, 12, 21, 4, 0)) == []                        # Tick weicht still aus
        with pytest.raises(Fehler, match="anderer Betriebslauf"):
            betrieb.dump_jetzt()
    finally:
        betrieb._lock.release()


# ---------------------------------------------------------------- Export-Lauf
def test_lauf_export_monat_und_jahresabschluss(data_dir, conn):
    c = conn
    c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,bezahlt,datum_zahlung,steuerjahr) "
              "VALUES (2026,'Reparatur',12345,'Ausgabe','ja','2026-06-01',2026)")
    t = betrieb.lauf_export(_tz(2027, 1, 1, 3, 0))
    namen = sorted(p.name for p in config.exporte_dir().glob("*.xlsx"))
    assert namen == ["Reimora-Finanz-export-2026-jahresabschluss.xlsx", "Reimora-Finanz-export-2027-01.xlsx",
                     "Reimora-Vollexport-2027-01.xlsx"]
    assert all(n in t for n in namen)
    ja = load_workbook(config.exporte_dir() / "Reimora-Finanz-export-2026-jahresabschluss.xlsx")
    assert "2026" in ja.sheetnames
    # anderer Monat: nur Monatsexporte (Jahresabschluss nur im Januar)
    betrieb.lauf_export(_tz(2027, 2, 1, 3, 0))
    namen = sorted(p.name for p in config.exporte_dir().glob("*.xlsx"))
    assert len(namen) == 5 and "Reimora-Vollexport-2027-02.xlsx" in namen
    # nie überschreiben: gleicher Monat nochmal → -2
    betrieb.lauf_export(_tz(2027, 2, 1, 3, 5))
    assert (config.exporte_dir() / "Reimora-Vollexport-2027-02-2.xlsx").is_file()
    assert not list(config.exporte_dir().glob("*.tmp"))


def test_lauf_export_manuell_mit_zeitstempel(data_dir, conn):
    betrieb.lauf_export(_tz(2026, 12, 23, 14, 7), monat=False)
    assert sorted(p.name for p in config.exporte_dir().glob("*.xlsx")) == [
        "Reimora-Finanz-export-2026-12-23-1407.xlsx", "Reimora-Vollexport-2026-12-23-1407.xlsx"]


# ---------------------------------------------------------------- Altlasten (0.3.x)
def betrieb_status_roh():
    return [{"lauf": k, **v} for k, v in betrieb.status_lesen()["laeufe"].items() if not v["ok"]]


def test_altlasten_bereinigung_sha_pruefung_und_status(data_dir, conn):
    import hashlib
    basis = config.data_dir()
    (basis / "Dokumente").mkdir(); (basis / "Eingang").mkdir(); (basis / "Fotos").mkdir()
    (basis / "Dokumente" / "alt.pdf").write_bytes(b"%PDF-alt")
    (basis / "Dokumente" / "bekannt.pdf").write_bytes(b"%PDF-bekannt")
    (basis / "Eingang" / "x.pdf").write_bytes(b"%PDF-eingang")
    (basis / "Eingang" / "import-1.xlsx").write_bytes(b"PK\x03\x04")
    sha = hashlib.sha256(b"%PDF-bekannt").hexdigest()
    conn.execute("INSERT INTO dokument(dateipfad,dateiname,sha256,groesse,mime,titel) VALUES ('b.pdf','b.pdf',?,1,'application/pdf','B')", (sha,))
    g = config.geheim_dir()
    for n in ("google_token.json", "client_secret.json", "hermes.json", "hermes-ca.crt", "google_pending.json",
              "spiegel-stand.json", "spiegel-letzte.json"):
        (g / n).write_text("GEHEIM")
    betrieb.lauf_melden("spiegel", False, "alter Fehler")
    betrieb.lauf_melden("dump", True, "ok")
    assert [f["lauf"] for f in betrieb_status_roh()] == ["spiegel"]            # vorher: alter Fehler im Status
    erg = betrieb.altlasten_bereinigen()
    assert erg["dateien"] == 3 and erg["behalten"] == 1
    assert not (basis / "Eingang").exists() and not (basis / "Fotos").exists()
    assert (basis / "Dokumente" / "bekannt.pdf").exists() and not (basis / "Dokumente" / "alt.pdf").exists()   # per sha256 geschützt
    assert [p.name for p in g.iterdir()] == ["lauf-status.json"]
    assert "spiegel" not in betrieb.status_lesen()["laeufe"] and betrieb.betrieb_status()["fehler"] == []   # kein rotes Banner
    assert betrieb.status_lesen()["lauf"] == "dump"
    assert betrieb.altlasten_bereinigen()["dateien"] == 0                                                    # idempotent


def test_start_raeumt_altlasten_auf(data_dir):
    (config.data_dir() / "Eingang").mkdir()
    (config.data_dir() / "Eingang" / "x.pdf").write_bytes(b"%PDF-x")
    (config.geheim_dir() / "hermes.json").write_text("{}")
    from app.main import app
    with TestClient(app, base_url="http://testserver"):
        pass
    assert not (config.data_dir() / "Eingang").exists() and not (config.geheim_dir() / "hermes.json").exists()


# ---------------------------------------------------------------- Dump einspielen (Funktion)
def _dump_mit(conn_, bezeichnung):
    conn_.execute("INSERT INTO objekt(bezeichnung) VALUES (?)", (bezeichnung,))
    return betrieb.dump_erstellen(zeit=_tz(2026, 12, 1, 3, 0))


def test_einspielen_roundtrip_sicherung_und_sessions(data_dir, conn):
    p = _dump_mit(conn, "Stand A")
    conn.execute("INSERT INTO objekt(bezeichnung) VALUES ('Stand B nach dem Dump')")
    conn.execute("INSERT INTO session(token_hash,erstellt,zuletzt,laeuft_ab) VALUES ('h','2026-12-23','2026-12-23','2027-03-23')")
    r = betrieb.dump_einspielen(io.BytesIO(p.read_bytes()))
    assert r["ok"] and r["sicherung"].startswith("vor-restore-") and r["version"] == 12
    c2 = db.connect()
    try:
        assert [x[0] for x in c2.execute("SELECT bezeichnung FROM objekt")] == ["Stand A"]
        assert c2.execute("SELECT token_hash FROM session").fetchall()[0][0] == "h"            # Sitzung des Ist-Stands bleibt
        assert c2.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c2.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        c2.close()
    s = sqlite3.connect(config.backup_dir() / r["sicherung"])                                   # Ist-Stand vorher gesichert
    assert [x[0] for x in s.execute("SELECT bezeichnung FROM objekt")] == ["Stand A", "Stand B nach dem Dump"]
    s.close()
    assert not [x for x in config.backup_dir().iterdir() if x.name.startswith(".")]            # kein Temp-Rest


def test_einspielen_lehnt_ab_und_laesst_ist_stand_unberuehrt(data_dir, conn, tmp_path):
    conn.execute("INSERT INTO objekt(bezeichnung) VALUES ('Ist')")
    vorher = sorted(config.backup_dir().iterdir())

    def versuch(inhalt):
        with pytest.raises(Fehler) as e:
            betrieb.dump_einspielen(io.BytesIO(inhalt))
        return str(e.value)
    assert "leer" in versuch(b"")
    assert "keine SQLite" in versuch(b"Hallo" * 100)
    defekt = tmp_path / "d.sqlite"
    c = sqlite3.connect(defekt); c.execute("CREATE TABLE t(a)"); c.commit(); c.close()
    assert "Kein Reimora-Dump" in versuch(defekt.read_bytes())                                # fremde Datenbank
    zukunft = betrieb.dump_erstellen(zeit=_tz(2026, 12, 2, 3, 0))
    c = sqlite3.connect(zukunft); c.execute("PRAGMA user_version = 99"); c.commit(); c.close()
    assert "neueren Version" in versuch(zukunft.read_bytes())
    c = sqlite3.connect(zukunft); c.execute("PRAGMA user_version = 5"); c.commit(); c.close()
    gut = zukunft.read_bytes()
    with pytest.raises(Fehler):                                                                # Datei mittendrin abgeschnitten
        betrieb.dump_einspielen(io.BytesIO(gut[: len(gut) // 2]))
    assert not list(config.backup_dir().glob("vor-restore-*"))                                 # abgelehnt vor jeder Sicherung/Änderung
    c2 = db.connect()
    assert c2.execute("SELECT bezeichnung FROM objekt").fetchone()[0] == "Ist"
    c2.close()


def test_einspielen_groessenlimit(data_dir, conn, monkeypatch):
    monkeypatch.setattr(config, "MAX_DUMP_BYTES", 100)
    with pytest.raises(Fehler, match="größer"):
        betrieb.dump_einspielen(io.BytesIO(b"x" * 500))
    assert not [x for x in config.backup_dir().iterdir() if x.name.startswith(".")]


def test_einspielen_aelterer_stand_wird_migriert(data_dir, tmp_path):
    """Dump aus 0.3.x (Schema v4, mit Dokumenten/Eingang/Fakten) → v5, Altdaten weg, Suche ohne Dokumenttexte."""
    from conftest import baue_db
    alt = tmp_path / "alt.sqlite"
    baue_db(alt, bis=4, mit_testdaten=True)
    ist = db.connect(); db.migrate(ist); ist.close()
    r = betrieb.dump_einspielen(io.BytesIO(alt.read_bytes()))
    assert r["version"] == 12 and "migriert auf v12" in r["meldung"]
    c = db.connect()
    try:
        assert c.execute("SELECT COUNT(*) FROM dokument").fetchone()[0] == 0
        assert not c.execute("SELECT name FROM sqlite_master WHERE name IN ('eingang','dokument_fakt')").fetchall()
        assert c.execute("SELECT COUNT(*) FROM zahlung").fetchone()[0] == 2
        assert not c.execute("SELECT 1 FROM suche WHERE typ='dokument'").fetchall()
    finally:
        c.close()


# ---------------------------------------------------------------- API
@pytest.fixture
def c(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        assert cl.post("/api/login", json={"passwort": PW}).status_code == 200
        yield cl


def test_api_dump_jetzt_liste_download(c, data_dir):
    r = c.post("/api/admin/dump")
    assert r.status_code == 200 and r.json()["datei"].startswith("reimora-") and r.json()["groesse"] > 0
    name = r.json()["datei"]
    assert [x["datei"] for x in c.get("/api/admin/dump").json()] == [name]
    dl = c.get(f"/api/admin/dump/{name}")
    assert dl.status_code == 200 and dl.content[:16] == b"SQLite format 3\x00"
    assert dl.headers["content-disposition"].startswith("attachment")
    for tabu in ("../Datenbank/reimora.sqlite", "..%2FDatenbank%2Freimora.sqlite", "reimora.sqlite", ".reimora-x.sqlite", "nix.sqlite",
                 "lauf-status.json"):
        assert c.get(f"/api/admin/dump/{tabu}").status_code in (404, 422), tabu
    (config.backup_dir() / "fremd.sqlite").write_bytes(b"x")                                   # Namensmuster greift
    assert c.get("/api/admin/dump/fremd.sqlite").status_code == 404
    assert c.get("/api/admin/dump").json()[0]["datei"] == name and len(c.get("/api/admin/dump").json()) == 1


def test_api_dump_einspielen(c, data_dir):
    c.post("/api/objekte", json={"bezeichnung": "Vorher"})
    name = c.post("/api/admin/dump").json()["datei"]
    c.post("/api/objekte", json={"bezeichnung": "Nachher"})
    dump = c.get(f"/api/admin/dump/{name}").content
    r = c.post("/api/admin/dump/einspielen", files={"datei": ("d.sqlite", io.BytesIO(dump))})
    assert r.status_code == 200 and r.json()["ok"] and r.json()["sicherung"].startswith("vor-restore-")
    assert [o["bezeichnung"] for o in c.get("/api/objekte").json()] == ["Vorher"]               # Sitzung gilt weiter (kein 401)
    bad = c.post("/api/admin/dump/einspielen", files={"datei": ("d.sqlite", io.BytesIO(b"nope"))})
    assert bad.status_code == 422 and "SQLite" in bad.json()["detail"]
    assert [o["bezeichnung"] for o in c.get("/api/objekte").json()] == ["Vorher"]


def test_api_betrieb_status_und_lauf(c, opt, webhook, monkeypatch):
    s = c.get("/api/betrieb/status").json()
    assert s["fehler"] == [] and s["schalter"] == {"dump": True, "export": True}
    assert c.post("/api/betrieb/lauf", json={"lauf": "unfug"}).status_code == 422
    assert c.post("/api/betrieb/lauf", json={"lauf": "spiegel"}).status_code == 422
    opt(ha_webhook_url=webhook)
    _kaputt(monkeypatch)
    import time
    assert c.post("/api/betrieb/lauf", json={"lauf": "dump"}).status_code == 202
    for _ in range(50):
        if c.get("/api/betrieb/status").json()["fehler"]:
            break
        time.sleep(0.1)
    f = c.get("/api/betrieb/status").json()["fehler"]
    assert f and f[0]["lauf"] == "dump" and Hook.empfangen


def test_neue_endpunkte_brauchen_login(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as cl:
        for m, u in (("get", "/api/admin/dump"), ("post", "/api/admin/dump"), ("get", "/api/admin/dump/reimora-20261201-030000.sqlite"),
                     ("post", "/api/admin/dump/einspielen"), ("post", "/api/exporte/finanz"), ("post", "/api/exporte/vollexport"),
                     ("get", "/api/anhaenge/1"), ("delete", "/api/anhaenge/1")):
            assert getattr(cl, m)(u).status_code == 401, u
