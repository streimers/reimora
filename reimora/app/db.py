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
# 011 die WEG-Sollstellung (Spalten weg), 012 Wertelisten-Textspalten weg/Tabellen-Neubau,
# 013 zahlung (CHECK steuerjahr_herkunft um 'regel'), 014 zahlung (Spalte kostenwirksam weg),
# 018 zahlung (CHECK bezahlt nur noch 'ja'/'nein'):
# alle brauchen PRAGMA foreign_keys=OFF außerhalb der Transaktion
OHNE_FK = {8, 10, 11, 12, 13, 14, 18}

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


def _tabelle_neubau(conn: sqlite3.Connection, tabelle: str, ersetzen: list[tuple[str, str]],
                    ohne_spalten: tuple = ()) -> None:
    """Tabellen-Neubau wie _nach_008/_nach_010/_nach_011: DDL aus sqlite_master textlich ersetzen,
    Daten und Indizes übernehmen (Fremdschlüssel sind aus — OHNE_FK). `ohne_spalten`: alte Spalten,
    die im Neubau nicht mehr existieren (werden beim Kopieren weggelassen)."""
    r = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (tabelle,)).fetchone()
    if not r:
        raise RuntimeError(f"Migration: Tabelle {tabelle} fehlt")
    ddl = r["sql"]
    for alt, neu in ersetzen:
        if alt not in ddl:
            raise RuntimeError(f"Migration: {tabelle}-DDL nicht in erwarteter Form ({alt[:40]!r} fehlt)")
        ddl = ddl.replace(alt, neu, 1)
    if f'CREATE TABLE "{tabelle}"' in ddl:
        ddl = ddl.replace(f'CREATE TABLE "{tabelle}"', f'CREATE TABLE "{tabelle}_neu"', 1)
    elif f"CREATE TABLE {tabelle} " in ddl:
        ddl = ddl.replace(f"CREATE TABLE {tabelle} ", f"CREATE TABLE {tabelle}_neu ", 1)
    else:
        raise RuntimeError(f"Migration: CREATE TABLE der Tabelle {tabelle} nicht in erwarteter Form")
    idx = [x["sql"] for x in conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL", (tabelle,))]
    cols = [c["name"] for c in conn.execute(f"PRAGMA table_info({tabelle})") if c["name"] not in ohne_spalten]
    conn.execute(ddl)
    collist = ", ".join(cols)
    conn.execute(f'INSERT INTO "{tabelle}_neu"({collist}) SELECT {collist} FROM {tabelle}')
    conn.execute(f"DROP TABLE {tabelle}")
    conn.execute(f'ALTER TABLE "{tabelle}_neu" RENAME TO "{tabelle}"')
    for s in idx:
        conn.execute(s)


def _nach_012(conn: sqlite3.Connection) -> None:
    """012: Wertelisten (A-106) — 1. Altwerte normalisieren (kein Nebenkosten-VZ/Zuführung/Korrektur als
    Listeneintrag), 2. Seed (Code-Werte + Bestandstexte), 3. neue *_id-Spalten befüllen, Textspalten weg,
    4. sollstellung (CHECK art) und ruecklage_bewegung (art → art_id) neu bauen, 5. W6-Backfill,
    6. FTS neu (Kategorie/Rolle/Art heißen jetzt Texte aus werteliste)."""
    from . import suche, wertelisten
    conn.execute("PRAGMA ignore_check_constraints=ON")     # Normalisierung vor dem Tabellen-Neubau
    conn.execute("UPDATE sollstellung SET art='Nebenkosten' WHERE art='Nebenkosten-VZ'")
    conn.execute("UPDATE zahlung SET kategorie='Nebenkosten' WHERE kategorie='Nebenkosten-VZ'")
    conn.execute("UPDATE ruecklage_bewegung SET art='Einzahlung' WHERE art='Zuführung'"
                 " OR (art='Korrektur' AND betrag_cent>0)")
    conn.execute("UPDATE ruecklage_bewegung SET art='Entnahme' WHERE art='Korrektur' AND betrag_cent<0")
    wertelisten.seed(conn)
    # 0.13.0: ruecklage_art ist keine Liste mehr, aber Migration 012 (frische DBs) braucht die Werte
    # für den art_id-Backfill — Migration 014 droppt Tabelle und Werteliste danach wieder.
    for text, _schluessel, _gilt in wertelisten._SEED["ruecklage_art"]:
        conn.execute("INSERT OR IGNORE INTO werteliste(liste,text) VALUES ('ruecklage_art',?)", (text,))
    for liste, (tab, col) in wertelisten._ALTE_SPALTE.items():
        conn.execute(f"UPDATE {tab} SET {col}_id=(SELECT w.id FROM werteliste w WHERE w.liste=? AND w.text={tab}.{col}) "
                     f"WHERE {col} IS NOT NULL AND {col}_id IS NULL", (liste,))
    for tab, col in wertelisten._ALTE_SPALTE.values():
        if (tab, col) != ("ruecklage_bewegung", "art"):
            conn.execute(f"ALTER TABLE {tab} DROP COLUMN {col}")
    _tabelle_neubau(conn, "sollstellung",
                    [("art TEXT NOT NULL CHECK (art IN ('Miete','Stellplatz','Küche','Nebenkosten-VZ'))",
                      "art TEXT NOT NULL CHECK (art IN ('Miete','Stellplatz','Küche','Nebenkosten'))")])
    # art_id steht schon im DDL (ALTER oben); die alte art-Zeile mit CHECK entfällt
    _tabelle_neubau(conn, "ruecklage_bewegung",
                    [("  art TEXT NOT NULL CHECK (art IN ('Anfangsbestand','Zuführung','Entnahme','Zins','Korrektur')),\n",
                      "")],
                    ohne_spalten=("art",))
    # W6-Backfill (0.10.x-Sperre bleibt erhalten): jede Miete-Einnahme am Mietverhältnis galt als
    # Vorgangsbuchung; alles andere (inkl. Live-DB ohne Monatsvorgänge) bleibt 0 = selbst erfasst.
    conn.execute("UPDATE zahlung SET vorgangsbuchung=1 WHERE richtung='Einnahme' AND mietverhaeltnis_id IS NOT NULL"
                 " AND kategorie_id=(SELECT id FROM werteliste WHERE liste='zahlung_kategorie' AND schluessel='miete')")
    conn.execute("PRAGMA ignore_check_constraints=OFF")
    suche.rebuild(conn)


NACH_MIGRATION[12] = _nach_012


def _nach_013(conn: sqlite3.Connection) -> None:
    """013: zahlung neu bauen — CHECK steuerjahr_herkunft um 'regel' erweitern (Muster wie
    _nach_011/_nach_012). Auf zahlung hängen keine Trigger; Indizes/IDs werden übernommen."""
    _tabelle_neubau(conn, "zahlung",
                    [("CHECK (steuerjahr_herkunft IN ('auto','manuell'))",
                      "CHECK (steuerjahr_herkunft IN ('auto','manuell','regel'))")])


NACH_MIGRATION[13] = _nach_013


def _nach_014(conn: sqlite3.Connection) -> None:
    """014: zahlung ohne kostenwirksam neu bauen (Muster wie _nach_013). Kosten = richtung='Ausgabe',
    Einnahmen = richtung='Einnahme' — alle Abfragen richten sich nach richtung. Der Kommentar der
    Spalte ist im gespeicherten DDL schon weg (008/013-Neubauten), die Zeile endet nach dem Komma."""
    ddl = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='zahlung'").fetchone()[0]
    for variante in ("  kostenwirksam INTEGER NOT NULL DEFAULT 1,  -- 0 = nur Einnahmen-Tab, nicht in Kostensummen\n",
                     "  kostenwirksam INTEGER NOT NULL DEFAULT 1,\n",
                     "  kostenwirksam INTEGER NOT NULL DEFAULT 1,"):
        if variante in ddl:
            return _tabelle_neubau(conn, "zahlung", [(variante, "")], ohne_spalten=("kostenwirksam",))
    raise RuntimeError("Migration 014: kostenwirksam-Zeile nicht in erwarteter Form")


NACH_MIGRATION[14] = _nach_014


def _nach_018(conn: sqlite3.Connection) -> None:
    """018: zahlung neu bauen — CHECK bezahlt nur noch ('ja','nein'), n/a-Zeilen sind vorher über
    das SQL-Statement zu 'nein' geworden (Muster wie _nach_013/_nach_014). Frische DBs (Schema
    trägt den neuen CHECK schon) überspringen den Neubau."""
    ddl = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='zahlung'").fetchone()[0]
    alt = "CHECK (bezahlt IN ('ja','nein','n/a'))"
    neu = "CHECK (bezahlt IN ('ja','nein'))"
    if alt not in ddl:
        if neu in ddl:
            return                # frische DB (schema.sql): identischer CHECK schon da
        raise RuntimeError("Migration 018: bezahlt-CHECK nicht in erwarteter Form")
    _tabelle_neubau(conn, "zahlung", [(alt, neu)])


NACH_MIGRATION[18] = _nach_018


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
    # 0.13.1 (L-46/U-28): Verlaufs-Begründungen in die Volltextsuche (Treffer → Datensatz-Detail).
    # Aenderung-Zeilen sind append-only; rebuild() legt denselben Bestand neu an.
    if grund:
        try:
            conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('aenderung',?,?,?)",
                         (f"{tabelle}:{datensatz_id}", aktion, str(grund)))
        except Exception:                                     # noqa: BLE001 — Index darf nie die Buchung brechen
            pass


def get_setting(conn, key, default=None):
    r = conn.execute("SELECT wert FROM einstellung WHERE key=?", (key,)).fetchone()
    return r["wert"] if r else default


def set_setting(conn, key, wert):
    conn.execute("INSERT INTO einstellung(key,wert) VALUES (?,?) "
                 "ON CONFLICT(key) DO UPDATE SET wert=excluded.wert", (key, str(wert)))
