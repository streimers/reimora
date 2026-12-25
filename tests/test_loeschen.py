"""Löschen mit Schranke (0.7.0): Kaskade, Vorschau, Grund, Verlauf, Verweise; Zählernummer; B1/B2."""
import pytest

from app import core, db, ereignisse, loeschen, stammdaten, vorgaenge, zaehler
from app.core import Fehler


def stamm(conn):
    """Objekt + Kontakt + Mietverhältnis (2 Monate Soll) mit Buchung + Storno."""
    o = stammdaten.objekt_anlegen(conn, {"bezeichnung": "Wohnung A"})
    k = stammdaten.kontakt_anlegen(conn, {"name": "Max Mustermann", "rolle": "Mieter"})
    mv = stammdaten.mv_neu(conn, {"objekt_id": o["id"], "beginn": "2026-01-01", "grundmiete": "1000",
                                  "nebenkosten_vz": "100", "mieter": [{"kontakt_id": k["id"]}]})
    return o, k, mv


def zaehle(conn, tab, where="", par=()):
    return conn.execute(f"SELECT COUNT(*) FROM {tab}" + (" WHERE " + where if where else ""), par).fetchone()[0]


def test_grund_pflicht_und_vorschau(conn):
    o, k, mv = stamm(conn)
    v = loeschen.vorschau(conn, "objekt", o["id"])
    tabellen = {x["tabelle"]: x["anzahl"] for x in v["kaskade"]}
    assert tabellen["mietverhaeltnis"] == 1 and tabellen["sollstellung"] >= 6 and tabellen["mietverhaeltnis_person"] == 1
    byt = {x["tabelle"]: x for x in v["kaskade"]}
    assert byt["sollstellung"]["label_plural"] == "Sollstellungen" and byt["mietverhaeltnis"]["label_plural"] == "Mietverhältnisse"
    assert zaehle(conn, "objekt") == 1                      # Vorschau ändert nichts
    r = loeschen.loeschen(conn, "kontakt", k["id"], "  ")   # 0.13.1 (Q-4): Begründung optional — leer erlaubt
    assert r["ok"] and r["geloescht"]["mietverhaeltnis"] == 1
    with pytest.raises(Fehler, match="nicht gefunden"):
        loeschen.loeschen(conn, "objekt", 999, "Test")


def test_kontakt_loeschen_kaskadiert_mietverhaeltnis_und_verlauf(conn):
    o, k, mv = stamm(conn)
    z = core.zahlung_anlegen(conn, {"verwendung": "Miete Januar", "betrag": "1100", "richtung": "Einnahme",
                                    "datum_zahlung": "2026-01-03", "bezahlt": "ja", "mietverhaeltnis_id": mv["id"]})
    storno = core.storno(conn, z["id"], "falsch gebucht")
    v = vorgaenge.anlegen(conn, {"titel": "Heizung", "kontakt_id": k["id"]})
    vert = conn.execute("INSERT INTO vertrag(objekt_id,art_id,bezeichnung,partner_kontakt_id) "
                        "SELECT ?, (SELECT id FROM werteliste WHERE liste='vertrag_art' AND text='Energie'), ?, ?",
                        (o["id"], "Strom", k["id"])).lastrowid
    r = loeschen.loeschen(conn, "kontakt", k["id"], "Doppelt angelegt")
    assert r["ok"] and r["geloescht"]["mietverhaeltnis"] == 1 and r["geloescht"]["zahlung"] == 2    # Storno-Paar mit
    assert r["geloescht"]["zuordnung"] >= 1 and r["geloescht"]["sollstellung"] >= 6
    assert zaehle(conn, "kontakt") == 0 and zaehle(conn, "mietverhaeltnis") == 0 and zaehle(conn, "sollstellung") == 0
    assert zaehle(conn, "zuordnung") == 0 and zaehle(conn, "zahlung") == 0
    assert conn.execute("SELECT kontakt_id FROM vorgang WHERE id=?", (v["id"],)).fetchone()[0] is None      # gelöst
    assert conn.execute("SELECT partner_kontakt_id FROM vertrag WHERE id=?", (vert,)).fetchone()[0] is None  # gelöst
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    gel = conn.execute("SELECT grund, vorher_json FROM aenderung WHERE tabelle='mietverhaeltnis' AND aktion='gelöscht'").fetchall()
    assert gel and gel[0]["grund"].startswith("Doppelt angelegt (mit Kontakt ") and '"beginn"' in gel[0]["vorher_json"]
    assert conn.execute("SELECT grund FROM aenderung WHERE tabelle='vorgang' AND aktion='verweis_geloest'").fetchone()[0] == "Doppelt angelegt"
    assert zaehle(conn, "suche", "typ='kontakt'") == 0 and zaehle(conn, "suche", "typ='mietverhaeltnis'") == 0


