from datetime import date

import pytest

from app import core, db, suche, vorgaenge as v

H = date(2026, 12, 21)


def test_migration_002_von_p1_db(data_dir):
    """P1-Stand (user_version 1) mit Daten → Migration vorwärts ohne Datenverlust."""
    c = db.connect()
    sql = db._migrations()
    assert [n for n, _ in sql] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19]
    # nur v1 anwenden, Daten anlegen, dann v2
    c.execute("BEGIN IMMEDIATE")
    for stmt in db._split(sql[0][1]):
        c.execute(stmt)
    c.execute("PRAGMA user_version = 1")
    c.execute("COMMIT")
    c.execute("INSERT INTO kontakt(name) VALUES ('Max Mustermann')")
    c.execute("INSERT INTO objekt(bezeichnung) VALUES ('Wohnung')")
    c.execute("INSERT INTO mietverhaeltnis(objekt_id,mieter_kontakt_id,beginn) VALUES (1,1,'2026-01-01')")
    c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,bezahlt) VALUES (2026,'x',1000,'Ausgabe','ja')")
    c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung,bezahlt) VALUES (2026,'y',1000,'Ausgabe','nein')")
    assert db.migrate(c) == 19
    p = c.execute("SELECT * FROM mietverhaeltnis_person").fetchall()
    assert len(p) == 1 and p[0]["rolle"] == "Mieter" and p[0]["name"] == "Max Mustermann" and p[0]["kontakt_id"] == 1
    assert [r["steuerjahr"] for r in c.execute("SELECT steuerjahr FROM zahlung ORDER BY id")] == [2026, None]
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert db.migrate(c) == 19        # idempotent
    c.close()


def test_nummer_je_jahr_fortlaufend(conn):
    a = v.anlegen(conn, {"titel": "A"}, heute=date(2026, 12, 21))
    b = v.anlegen(conn, {"titel": "B"}, heute=date(2026, 12, 22))
    c = v.anlegen(conn, {"titel": "C"}, heute=date(2027, 1, 2))
    assert (a["nummer"], b["nummer"], c["nummer"]) == ("2026-001", "2026-002", "2027-001")
    assert a["status"] == "neu" and a["kontakt"] is None


def test_anlegen_validierung(conn):
    for bad in ({}, {"titel": "  "}, {"titel": "x", "kategorie": "Quatsch"}, {"titel": "x", "frist": "morgen"},
                {"titel": "x", "kontakt_id": 99}, {"titel": "x", "status": "fertig"}):
        with pytest.raises(core.Fehler):
            v.anlegen(conn, bad, heute=H)


def test_tags_normalisiert_filter_und_liste(conn):
    a = v.anlegen(conn, {"titel": "Heizung kalt", "tags": " Heizung, Mieter ,heizung,, Akut "}, heute=H)
    assert a["tags"] == ["akut", "heizung", "mieter"]
    b = v.anlegen(conn, {"titel": "Schlüssel", "tags": ["mieter"]}, heute=H)
    assert [x["id"] for x in v.liste(conn, tag="Heizung", heute=H)] == [a["id"]]
    assert {x["id"] for x in v.liste(conn, tag="mieter", heute=H)} == {a["id"], b["id"]}
    assert v.tags_alle(conn)[0] == {"tag": "mieter", "anzahl": 2}
    v.aendern(conn, a["id"], {"tags": "neu"}, heute=H)
    assert v.detail(conn, a["id"], H)["tags"] == ["neu"]
    assert v.liste(conn, tag="heizung", heute=H) == []


def test_status_nur_per_hand_mit_verlauf(conn):
    a = v.anlegen(conn, {"titel": "T", "frist": "2026-12-30"}, heute=H)
    d = v.aendern(conn, a["id"], {"status": "in Arbeit"}, grund="angefangen", heute=H)
    assert d["status"] == "in Arbeit"
    d = v.aendern(conn, a["id"], {"status": "erledigt"}, heute=H)
    assert [x["aktion"] for x in d["verlauf"]] == ["Status geändert", "Status geändert", "angelegt"]   # 0.13.1 (L-08): neueste zuerst
    assert "in Arbeit" in d["verlauf"][0]["vorher_json"]   # 0.13.1 (L-08): neueste zuerst
    # Einträge ändern den Status nie
    b = v.anlegen(conn, {"titel": "U"}, heute=H)
    v.eintrag_anlegen(conn, b["id"], {"art": "E-Mail", "richtung": "ein", "text": "Antwort da"}, heute=H)
    assert v.detail(conn, b["id"], H)["status"] == "neu"
    with pytest.raises(core.Fehler):
        v.aendern(conn, b["id"], {"nummer": "2026-999"})
    with pytest.raises(core.Fehler):
        v.aendern(conn, b["id"], {"status": "weg"})


def test_eintraege_verlauf_und_validierung(conn):
    a = v.anlegen(conn, {"titel": "T"}, heute=H)
    e = v.eintrag_anlegen(conn, a["id"], {"art": "Telefon", "richtung": "aus", "text": " Rückruf ",
                                          "datum": "2026-12-20", "zeit": "09:15"}, heute=H)
    assert (e["art"], e["richtung"], e["text"], e["datum"], e["zeit"]) == ("Telefon", "aus", "Rückruf", "2026-12-20", "09:15")
    e2 = v.eintrag_anlegen(conn, a["id"], {"text": "Notiz heute"}, heute=H)
    assert e2["art"] == "Notiz" and e2["datum"] == "2026-12-21"
    d = v.detail(conn, a["id"], H)
    assert [x["id"] for x in d["eintraege"]] == [e2["id"], e["id"]]   # 0.13.1 (L-08): neueste oben
    for bad in ({"text": ""}, {"art": "Fax", "text": "x"}, {"richtung": "quer", "text": "x"}, {"text": "x", "datum": "gestern"}):
        with pytest.raises(core.Fehler):
            v.eintrag_anlegen(conn, a["id"], bad, heute=H)
    with pytest.raises(core.Fehler):
        v.eintrag_anlegen(conn, 999, {"text": "x"})
    v.eintrag_aendern(conn, e["id"], {"text": "Rückruf 2", "art": "WhatsApp"})
    assert v.eintrag_holen(conn, e["id"])["art"] == "WhatsApp"
    assert conn.execute("SELECT COUNT(*) FROM aenderung WHERE tabelle='eintrag' AND aktion='geändert'").fetchone()[0] == 1


