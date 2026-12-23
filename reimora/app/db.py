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


def neueste_version() -> int:
    return max(n for n, _ in _migrations())


def migrate(conn: sqlite3.Connection) -> int:
    """Wendet fehlende Migrationen an (nur vorwärts). Gibt die Version zurück."""
    cur = conn.execute("PRAGMA user_version").fetchone()[0]
    for n, sql in _migrations():
        if n <= cur:
            continue
        conn.execute("BEGIN IMMEDIATE")
        try:
            for stmt in _split(sql):
                conn.execute(stmt)
            if n in NACH_MIGRATION:
                NACH_MIGRATION[n](conn)
            conn.execute(f"PRAGMA user_version = {int(n)}")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")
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
