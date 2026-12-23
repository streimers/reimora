import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "reimora"))
for extra in ("/config/.hermes/cache/devlibs", "/config/.hermes/mietwohnung/pylibs"):
    if Path(extra).is_dir() and extra not in sys.path:
        sys.path.append(extra)

FIXTURE = Path(os.environ.get(
    "REIMORA_FIXTURE_XLSX",
    "/config/.hermes/mietwohnung/cache/Ausgaben-Wohnung-Uebersicht.20261220.xlsx"))

# Sicherheitsnetz: ohne eigenes Datenverzeichnis (oder nach monkeypatch.undo) darf kein Test je /share/reimora berühren
import tempfile
os.environ["REIMORA_DATA_DIR"] = tempfile.mkdtemp(prefix="reimora-test-")
os.environ.setdefault("REIMORA_ACCESS_PASSWORD", "test-passwort-123")
os.environ.setdefault("REIMORA_SCHEDULER", "0")          # kein Scheduler in Tests


@pytest.fixture(autouse=True)
def _nie_share_reimora():
    """Wachsam-Probe (Umbau 1: eine Suite schrieb einmal in /share/reimora): vor und nach jedem Test muss die
    Datenquelle ein Temp-Verzeichnis sein."""
    from app import config
    assert not str(config.data_dir()).startswith("/share/reimora"), "Test würde in /share/reimora schreiben"
    yield
    assert not str(config.data_dir()).startswith("/share/reimora"), "Test hat /share/reimora als Datenquelle hinterlassen"


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("REIMORA_DATA_DIR", str(tmp_path / "reimora"))
    monkeypatch.setenv("REIMORA_ACCESS_PASSWORD", "test-passwort-123")
    from app import config
    config.ensure_dirs()
    return tmp_path / "reimora"


@pytest.fixture
def conn(data_dir):
    from app import db
    c = db.connect()
    db.migrate(c)
    yield c
    c.close()


@pytest.fixture
def fixture_xlsx(tmp_path):
    if not FIXTURE.exists():
        pytest.skip(f"Excel-Fixture fehlt: {FIXTURE}")
    p = tmp_path / "kopie.xlsx"
    p.write_bytes(FIXTURE.read_bytes())      # Original bleibt unberührt (read-only Kopie)
    return p


def baue_db(pfad, bis: int, mit_testdaten: bool = False):
    """Legt eine Datenbank auf Schema-Stand `bis` an (wie sie eine ältere Version hinterlassen hätte)."""
    import sqlite3
    from app import db
    c = sqlite3.connect(pfad, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL")
    for n, sql in db._migrations():
        if n > bis:
            break
        c.execute("BEGIN IMMEDIATE")
        for stmt in db._split(sql):
            c.execute(stmt)
        c.execute(f"PRAGMA user_version = {n}")
        c.execute("COMMIT")
    if mit_testdaten:
        assert bis == 4
        c.executescript("""
        INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,bezahlt,datum_zahlung,steuerjahr,kategorie)
          VALUES (2026,'Handwerker',10000,'Ausgabe','ja','2026-05-05',2026,'Reparatur'),
                 (2026,'Zweite',500,'Ausgabe','nein',NULL,NULL,'Sonstiges');
        INSERT INTO dokument(dateipfad,dateiname,sha256,groesse,mime,titel,kategorie) VALUES
          ('a.pdf','a.pdf','s1',1,'application/pdf','Mietvertrag','Mietvertrag'),
          ('b.jpg','b.jpg','s2',1,'image/jpeg','IMG_0446','Foto');
        UPDATE zahlung SET beleg_dokument_id=1 WHERE id=1;
        INSERT INTO dokument_fakt(dokument_id,art,feld,wert,beleg_seite,beleg_zitat,quelle) VALUES (1,'Mietvertrag','miete','1',1,'z','bestaetigt');
        INSERT INTO eingang(dateiname,anzeigename,sha256,groesse,mime,herkunft) VALUES ('e.pdf','e.pdf','s3',1,'application/pdf','Upload');
        INSERT INTO vorgang(nummer,titel) VALUES ('V-1','Wasserfleck');
        INSERT INTO eintrag(vorgang_id,datum,text) VALUES (1,'2026-12-01','Foto');
        INSERT INTO eintrag_anhang(eintrag_id,dokument_id) VALUES (1,2);
        INSERT INTO einstellung(key,wert) VALUES ('drive_spiegel_ordner','Reimora'),('hermes_modell','x'),('faelligkeitstag','5');
        INSERT INTO aenderung(tabelle,datensatz_id,wer,aktion) VALUES ('dokument',1,'App','hochgeladen'),('zahlung',1,'App','angelegt');
        INSERT INTO suche(typ,ref,titel,text) VALUES ('dokument','1','Mietvertrag','Geisterwort'),('zahlung','1','Handwerker','Heizung'),
          ('vorgang','1','Wasserfleck','Decke');
        """)
    c.close()
