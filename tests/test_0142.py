"""0.14.2: Zahlungsstatus nur bezahlt/unbezahlt — n/a entfällt (Migration 018, CHECK, Summen)."""
import sqlite3

import pytest

from app import auswertung, core, db
from app.core import Fehler


def _baue_bis(pfad, bis):
    """DB auf Schema-Stand `bis` bauen — wie migrate(), nur eben nur bis `bis`."""
    c = sqlite3.connect(pfad, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    for n, sql in db._migrations():
        if n > bis:
            break
        if n in db.OHNE_FK:
            c.execute("PRAGMA foreign_keys=OFF")
        c.execute("BEGIN IMMEDIATE")
        for stmt in db._split(sql):
            c.execute(stmt)
        if n in db.NACH_MIGRATION:
            db.NACH_MIGRATION[n](c)
        c.execute(f"PRAGMA user_version = {n}")
        c.execute("COMMIT")
        if n in db.OHNE_FK:
            c.execute("PRAGMA foreign_key_check").fetchall()
            c.execute("PRAGMA foreign_keys=ON")
    return c


def _alt_check(c):
    """Stand 17 mit altem bezahlt-CHECK (mit n/a) herstellen — das schema.sql trägt den neuen schon,
    eine echte 0.14.1-DB speichert aber noch die alte Form (Neubau wie Migration 018)."""
    c.execute("PRAGMA foreign_keys=OFF")
    db._tabelle_neubau(c, "zahlung", [("CHECK (bezahlt IN ('ja','nein'))",
                                       "CHECK (bezahlt IN ('ja','nein','n/a'))")])
    c.execute("PRAGMA foreign_keys=ON")
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []


def _na_zeilen(c):
    """Zwei n/a-Zeilen: Sofort-Verbrauch (Ausgabe) und Darlehensrückfluss (Einnahme)."""
    c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,kategorie_id,steuerart,bezahlt,datum_rechnung) "
              "SELECT 2026,'WEG verbraucht',4000,'Ausgabe',id,'Sofort','n/a','2026-09-01' "
              "FROM werteliste WHERE liste='zahlung_kategorie' AND schluessel='ruecklage_verbraucht'")
    c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,kategorie_id,steuerart,bezahlt) "
              "SELECT 2027,'Restauszahlung',-533400,'Einnahme',id,'keine','n/a' "
              "FROM werteliste WHERE liste='zahlung_kategorie' AND schluessel='darlehensrueckfluss'")


def test_migration_018_na_wird_nein_summen_bleiben(tmp_path):
    """018: vorhandene n/a-Zeilen werden unbezahlt; CHECK lehnt n/a ab; sofort_cent und
    Kredit-Rest sind vor und nach der Migration gleich (Rückfluss zählt unabhängig von bezahlt)."""
    pfad = tmp_path / "alt.sqlite"
    c0 = _baue_bis(pfad, 17)
    _alt_check(c0)
    _na_zeilen(c0)
    c0.close()
    c = db.connect(pfad)
    assert c.execute("PRAGMA user_version").fetchone()[0] == 17
    assert c.execute("SELECT COUNT(*) FROM zahlung WHERE bezahlt='n/a'").fetchone()[0] == 2
    vor26, vor27 = auswertung.jahreswerte(c, 2026), auswertung.jahreswerte(c, 2027)
    assert db.migrate(c) == 19 and c.execute("PRAGMA user_version").fetchone()[0] == 19
    assert db.migrate(c) == 19                                                     # idempotent
    assert c.execute("SELECT COUNT(*) FROM zahlung WHERE bezahlt='n/a'").fetchone()[0] == 0
    # 0.14.2 (Luna-Befund): „Erhaltungsrücklage verbraucht“ ist bezahlt (ja), alles andere unbezahlt
    assert [r["bezahlt"] for r in c.execute("SELECT bezahlt FROM zahlung ORDER BY id")] == ["ja", "nein"]
    ddl = c.execute("SELECT sql FROM sqlite_master WHERE name='zahlung'").fetchone()[0]
    assert "CHECK (bezahlt IN ('ja','nein'))" in ddl and "AUTOINCREMENT" in ddl   # Neubau: neuer CHECK, IDs bleiben
    nach26, nach27 = auswertung.jahreswerte(c, 2026), auswertung.jahreswerte(c, 2027)
    assert vor26["sofort_cent"] == 0                              # mit den neuen Regeln war die n/a-Zeile draußen
    assert nach26["sofort_cent"] == nach26["bezahlt_cent"] == 4000   # jetzt beglichen: Sofort-Abzug zählt
    assert vor26["kredit_rest_cent"] == nach26["kredit_rest_cent"]
    assert vor27["kredit_rest_cent"] == nach27["kredit_rest_cent"]   # Rückfluss mindert den Kredit egal ob bezahlt
    assert vor27["einnahmen_alle_cent"] == nach27["einnahmen_alle_cent"] == 533400
    assert "ohne_status_cent" not in nach26 and "ohne_status" not in nach26["anzeige"]
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    # CHECK lehnt n/a ab (Datenbankebene), API-Ebene meldet ja|nein
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE zahlung SET bezahlt='n/a' WHERE id=1")
    with pytest.raises(Fehler, match=r"bezahlt: ja\|nein"):
        core.zahlung_anlegen(c, {"verwendung": "x", "betrag": "1", "richtung": "Ausgabe",
                                 "kategorie": "Sonstiges", "steuerart": "Sofort", "bezahlt": "n/a"})
    c.close()


def test_frische_db_check_ohne_na(tmp_path):
    """Neuanlage: schema.sql trägt denselben CHECK — frische DB hat kein n/a, Migration 018 überspringt den Neubau."""
    c = db.connect(tmp_path / "frisch.sqlite")
    assert db.migrate(c) == 19 == db.neueste_version()
    ddl = c.execute("SELECT sql FROM sqlite_master WHERE name='zahlung'").fetchone()[0]
    assert "CHECK (bezahlt IN ('ja','nein'))" in ddl and "n/a" not in ddl
    assert "AUTOINCREMENT" in ddl
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,bezahlt) "
                  "VALUES (2026,'x',1,'Ausgabe','n/a')")
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    c.close()