def test_fristen_status(conn):
    k = conn.execute("INSERT INTO kontakt(name) VALUES ('Hausverwaltung')").lastrowid
    v.anlegen(conn, {"titel": "überfällig", "frist": "2026-12-20", "kontakt_id": k}, heute=H)
    v.anlegen(conn, {"titel": "bald", "frist": "2026-12-28"}, heute=H)
    v.anlegen(conn, {"titel": "später", "frist": "2027-02-01"}, heute=H)
    v.anlegen(conn, {"titel": "ohne"}, heute=H)
    x = v.anlegen(conn, {"titel": "erledigt, Frist vorbei", "frist": "2026-12-01"}, heute=H)
    v.aendern(conn, x["id"], {"status": "erledigt"}, heute=H)
    f = v.fristen(conn, H)
    assert [t["titel"] for t in f["ueberfaellig"]] == ["überfällig"]
    assert f["ueberfaellig"][0]["frist_tage"] == -1 and f["ueberfaellig"][0]["kontakt"] == "Hausverwaltung"
    assert [t["titel"] for t in f["bald"]] == ["bald"]
    assert [t["titel"] for t in f["spaeter"]] == ["später"]
    assert [t["titel"] for t in f["ohne_frist"]] == ["ohne"]
    assert f["offen_gesamt"] == 4
    assert [t["titel"] for t in v.liste(conn, kontakt_id=0, offen=True, heute=H)][0] == "bald"   # ohne Kontakt


def test_suche_findet_eintragstext_und_tags(conn):
    a = v.anlegen(conn, {"titel": "Wasserschaden Bad", "beschreibung": "Fliesen nass", "tags": "versicherung"}, heute=H)
    v.eintrag_anlegen(conn, a["id"], {"art": "E-Mail", "text": "Gutachter Schneider kommt Dienstag"}, heute=H)
    r = suche.suchen(conn, "Gutachter")
    assert r and r[0]["typ"] == "eintrag" and r[0]["vorgang_id"] == a["id"]
    assert any(t["typ"] == "vorgang" and t["id"] == a["id"] for t in suche.suchen(conn, "versicherung"))
    assert [x["id"] for x in v.liste(conn, q="gutachter", heute=H)] == [a["id"]]
    assert v.liste(conn, q="nichtvorhanden", heute=H) == []
    suche.rebuild(conn)       # Neuaufbau erhält die Treffer
    assert suche.suchen(conn, "Gutachter")
    v.eintrag_aendern(conn, v.detail(conn, a["id"], H)["eintraege"][0]["id"], {"text": "Termin verschoben"})
    assert suche.suchen(conn, "Gutachter") == [] and suche.suchen(conn, "verschoben")


def test_bald_faellig_7_tage_grenzen_inklusive(conn):
    v.anlegen(conn, {"titel": "heute", "frist": "2026-12-21"}, heute=H)
    v.anlegen(conn, {"titel": "tag7", "frist": "2026-12-28"}, heute=H)
    v.anlegen(conn, {"titel": "tag8", "frist": "2026-12-29"}, heute=H)
    v.anlegen(conn, {"titel": "gestern", "frist": "2026-12-20"}, heute=H)
    f = v.fristen(conn, H)
    assert [t["titel"] for t in f["ueberfaellig"]] == ["gestern"]
    assert {t["titel"] for t in f["bald"]} == {"heute", "tag7"}          # Heute und Tag 7 zählen noch (inklusive)
    assert [t["titel"] for t in f["spaeter"]] == ["tag8"]


def test_heute_ist_berlin(monkeypatch):
    from datetime import datetime, timezone
    from app import config
    class Fake(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr(config, "_dt", Fake)
    assert config.heute() == date(2027, 1, 1)           # 23:30 UTC = 00:30 MEZ


def test_aenderung_fuer_vorgang_und_eintrag(conn):
    a = v.anlegen(conn, {"titel": "T"}, heute=H)
    e = v.eintrag_anlegen(conn, a["id"], {"text": "x"}, heute=H)
    v.aendern(conn, a["id"], {"titel": "T2", "frist": "2027-01-05"}, grund="Umbenannt", heute=H)
    v.eintrag_aendern(conn, e["id"], {"text": "y"})
    rows = conn.execute("SELECT tabelle, aktion, grund, wer FROM aenderung WHERE tabelle IN ('vorgang','eintrag') ORDER BY id").fetchall()
    assert [(r["tabelle"], r["aktion"]) for r in rows] == [("vorgang", "angelegt"), ("eintrag", "angelegt"), ("vorgang", "geändert"), ("eintrag", "geändert")]
    assert rows[2]["grund"] == "Umbenannt" and all(r["wer"] == "App" for r in rows)
    d = v.detail(conn, a["id"], H)
    assert "T" in d["verlauf"][0]["vorher_json"] and "frist" in d["verlauf"][0]["vorher_json"]   # 0.13.1 (L-08): neueste zuerst
