"""SQLite-Zugriff: WAL, Fremdschlüssel, Vorwärts-Migrationen per user_version."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config

HERE = Path(__file__).parent


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = Path(path or config.db_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=10,
                           check_same_thread=False)  # FastAPI-Dependency läuft je Request in wechselnden Worker-Threads (nie parallel)  # manuelle Transaktionen
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


@contextmanager
def tx(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def _migrations() -> list[tuple[int, str]]:
    out = [(1, (HERE / "schema.sql").read_text(encoding="utf-8"))]
    for f in sorted((HERE / "migrations").glob("*.sql")):
        n = int(f.name.split("_", 1)[0])
        if n <= 1:
            raise RuntimeError(f"Migration {f.name}: Nummern ab 2 vergeben")
        out.append((n, f.read_text(encoding="utf-8")))
    return out


def _nach_005(conn: sqlite3.Connection) -> None:
    """FTS-Index ohne Dokumenttexte komplett neu aufbauen (keine Geistertreffer)."""
    from . import suche
    suche.rebuild(conn)


def _nach_006(conn: sqlite3.Connection) -> None:
    """Neue Suchtypen ereignis/vertrag: Index komplett neu aufbauen (idempotent)."""
    from . import suche
    suche.rebuild(conn)


NACH_MIGRATION = {5: _nach_005, 6: _nach_006}      # Python-Schritte, die in derselben Transaktion wie die SQL-Migration laufen

# 008 baut Tabellen um (AUTOINCREMENT), 010 die Ereignis-Tabelle (CHECK erweitern),
# 011 die WEG-Sollstellung (Spalten weg): alle brauchen PRAGMA foreign_keys=OFF außerhalb der Transaktion
OHNE_FK = {8, 10, 11}

# Tabellen mit Nutzer-Löschung: nach hartem DELETE darf SQLite die höchste ID nicht neu vergeben
# (sonst erbt der neue Datensatz den Änderungsverlauf des gelöschten).
_AUTOINCREMENT_TABELLEN = (
    "objekt", "kontakt", "mietverhaeltnis", "mietverhaeltnis_person", "mietanpassung", "sollstellung", "zahlung",
    "zuordnung", "dokument", "vorgang", "eintrag", "zaehler", "zaehlerstand", "vertrag", "ereignis",
)


def _nach_008(conn: sqlite3.Connection) -> None:
    """id INTEGER PRIMARY KEY → AUTOINCREMENT umbauen (SQLite kann das nur per Tabellen-Neubau).
    Daten, Indizes und Fremdschlüssel bleiben; IDs und Zeilen unverändert."""
    for t in _AUTOINCREMENT_TABELLEN:
        r = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()
        if not r:
            continue
        ddl = r["sql"]
        if "AUTOINCREMENT" in ddl.upper():
            continue
        cols = [c["name"] for c in conn.execute(f"PRAGMA table_info({t})")]
        idx = [x["sql"] for x in conn.execute("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL", (t,))]
        neu = ddl.replace("id INTEGER PRIMARY KEY", "id INTEGER PRIMARY KEY AUTOINCREMENT", 1)
        if neu == ddl or "AUTOINCREMENT" not in neu.upper():
            raise RuntimeError(f"Migration 008: kein id INTEGER PRIMARY KEY in {t}")
        neu = neu.replace(f"CREATE TABLE {t} ", f"CREATE TABLE {t}_neu ", 1)
        conn.execute(neu)
        collist = ", ".join(cols)
        conn.execute(f"INSERT INTO {t}_neu({collist}) SELECT {collist} FROM {t}")
        conn.execute(f"DROP TABLE {t}")
        conn.execute(f"ALTER TABLE {t}_neu RENAME TO {t}")
        for s in idx:
            conn.execute(s)


NACH_MIGRATION[8] = _nach_008


def _nach_010(conn: sqlite3.Connection) -> None:
    """010: ereignis um weg_id und die WEG-Arten erweitern. CHECK in der Tabellendefinition
    lässt sich per ALTER nicht öffnen → Neubau wie bei 008 (Fremdschlüssel aus, Daten bleiben)."""
    r = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='ereignis'").fetchone()
    if not r:
        raise RuntimeError("Migration 010: Tabelle ereignis fehlt")
    ddl = r["sql"]
    if "weg_id" in ddl:
        return
    alt_check = "CHECK (art IN ('Einzug','Auszug','Jahresabrechnung','Sonstiges','Jahresversammlung'))"
    neu_check = ("CHECK (art IN ('Einzug','Auszug','Jahresabrechnung','Sonstiges','Jahresversammlung',"
                 "'Verwalterwechsel','Wirtschaftsplan','Sonderumlage'))")
    alt_bezug = "CHECK ((mietverhaeltnis_id IS NOT NULL) <> (objekt_id IS NOT NULL))"
    neu_bezug = ("CHECK ((mietverhaeltnis_id IS NOT NULL) + (objekt_id IS NOT NULL) + (weg_id IS NOT NULL) = 1)")
    for pattern in (alt_check, alt_bezug, "  erstellt TEXT NOT NULL DEFAULT"):
        if pattern not in ddl:
            raise RuntimeError("Migration 010: ereignis-DDL nicht in erwarteter Form")
    neu = (ddl.replace(alt_check, neu_check, 1)
              .replace(alt_bezug, neu_bezug, 1)
              .replace("  erstellt TEXT NOT NULL DEFAULT",
                       "  weg_id INTEGER REFERENCES weg(id),\n  erstellt TEXT NOT NULL DEFAULT", 1))
    if neu.count("weg_id") != 2:               # neue Spalte + erweiterter Bezugs-CHECK
        raise RuntimeError("Migration 010: ereignis lässt sich nicht um weg_id erweitern")
    # 008 hat die Tabelle über RENAME neu angelegt → sqlite_master speichert den Namen in Anführungszeichen
    if 'CREATE TABLE "ereignis"' in neu:
        neu = neu.replace('CREATE TABLE "ereignis"', 'CREATE TABLE "ereignis_neu"', 1)
    elif "CREATE TABLE ereignis " in neu:
        neu = neu.replace("CREATE TABLE ereignis ", "CREATE TABLE ereignis_neu ", 1)
    else:
        raise RuntimeError("Migration 010: CREATE TABLE der Tabelle ereignis nicht in erwarteter Form")
    cols = [c["name"] for c in conn.execute("PRAGMA table_info(ereignis)")]
    idx = [x["sql"] for x in conn.execute("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name='ereignis' AND sql IS NOT NULL")]
    conn.execute(neu)
    collist = ", ".join(cols)
    conn.execute(f"INSERT INTO ereignis_neu({collist}) SELECT {collist} FROM ereignis")
    conn.execute("DROP TABLE ereignis")
    conn.execute("ALTER TABLE ereignis_neu RENAME TO ereignis")
    for s in idx:
        conn.execute(s)


NACH_MIGRATION[10] = _nach_010


def _nach_011(conn: sqlite3.Connection) -> None:
    """011: weg_sollstellung ohne bezahlt_hausgeld_id/bezahlt_ruecklage_id neu bauen (wie 008).
    Die Vollzahlungen aus 0.10.0 werden je Zeile in die neue Zuordnungstabelle weg_zahlung
    übernommen (eine Zeile, Soll = gezahlt, Rest 0)."""
    r = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='weg_sollstellung'").fetchone()
    if not r:
        raise RuntimeError("Migration 011: Tabelle weg_sollstellung fehlt")
    ddl = r["sql"]
    if "bezahlt_hausgeld_id" not in ddl:
        return
    if "CREATE TABLE weg_sollstellung " not in ddl:
        raise RuntimeError("Migration 011: weg_sollstellung-DDL nicht in erwarteter Form")
    zahlungen = conn.execute(
        "SELECT id, bezahlt_hausgeld_id, bezahlt_ruecklage_id, hausgeld_cent, ruecklage_cent "
        "FROM weg_sollstellung WHERE bezahlt_hausgeld_id IS NOT NULL").fetchall()
    zeilen = "\n".join(ln for ln in ddl.splitlines()
                       if "bezahlt_hausgeld_id" not in ln and "bezahlt_ruecklage_id" not in ln)
    cols = [c["name"] for c in conn.execute("PRAGMA table_info(weg_sollstellung)")
            if c["name"] not in ("bezahlt_hausgeld_id", "bezahlt_ruecklage_id")]
    idx = [x["sql"] for x in conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name='weg_sollstellung' AND sql IS NOT NULL")]
    neu = zeilen.replace("CREATE TABLE weg_sollstellung ", "CREATE TABLE weg_sollstellung_neu ", 1)
    conn.execute(neu)
    collist = ", ".join(cols)
    conn.execute(f"INSERT INTO weg_sollstellung_neu({collist}) SELECT {collist} FROM weg_sollstellung")
    conn.execute("DROP TABLE weg_sollstellung")
    conn.execute("ALTER TABLE weg_sollstellung_neu RENAME TO weg_sollstellung")
    for s in idx:
        conn.execute(s)
    for z in zahlungen:
        conn.execute("INSERT INTO weg_zahlung(weg_sollstellung_id, hausgeld_zahlung_id, ruecklage_zahlung_id, "
                     "hausgeld_cent, ruecklage_cent) VALUES (?,?,?,?,?)",
                     (z["id"], z["bezahlt_hausgeld_id"], z["bezahlt_ruecklage_id"],
                      z["hausgeld_cent"], z["ruecklage_cent"]))


NACH_MIGRATION[11] = _nach_011


def neueste_version() -> int:
    return max(n for n, _ in _migrations())


def migrate(conn: sqlite3.Connection) -> int:
    """Wendet fehlende Migrationen an (nur vorwärts). Gibt die Version zurück."""
    cur = conn.execute("PRAGMA user_version").fetchone()[0]
    for n, sql in _migrations():
        if n <= cur:
            continue
        if n in OHNE_FK:
            conn.execute("PRAGMA foreign_keys=OFF")          # nur außerhalb einer Transaktion wirksam
        conn.execute("BEGIN IMMEDIATE")
        try:
            for stmt in _split(sql):
                conn.execute(stmt)
            if n in NACH_MIGRATION:
                NACH_MIGRATION[n](conn)
            conn.execute(f"PRAGMA user_version = {int(n)}")
        except BaseException:
            conn.execute("ROLLBACK")
            if n in OHNE_FK:
                conn.execute("PRAGMA foreign_keys=ON")
            raise
        conn.execute("COMMIT")
        if n in OHNE_FK:
            bad = conn.execute("PRAGMA foreign_key_check").fetchall()
            conn.execute("PRAGMA foreign_keys=ON")
            if bad:
                raise RuntimeError(f"Migration {n}: Fremdschlüsselprüfung fehlgeschlagen ({len(bad)} Zeilen)")
        cur = n
    return cur


def _split(sql: str) -> list[str]:
    """Teilt am Semikolon; Schema enthält keine Trigger/Strings mit ';'."""
    import re
    lines = [re.sub(r"--.*$", "", ln) for ln in sql.splitlines()]  # Schema hat kein '--' in Strings
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def log_aenderung(conn, tabelle, datensatz_id, wer, aktion, grund=None, vorher=None):
    import json
    conn.execute(
        "INSERT INTO aenderung(tabelle,datensatz_id,wer,aktion,grund,vorher_json) VALUES (?,?,?,?,?,?)",
        (tabelle, datensatz_id, wer, aktion, grund,
         json.dumps(vorher, ensure_ascii=False, default=str) if vorher is not None else None),
    )


def get_setting(conn, key, default=None):
    r = conn.execute("SELECT wert FROM einstellung WHERE key=?", (key,)).fetchone()
    return r["wert"] if r else default


def set_setting(conn, key, wert):
    conn.execute("INSERT INTO einstellung(key,wert) VALUES (?,?) "
                 "ON CONFLICT(key) DO UPDATE SET wert=excluded.wert", (key, str(wert)))