def test_objekt_loeschen_kaskadiert_zaehler_vertraege_ereignisse(conn):
    o, k, mv = stamm(conn)
    z = zaehler.zaehler_anlegen(conn, {"objekt_id": o["id"], "bezeichnung": "Strom", "nummer": "1 DZG00 6155 5073"})
    zaehler.stand_anlegen(conn, {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": "100"})
    ereignisse.anlegen(conn, {"objekt_id": o["id"], "art": "Jahresversammlung", "datum": "2026-03-01"})
    v = vorgaenge.anlegen(conn, {"titel": "Klingelschild", "objekt_id": o["id"], "tags": ["weg"]})
    r = loeschen.loeschen(conn, "objekt", o["id"], "Objekt entfällt")
    assert r["geloescht"]["zaehler"] == 1 and r["geloescht"]["zaehlerstand"] == 1 and r["geloescht"]["ereignis"] == 1
    assert r["geloescht"]["mietverhaeltnis"] == 1 and r["geloescht"].get("kontakt", 0) == 0
    assert conn.execute("SELECT objekt_id FROM vorgang WHERE id=?", (v["id"],)).fetchone()[0] is None
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()


def test_ticket_und_eintrag_loeschen(conn):
    v = vorgaenge.anlegen(conn, {"titel": "Wasserfleck", "tags": ["dringend", "qa"]})
    assert {x["tabelle"]: x["anzahl"] for x in loeschen.vorschau(conn, "vorgang", v["id"])["kaskade"]}.get("vorgang_tag") == 2
    e = vorgaenge.eintrag_anlegen(conn, v["id"], {"text": "kommt morgen"})
    pdf = conn.execute("INSERT INTO dokument(dateipfad,dateiname,sha256,groesse,mime,titel,zuordnung_typ,zuordnung_id) "
                       "VALUES ('a.pdf','a.pdf','sha-x',1,'application/pdf','Foto','vorgang',?)", (v["id"],)).lastrowid
    conn.execute("INSERT INTO eintrag_anhang(eintrag_id,dokument_id) VALUES (?,?)", (e["id"], pdf))
    r = loeschen.loeschen(conn, "vorgang", v["id"], "irrtümlich")
    assert r["ok"] and zaehle(conn, "vorgang") == 0 and zaehle(conn, "eintrag") == 0 and zaehle(conn, "vorgang_tag") == 0
    assert conn.execute("SELECT zuordnung_typ FROM dokument WHERE id=?", (pdf,)).fetchone()[0] is None   # Datei bleibt
    assert zaehle(conn, "suche", "typ='vorgang'") == 0 and zaehle(conn, "suche", "typ='eintrag'") == 0
    assert zaehle(conn, "aenderung", "tabelle='vorgang_tag' AND aktion='gelöscht'") == 2       # Verknüpfungen im Verlauf
    assert zaehle(conn, "aenderung", "tabelle='eintrag_anhang' AND aktion='gelöscht'") == 1


def test_sollstellung_und_zahlung_loeschen(conn):
    o, k, mv = stamm(conn)
    z = core.zahlung_anlegen(conn, {"verwendung": "Miete Januar", "betrag": "1000", "richtung": "Einnahme",
                                    "datum_zahlung": "2026-01-02", "bezahlt": "ja", "mietverhaeltnis_id": mv["id"]})
    zu = conn.execute("SELECT sollstellung_id FROM zuordnung WHERE zahlung_id=?", (z["id"],)).fetchone()[0]
    ereignisse.anlegen(conn, {"mietverhaeltnis_id": mv["id"], "art": "Jahresabrechnung", "datum": "2026-06-01",
                              "jahr": 2025, "betrag_cent": 100, "anpassung": {"ab_monat": "2026-03", "nebenkosten_vz": "110"}})
    r = loeschen.loeschen(conn, "sollstellung", zu, "Soll entfällt")
    assert r["geloescht"]["zuordnung"] == 1 and zaehle(conn, "zahlung") == 1 and zaehle(conn, "zuordnung") == 0
    a = conn.execute("SELECT id FROM mietanpassung").fetchone()[0]
    r = loeschen.loeschen(conn, "mietanpassung", a, "Vertippt")
    assert r["ok"] and zaehle(conn, "mietanpassung") == 0
    assert conn.execute("SELECT mietanpassung_id FROM ereignis").fetchone()[0] is None        # gelöst
    beleg = conn.execute("INSERT INTO dokument(dateipfad,dateiname,sha256,groesse,mime,titel,zuordnung_typ,zuordnung_id) "
                         "VALUES ('b.pdf','b.pdf','sha-y',1,'application/pdf','Beleg','zahlung',?)", (z["id"],)).lastrowid
    r = loeschen.loeschen(conn, "zahlung", z["id"], "Eingabe doppelt")
    assert r["ok"] and zaehle(conn, "zahlung") == 0
    assert conn.execute("SELECT zuordnung_typ FROM dokument WHERE id=?", (beleg,)).fetchone()[0] is None   # Beleg bleibt, Zuordnung gelöst
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()


def test_zaehler_nummer_und_erster_stand_in_einer_transaktion(conn):
    o, k, mv = stamm(conn)
    z = zaehler.zaehler_anlegen(conn, {"objekt_id": o["id"], "bezeichnung": "Strom", "nummer": "1 DZG00 6155 5073",
                                       "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": "1.234,5",
                                       "stand_notiz": "bei Einzug"})
    assert z["nummer"] == "1 DZG00 6155 5073" and z["staende"] == 1
    st = zaehler.staende_fuer_mv(conn, mv["id"])[0]
    assert st["wert"] == 1234.5 and st["notiz"] == "bei Einzug" and st["nummer"] == "1 DZG00 6155 5073"
    assert zaehler.zaehler_aendern(conn, z["id"], {"nummer": "neu 1-2", "grund": "abgelesen"})["nummer"] == "neu 1-2"
    # Fehlerfall rollt den Zähler zurück (kein Zähler ohne Stand)
    o2 = stammdaten.objekt_anlegen(conn, {"bezeichnung": "Wohnung B"})
    with pytest.raises(Fehler, match="Objekt"):
        zaehler.zaehler_anlegen(conn, {"objekt_id": o2["id"], "bezeichnung": "Gas",
                                       "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": "1"})
    assert zaehle(conn, "zaehler", "objekt_id=?", (o2["id"],)) == 0
    with pytest.raises(Fehler, match="mietverhaeltnis_id"):
        zaehler.zaehler_anlegen(conn, {"objekt_id": o2["id"], "bezeichnung": "Gas", "datum": "2026-01-01", "wert": "1"})
    assert zaehle(conn, "zaehler", "objekt_id=?", (o2["id"],)) == 0


@pytest.mark.parametrize("wert,erwartet", [("1.234,5", 1234.5), ("1500,25", 1500.25), ("1.234", 1234.0), ("1.234.567", 1234567.0)])
def test_zaehlerstand_deutsches_format(conn, wert, erwartet):
    o, k, mv = stamm(conn)
    z = zaehler.zaehler_anlegen(conn, {"objekt_id": o["id"], "bezeichnung": "Strom"})
    s = zaehler.stand_anlegen(conn, {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": wert})
    assert s["wert"] == erwartet


@pytest.mark.parametrize("wert", ["1.5", "12.50", "1,234.5", "-5", 1.5, 2.0])
def test_zaehlerstand_unklares_format_abgelehnt(conn, wert):
    o, k, mv = stamm(conn)
    z = zaehler.zaehler_anlegen(conn, {"objekt_id": o["id"], "bezeichnung": "Strom"})
    with pytest.raises(Fehler, match="deutschen Format"):
        zaehler.stand_anlegen(conn, {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": wert})


def test_b1_doppelte_mietanpassung_klare_meldung(conn):
    o, k, mv = stamm(conn)
    stammdaten.mietanpassung_neu(conn, mv["id"], {"ab_monat": "2027-01", "grundmiete": "1050"})
    with pytest.raises(Fehler, match="Für 2027-01 gibt es schon eine Mietanpassung"):
        stammdaten.mietanpassung_neu(conn, mv["id"], {"ab_monat": "2027-01", "grundmiete": "1100"})


def test_ids_werden_nicht_wiederverwendet(conn):
    """Migration 008: AUTOINCREMENT — ein neuer Datensatz erbt nicht die ID/das Verlaufsgedächtnis des gelöschten."""
    for t in db._AUTOINCREMENT_TABELLEN:
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()["sql"]
        assert "AUTOINCREMENT" in sql.upper(), t
    v = vorgaenge.anlegen(conn, {"titel": "Erster QA"})
    loeschen.loeschen(conn, "vorgang", v["id"], "weg")
    v2 = vorgaenge.anlegen(conn, {"titel": "Zweiter QA"})
    assert v2["id"] > v["id"]
    akt = [r[0] for r in conn.execute("SELECT aktion FROM aenderung WHERE tabelle='vorgang' AND datensatz_id=?", (v2["id"],))]
    assert akt == ["angelegt"]
    d = vorgaenge.detail(conn, v2["id"])
    assert [x["aktion"] for x in d["verlauf"]] == ["angelegt"]


def test_migration_008_auf_daten(tmp_path, monkeypatch):
    """Bestand auf Schema 7 (mit Daten, Indizes, Fremdschlüsseln) → 8 ohne Verlust."""
    from pathlib import Path
    from app import config
    monkeypatch.setattr(config, "HERMES_DATA_DIR", tmp_path / "reimora", raising=False) if hasattr(config, "HERMES_DATA_DIR") else None
    c = db.connect(tmp_path / "m.sqlite")
    migs = db._migrations()
    for n, sql in migs:
        if n > 7:
            break
        c.execute("BEGIN IMMEDIATE")
        for stmt in db._split(sql):
            c.execute(stmt)
        if n in (5, 6):
            db.NACH_MIGRATION[n](c)
        c.execute(f"PRAGMA user_version = {n}")
        c.execute("COMMIT")
    c.execute("INSERT INTO objekt(id,bezeichnung) VALUES (5,'Alt')")
    c.execute("INSERT INTO kontakt(id,name) VALUES (7,'Alt Mieter')")
    c.execute("INSERT INTO mietverhaeltnis(id,objekt_id,mieter_kontakt_id,beginn) VALUES (9,5,7,'2026-01-01')")
    c.execute("INSERT INTO zahlung(id,jahr,verwendung,betrag_cent,richtung,mietverhaeltnis_id) VALUES (11,2026,'Miete',1000,'Einnahme',9)")
    c.execute("INSERT INTO zaehler(id,objekt_id,bezeichnung,nummer) VALUES (3,5,'Strom','N-1')")
    assert db.migrate(c) == 15
    assert [r[0] for r in c.execute("SELECT id FROM zahlung")] == [11]
    assert c.execute("SELECT mietverhaeltnis_id FROM zahlung").fetchone()[0] == 9
    assert c.execute("SELECT nummer FROM zaehler WHERE id=3").fetchone()[0] == "N-1"
    assert c.execute("SELECT sql FROM sqlite_master WHERE name='zahlung'").fetchone()[0].count("AUTOINCREMENT") == 1
    assert c.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='zahlung' AND name='idx_zahlung_jahr'").fetchone()
    assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert not c.execute("PRAGMA foreign_key_check").fetchall()
    ins = c.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung) VALUES (2026,'neu',1,'Ausgabe')").lastrowid
    assert ins > 11
