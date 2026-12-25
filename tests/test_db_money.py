import sqlite3

import pytest

from app import db
from app.money import fmt_cent, parse_cent


@pytest.mark.parametrize("v,c", [(69.95, 6995), ("1.234,56", 123456), ("12.95", 1295), ("12,5", 1250), (3, 300),
                                 (202459.17000000004, 20245917), ("-37,18", -3718), (-5334, -533400)])
def test_parse_cent(v, c):
    assert parse_cent(v) == c


@pytest.mark.parametrize("bad", ["", None, "abc", "1,234", "1.234", True])
def test_parse_cent_fehler(bad):
    with pytest.raises(ValueError):
        parse_cent(bad)


def test_fmt_cent():
    assert fmt_cent(123456702) == "1.234.567,02"
    assert fmt_cent(-3718) == "-37,18"
    assert fmt_cent(5) == "0,05"


def test_summe_ohne_float_drift():
    assert sum(parse_cent(x) for x in [0.1] * 10) == 100


def test_migration_leer_und_restart(data_dir):
    c = db.connect()
    assert db.migrate(c) == 15
    c.execute("INSERT INTO objekt(bezeichnung) VALUES ('A')")
    c.close()
    c = db.connect()
    assert db.migrate(c) == 15                      # kein zweites Anlegen, Daten bleiben
    assert c.execute("SELECT COUNT(*) FROM objekt").fetchone()[0] == 1
    c.close()


def test_wal_und_neu_oeffnen(data_dir):
    c = db.connect()
    db.migrate(c)
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    with db.tx(c):
        c.execute("INSERT INTO kontakt(name) VALUES ('Persistent')")
    c2 = db.connect()                              # zweite Verbindung sieht festgeschriebene Daten (WAL)
    assert c2.execute("SELECT name FROM kontakt").fetchone()[0] == "Persistent"
    c.close(); c2.close()
    c3 = db.connect()
    assert c3.execute("SELECT name FROM kontakt").fetchone()[0] == "Persistent"
    c3.close()


def test_rollback_bei_fehler(conn):
    with pytest.raises(sqlite3.IntegrityError):
        with db.tx(conn):
            conn.execute("INSERT INTO kontakt(name) VALUES ('x')")
            conn.execute("INSERT INTO mietverhaeltnis(objekt_id,mieter_kontakt_id,beginn) VALUES (99,99,'2026-01-01')")
    assert conn.execute("SELECT COUNT(*) FROM kontakt").fetchone()[0] == 0


def test_neue_migration_nur_vorwaerts(data_dir, monkeypatch, tmp_path):
    from app import db as d
    mig = tmp_path / "migrations"; mig.mkdir()
    (mig / "002_test.sql").write_text("CREATE TABLE neu(id INTEGER);")
    monkeypatch.setattr(d, "HERE", type("H", (), {"__truediv__": lambda s, o: (d.Path(d.__file__).parent / o) if o == "schema.sql" else tmp_path / o})())
    c = d.connect()
    assert d.migrate(c) == 2
    assert c.execute("PRAGMA user_version").fetchone()[0] == 2
    c.close()


def test_verbindung_threaduebergreifend_nutzbar(data_dir):
    """FastAPI öffnet/schließt die Request-Verbindung in unterschiedlichen Worker-Threads (Live-Fund P2-Smoke)."""
    import threading
    c = db.connect()
    db.migrate(c)
    fehler = []
    def arbeit():
        try:
            c.execute("SELECT 1").fetchone(); c.close()
        except Exception as e:  # noqa
            fehler.append(e)
    t = threading.Thread(target=arbeit); t.start(); t.join()
    assert not fehler
