"""P5 (0.6.0): Ereignisse, Zähler, Zählerstände, Verträge, Detailantworten, Suche, MCP, Vollexport, Migration 6."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import db, ereignisse, stammdaten, suche, vertraege, zaehler
from app.core import Fehler

PW = "test-passwort-123"
TOKEN = "mcp-test-token"


def stamm(conn, zwei_mieter=False):
    o = stammdaten.objekt_anlegen(conn, {"bezeichnung": "Wohnung 12", "adresse": "Hauptstr. 5"})
    k = stammdaten.kontakt_anlegen(conn, {"name": "Krüger, Pascal", "rolle": "Mieter"})
    mieter = [{"kontakt_id": k["id"]}]
    if zwei_mieter:
        k2 = stammdaten.kontakt_anlegen(conn, {"name": "Krüger, Anna", "rolle": "Mieter"})
        mieter.append({"kontakt_id": k2["id"]})
    mv = stammdaten.mv_neu(conn, {"objekt_id": o["id"], "beginn": "2026-01-01", "grundmiete": "1200", "stellplatz": "50",
                                  "nebenkosten_vz": "180", "mieter": mieter})
    return o, k, mv


def zaehle(conn, tab):
    return conn.execute(f"SELECT COUNT(*) FROM {tab}").fetchone()[0]


# ------------------------------------------------------------------ Ereignis-Regeln (Objekt 1 und Mietverhältnis 1 existieren)
@pytest.mark.parametrize("body,teil", [
    ({"art": "Einzug", "datum": "2026-01-01"}, "Genau ein Bezug"),
    ({"art": "Einzug", "datum": "2026-01-01", "mietverhaeltnis_id": 1, "objekt_id": 1}, "Genau ein Bezug"),
    ({"art": "Jahresversammlung", "datum": "2026-03-01", "mietverhaeltnis_id": 1}, "gehört ans Objekt"),
    ({"art": "Einzug", "datum": "2026-01-01", "objekt_id": 1}, "gehört ans Mietverhältnis"),
    ({"art": "Quatsch", "datum": "2026-01-01", "mietverhaeltnis_id": 1}, "art:"),
    ({"art": "Einzug", "datum": "2026-02-30", "mietverhaeltnis_id": 1}, "datum"),
    ({"art": "Einzug", "mietverhaeltnis_id": 1}, "datum fehlt"),
    ({"art": "Einzug", "datum": "2026-01-01", "mietverhaeltnis_id": 1, "kaution_datum": "2026-13-01"}, "kaution_datum"),
    ({"art": "Einzug", "datum": "2026-01-01", "mietverhaeltnis_id": 1, "kaution_cent": -1}, "negativ"),
    ({"art": "Einzug", "datum": "2026-01-01", "mietverhaeltnis_id": 1, "jahr": 2025}, "nicht für Art"),
    ({"art": "Einzug", "datum": "2026-01-01", "mietverhaeltnis_id": 1, "betrag_cent": 5}, "nicht für Art"),
    ({"art": "Sonstiges", "datum": "2026-01-01", "mietverhaeltnis_id": 1, "kaution_cent": 5}, "nicht für Art"),
    ({"art": "Sonstiges", "datum": "2026-01-01", "mietverhaeltnis_id": 1}, "titel fehlt"),
    ({"art": "Sonstiges", "datum": "2026-01-01", "mietverhaeltnis_id": 1, "titel": "  "}, "titel fehlt"),
    ({"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": 1}, "jahr fehlt"),
    ({"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": 1, "jahr": 1800}, "jahr"),
    ({"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": 1, "jahr": 2025, "betrag_cent": 1.5}, "ganze Zahl"),
    ({"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": 1, "jahr": 2025, "zahlung_id": 999}, "Buchung nicht gefunden"),
    ({"art": "Einzug", "datum": "2026-01-01", "mietverhaeltnis_id": 1, "anpassung": {"ab_monat": "2026-07"}}, "nur bei Jahresabrechnung"),
    ({"art": "Auszug", "datum": "2026-01-01", "mietverhaeltnis_id": 999}, "nicht gefunden"),
    ({"art": "Jahresversammlung", "datum": "2026-01-01", "objekt_id": 999}, "nicht gefunden"),
])
def test_ereignis_ungueltig(conn, body, teil):
    stamm(conn)
    with pytest.raises(Fehler) as e:
        ereignisse.anlegen(conn, body)
    assert teil in str(e.value)
    assert zaehle(conn, "ereignis") == 0


def test_ereignis_gueltig_je_art(conn):
    o, k, mv = stamm(conn)
    z = conn.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung) VALUES (2026,'NK',-5000,'Einnahme')").lastrowid
    a = ereignisse.anlegen(conn, {"art": "Einzug", "datum": "2026-01-01", "mietverhaeltnis_id": mv["id"],
                                   "kaution_datum": "2026-01-02", "kaution_cent": 360000, "verweis": "https://drive/x"})
    assert a["kaution_cent"] == 360000 and a["objekt_id"] is None
    b = ereignisse.anlegen(conn, {"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": mv["id"],
                                   "jahr": 2025, "betrag_cent": -12345, "zahlung_id": z})
    assert b["betrag_cent"] == -12345 and b["zahlung_id"] == z
    c = ereignisse.anlegen(conn, {"art": "Auszug", "datum": "2027-01-31", "mietverhaeltnis_id": mv["id"], "zahlung_id": z})
    d = ereignisse.anlegen(conn, {"art": "Sonstiges", "datum": "2026-04-01", "mietverhaeltnis_id": mv["id"], "titel": "Klingelschild"})
    e = ereignisse.anlegen(conn, {"art": "Jahresversammlung", "datum": "2026-03-01", "objekt_id": o["id"], "notiz": "Protokoll"})
    assert e["mietverhaeltnis_id"] is None and e["objekt_id"] == o["id"]
    liste = ereignisse.fuer_mietverhaeltnis(conn, mv["id"])
    assert [x["id"] for x in liste] == [c["id"], b["id"], d["id"], a["id"]]          # Datum absteigend
    assert [x["id"] for x in ereignisse.fuer_objekt(conn, o["id"])] == [e["id"]]
    assert conn.execute("SELECT aktion FROM aenderung WHERE tabelle='ereignis' AND datensatz_id=?", (a["id"],)).fetchone()["aktion"] == "angelegt"


def test_ereignis_art_und_bezug_unveraenderlich_und_aendern(conn):
    o, k, mv = stamm(conn)
    e = ereignisse.anlegen(conn, {"art": "Sonstiges", "datum": "2026-04-01", "mietverhaeltnis_id": mv["id"], "titel": "Beschwerde"})
    for body in ({"art": "Einzug"}, {"objekt_id": o["id"]}, {"mietverhaeltnis_id": 999}):
        with pytest.raises(Fehler, match="lässt sich nicht ändern"):
            ereignisse.aendern(conn, e["id"], body)
    with pytest.raises(Fehler, match="nur beim Anlegen"):
        ereignisse.aendern(conn, e["id"], {"anpassung": {"ab_monat": "2026-07"}})
    with pytest.raises(Fehler, match="titel fehlt"):
        ereignisse.aendern(conn, e["id"], {"titel": ""})
    with pytest.raises(Fehler, match="nicht für Art"):
        ereignisse.aendern(conn, e["id"], {"jahr": 2025})
    r = ereignisse.aendern(conn, e["id"], {"titel": "Beschwerde Lärm", "art": "Sonstiges", "grund": "Tippfehler"})   # gleiche Art ok
    assert r["titel"] == "Beschwerde Lärm"
    v = conn.execute("SELECT * FROM aenderung WHERE tabelle='ereignis' AND aktion='geändert'").fetchone()
    assert v["grund"] == "Tippfehler" and "Beschwerde" in v["vorher_json"]


def test_ereignis_loeschen_grund_index_und_verknuepfungen(conn):
    o, k, mv = stamm(conn)
    z = conn.execute("INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung) VALUES (2026,'NK',5000,'Einnahme')").lastrowid
    e = ereignisse.anlegen(conn, {"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": mv["id"], "jahr": 2025,
                                   "betrag_cent": 100, "verweis": "Abrechnungsordner", "zahlung_id": z,
                                   "anpassung": {"ab_monat": "2026-08", "nebenkosten_vz": "200"}})
    assert suche.suchen(conn, "Abrechnungsordner")
    for grund in (None, "", "  "):
        with pytest.raises(Fehler, match="Grund"):
            ereignisse.loeschen(conn, e["id"], grund)
    ereignisse.loeschen(conn, e["id"], "Irrtum")
    assert zaehle(conn, "ereignis") == 0
    assert not suche.suchen(conn, "Abrechnungsordner")
    assert zaehle(conn, "mietanpassung") == 1                         # Mietanpassung bleibt
    assert conn.execute("SELECT 1 FROM zahlung WHERE id=?", (z,)).fetchone()          # Buchung bleibt
    assert conn.execute("SELECT grund FROM aenderung WHERE tabelle='ereignis' AND aktion='gelöscht'").fetchone()["grund"] == "Irrtum"
    with pytest.raises(Fehler, match="nicht gefunden"):
        ereignisse.loeschen(conn, e["id"], "nochmal")


# ------------------------------------------------------------------ Jahresabrechnung + Mietanpassung (eine Transaktion)
def test_jahresabrechnung_mit_anpassung_atomar(conn):
    o, k, mv = stamm(conn)
    e = ereignisse.anlegen(conn, {"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": mv["id"], "jahr": 2025,
                                   "betrag_cent": 25000, "anpassung": {"ab_monat": "2026-09", "nebenkosten_vz": "210", "grund": "NK 2025"}})
    assert e["mietanpassung_id"]
    a = conn.execute("SELECT * FROM mietanpassung WHERE id=?", (e["mietanpassung_id"],)).fetchone()
    assert (a["ab_monat"], a["grundmiete_cent"], a["stellplatz_cent"], a["nebenkosten_vz_cent"], a["grund"]) == ("2026-09", 120000, 5000, 21000, "NK 2025")
    assert "sollstellungen" in e
    s = conn.execute("SELECT soll_cent FROM sollstellung WHERE mietverhaeltnis_id=? AND periode='2026-09' AND art='Nebenkosten-VZ'", (mv["id"],)).fetchone()
    assert s["soll_cent"] == 21000
    assert conn.execute("SELECT 1 FROM aenderung WHERE tabelle='mietverhaeltnis' AND aktion='mietanpassung'").fetchone()


def test_anpassung_fehlende_felder_nehmen_aktuelle_miete_inkl_frueherer_anpassung(conn):
    o, k, mv = stamm(conn)
    stammdaten.mietanpassung_neu(conn, mv["id"], {"ab_monat": "2026-03", "grundmiete": "1300"})
    e = ereignisse.anlegen(conn, {"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": mv["id"], "jahr": 2025,
                                   "anpassung": {"ab_monat": "2026-09", "nebenkosten_vz": "190"}})
    a = conn.execute("SELECT * FROM mietanpassung WHERE id=?", (e["mietanpassung_id"],)).fetchone()
    assert a["grundmiete_cent"] == 130000 and a["nebenkosten_vz_cent"] == 19000


def test_doppelte_anpassung_gibt_fehler_und_kein_ereignis(conn):
    o, k, mv = stamm(conn)
    stammdaten.mietanpassung_neu(conn, mv["id"], {"ab_monat": "2026-09", "grundmiete": "1300"})
    with pytest.raises(Fehler, match="2026-09 gibt es schon"):
        ereignisse.anlegen(conn, {"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": mv["id"], "jahr": 2025,
                                   "anpassung": {"ab_monat": "2026-09"}})
    assert zaehle(conn, "ereignis") == 0 and zaehle(conn, "mietanpassung") == 1


@pytest.mark.parametrize("anp", [{"ab_monat": "2026-9"}, {"ab_monat": "2026-13"}, {}, {"ab_monat": "2026-09", "grundmiete": "abc"},
                                  {"ab_monat": "2026-09", "stellplatz": "-5"}, "text"])
def test_ungueltige_anpassung_kein_ereignis(conn, anp):
    o, k, mv = stamm(conn)
    with pytest.raises(Fehler):
        ereignisse.anlegen(conn, {"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": mv["id"], "jahr": 2025, "anpassung": anp})
    assert zaehle(conn, "ereignis") == 0 and zaehle(conn, "mietanpassung") == 0


def test_rollback_wenn_schritt_in_der_transaktion_scheitert(conn, monkeypatch):
    """Scheitert nach Ereignis-INSERT und Anpassung etwas in der Transaktion, bleibt weder Ereignis noch Anpassung."""
    o, k, mv = stamm(conn)

    def kaputt(*a, **kw):
        raise sqlite3.IntegrityError("simuliert")
    monkeypatch.setattr(ereignisse, "log_aenderung", kaputt)
    with pytest.raises(Fehler):
        ereignisse.anlegen(conn, {"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": mv["id"], "jahr": 2025,
                                   "anpassung": {"ab_monat": "2026-09"}})
    assert zaehle(conn, "ereignis") == 0 and zaehle(conn, "mietanpassung") == 0
    assert not conn.in_transaction


def test_sollstellungen_fehler_wird_gemeldet_ereignis_bleibt(conn, monkeypatch):
    from app import core
    o, k, mv = stamm(conn)

    def kaputt(*a, **kw):
        raise RuntimeError("Nachzug kaputt")
    monkeypatch.setattr(core, "sollstellungen_erzeugen", kaputt)
    e = ereignisse.anlegen(conn, {"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": mv["id"], "jahr": 2025,
                                   "anpassung": {"ab_monat": "2026-09"}})
    assert e["sollstellungen_fehler"] == "Nachzug kaputt" and e["mietanpassung_id"]
    assert zaehle(conn, "ereignis") == 1 and zaehle(conn, "mietanpassung") == 1


# ------------------------------------------------------------------ Zähler / Zählerstände
def test_zaehler_regeln(conn):
    o, k, mv = stamm(conn)
    with pytest.raises(Fehler, match="objekt_id"):
        zaehler.zaehler_anlegen(conn, {"objekt_id": 999, "bezeichnung": "Strom"})
    with pytest.raises(Fehler, match="bezeichnung"):
        zaehler.zaehler_anlegen(conn, {"objekt_id": o["id"], "bezeichnung": " "})
    z = zaehler.zaehler_anlegen(conn, {"objekt_id": o["id"], "bezeichnung": "Strom"})
    assert z["einheit"] == "kWh"
    z = zaehler.zaehler_aendern(conn, z["id"], {"einheit": "m³", "notiz": "Keller"})
    assert (z["einheit"], z["notiz"]) == ("m³", "Keller")
    with pytest.raises(Fehler, match="objekt_id"):
        zaehler.zaehler_aendern(conn, z["id"], {"objekt_id": 999})
    st = zaehler.stand_anlegen(conn, {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": 10})
    with pytest.raises(Fehler, match="Zählerstand"):
        zaehler.zaehler_loeschen(conn, z["id"], "weg")
    assert zaehler.zaehler_fuer_objekt(conn, o["id"])[0]["staende"] == 1
    zaehler.stand_loeschen(conn, st["id"], "falsch")
    with pytest.raises(Fehler, match="Grund"):
        zaehler.zaehler_loeschen(conn, z["id"], "")
    zaehler.zaehler_loeschen(conn, z["id"], "nicht mehr da")
    assert zaehle(conn, "zaehler") == 0


@pytest.mark.parametrize("wert", [-1, "abc", None, float("nan"), float("inf"), True])
def test_zaehlerstand_ungueltiger_wert(conn, wert):
    o, k, mv = stamm(conn)
    z = zaehler.zaehler_anlegen(conn, {"objekt_id": o["id"], "bezeichnung": "Strom"})
    with pytest.raises(Fehler, match="wert"):
        zaehler.stand_anlegen(conn, {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": wert})
    assert zaehle(conn, "zaehlerstand") == 0


def test_zaehlerstand_regeln_und_verbrauch(conn):
    o, k, mv = stamm(conn)
    o2 = stammdaten.objekt_anlegen(conn, {"bezeichnung": "Haus 2"})
    fremd = zaehler.zaehler_anlegen(conn, {"objekt_id": o2["id"], "bezeichnung": "Fremd"})
    z = zaehler.zaehler_anlegen(conn, {"objekt_id": o["id"], "bezeichnung": "Strom"})
    d = {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"]}
    with pytest.raises(Fehler, match="anderen Objekt"):
        zaehler.stand_anlegen(conn, {**d, "zaehler_id": fremd["id"], "datum": "2026-01-01", "wert": 1})
    with pytest.raises(Fehler, match="datum"):
        zaehler.stand_anlegen(conn, {**d, "datum": "2026-02-31", "wert": 1})
    s1 = zaehler.stand_anlegen(conn, {**d, "datum": "2026-01-01", "wert": "100,5"})
    assert s1["wert"] == 100.5 and s1["verbrauch"] is None
    s2 = zaehler.stand_anlegen(conn, {**d, "datum": "2026-06-01", "wert": 150.7})
    assert s2["verbrauch"] == 50.2
    s3 = zaehler.stand_anlegen(conn, {**d, "datum": "2026-06-01", "wert": 160})          # gleiches Datum → Reihenfolge über die ID
    assert s3["verbrauch"] == 9.3 and zaehler.stand_detail(conn, s2["id"])["verbrauch"] == 50.2
    s4 = zaehler.stand_anlegen(conn, {**d, "datum": "2026-09-01", "wert": 5})            # Rücklauf → None
    assert s4["verbrauch"] is None
    zaehler.stand_anlegen(conn, {**d, "datum": "2026-03-01", "wert": 120})               # früherer Stand nachgetragen
    assert zaehler.stand_detail(conn, s2["id"])["verbrauch"] == 30.7
    reihe = zaehler.staende_fuer_mv(conn, mv["id"])
    assert [r["datum"] for r in reihe] == ["2026-09-01", "2026-06-01", "2026-06-01", "2026-03-01", "2026-01-01"]
    assert reihe[0]["zaehler"] == "Strom" and reihe[0]["einheit"] == "kWh"
    with pytest.raises(Fehler, match="lässt sich nicht ändern"):
        zaehler.stand_aendern(conn, s1["id"], {"mietverhaeltnis_id": 999})
    r = zaehler.stand_aendern(conn, s1["id"], {"wert": 90, "notiz": "Sören", "grund": "Abgelesen"})
    assert r["wert"] == 90 and r["notiz"] == "Sören"
    with pytest.raises(Fehler, match="Grund"):
        zaehler.stand_loeschen(conn, s1["id"], None)
    assert suche.suchen(conn, "Sören") == []                                             # Zählerstände nicht im FTS


# ------------------------------------------------------------------ Verträge
def test_vertraege(conn):
    o, k, mv = stamm(conn)
    h = stammdaten.kontakt_anlegen(conn, {"name": "Allianz Versicherung"})
    for body, teil in (({"objekt_id": 999, "art": "Energie", "bezeichnung": "x"}, "objekt_id"),
                       ({"objekt_id": o["id"], "art": "Handy", "bezeichnung": "x"}, "art:"),
                       ({"objekt_id": o["id"], "art": "Energie", "bezeichnung": " "}, "bezeichnung"),
                       ({"objekt_id": o["id"], "art": "Energie", "bezeichnung": "x", "beginn": "2026-05-01", "ende": "2026-04-30"}, "ende liegt vor beginn"),
                       ({"objekt_id": o["id"], "art": "Energie", "bezeichnung": "x", "beginn": "2026-02-30"}, "beginn"),
                       ({"objekt_id": o["id"], "art": "Energie", "bezeichnung": "x", "partner_kontakt_id": 999}, "Kontakt nicht gefunden")):
        with pytest.raises(Fehler, match=teil):
            vertraege.anlegen(conn, body)
    assert zaehle(conn, "vertrag") == 0
    v = vertraege.anlegen(conn, {"objekt_id": o["id"], "art": "Versicherung", "bezeichnung": "Gebäudeversicherung",
                                  "partner_kontakt_id": h["id"], "beginn": "2020-01-01", "kuendigungsfrist": "3 Monate", "verweis": "Vertragsordner"})
    assert v["partner"] == "Allianz Versicherung"
    assert [x["id"] for x in suche.suchen(conn, "Allianz") if x["typ"] == "vertrag"] == [v["id"]]
    stammdaten.kontakt_aendern(conn, h["id"], {"name": "Zurich Versicherung"})
    assert [x for x in suche.suchen(conn, "Zurich") if x["typ"] == "vertrag"]
    assert not [x for x in suche.suchen(conn, "Allianz") if x["typ"] == "vertrag"]
    assert vertraege.aendern(conn, v["id"], {"ende": "2030-12-31"})["ende"] == "2030-12-31"
    with pytest.raises(Fehler, match="ende liegt vor beginn"):
        vertraege.aendern(conn, v["id"], {"ende": "2019-01-01"})
    with pytest.raises(Fehler, match="lässt sich nicht ändern"):
        vertraege.aendern(conn, v["id"], {"objekt_id": 999})
    assert vertraege.fuer_objekt(conn, o["id"])[0]["id"] == v["id"]
    with pytest.raises(Fehler, match="Grund"):
        vertraege.loeschen(conn, v["id"], "")
    vertraege.loeschen(conn, v["id"], "gekündigt")
    assert zaehle(conn, "vertrag") == 0 and not [x for x in suche.suchen(conn, "Zurich") if x["typ"] == "vertrag"]


# ------------------------------------------------------------------ Detailantworten
def test_detail_mietverhaeltnis_und_objekt(conn):
    from app import vorgaenge
    o, k, mv = stamm(conn, zwei_mieter=True)
    k2 = conn.execute("SELECT kontakt_id FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=? ORDER BY id DESC", (mv["id"],)).fetchone()["kontakt_id"]
    t1 = vorgaenge.anlegen(conn, {"titel": "Heizung", "kontakt_id": k["id"], "objekt_id": o["id"]})
    t2 = vorgaenge.anlegen(conn, {"titel": "Wasser", "kontakt_id": k2})
    vorgaenge.anlegen(conn, {"titel": "Fremd"})
    z = zaehler.zaehler_anlegen(conn, {"objekt_id": o["id"], "bezeichnung": "Wasser", "einheit": "m³"})
    zaehler.stand_anlegen(conn, {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": 1})
    zaehler.stand_anlegen(conn, {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-02-01", "wert": 4.25})
    ereignisse.anlegen(conn, {"art": "Einzug", "datum": "2026-01-01", "mietverhaeltnis_id": mv["id"]})
    ereignisse.anlegen(conn, {"art": "Jahresversammlung", "datum": "2026-03-01", "objekt_id": o["id"]})
    vertraege.anlegen(conn, {"objekt_id": o["id"], "art": "Energie", "bezeichnung": "Gas"})
    d = stammdaten.detail(conn, mv["id"])
    assert d["miete_aktuell"] == {"grundmiete_cent": 120000, "stellplatz_cent": 5000, "kueche_cent": 0, "nebenkosten_vz_cent": 18000}
    assert [t["id"] for t in d["tickets"]] == [t2["id"], t1["id"]]               # kein Doppel, Fremd-Ticket fehlt
    assert set(d["tickets"][0]) == {"id", "nummer", "titel", "status", "frist", "datum"} and len(d["tickets"][0]["datum"]) == 10
    assert [e["art"] for e in d["ereignisse"]] == ["Einzug"]
    assert [s["verbrauch"] for s in d["zaehlerstaende"]] == [3.25, None]
    od = stammdaten.objekt_detail(conn, o["id"])
    assert [e["art"] for e in od["ereignisse"]] == ["Jahresversammlung"]
    assert od["zaehler"][0]["bezeichnung"] == "Wasser" and od["vertraege"][0]["bezeichnung"] == "Gas"
    assert [t["id"] for t in od["tickets"]] == [t1["id"]] and "datum" in od["tickets"][0]


# ------------------------------------------------------------------ Suche
def test_suche_ereignis_und_vertrag_inkl_aufraeumen(conn):
    o, k, mv = stamm(conn)
    e = ereignisse.anlegen(conn, {"art": "Sonstiges", "datum": "2026-04-01", "mietverhaeltnis_id": mv["id"], "titel": "Klingelschild",
                                   "notiz": "Hausverwaltung informiert", "verweis": "OrdnerZeta"})
    ereignisse.anlegen(conn, {"art": "Jahresversammlung", "datum": "2026-03-01", "objekt_id": o["id"], "notiz": "Quorum erreicht"})
    vertraege.anlegen(conn, {"objekt_id": o["id"], "art": "Energie", "bezeichnung": "Stromvertrag", "notiz": "Ökostrom"})
    t = {x["typ"]: x for x in suche.suchen(conn, "Klingelschild")}
    assert t["ereignis"]["id"] == e["id"] and t["ereignis"]["mietverhaeltnis_id"] == mv["id"] and t["ereignis"]["objekt_id"] is None
    assert [x for x in suche.suchen(conn, "OrdnerZeta") if x["typ"] == "ereignis"]
    assert suche.suchen(conn, "Quorum")[0]["objekt_id"] == o["id"]
    tv = suche.suchen(conn, "Ökostrom")[0]
    assert tv["typ"] == "vertrag" and tv["objekt_id"] == o["id"]
    ereignisse.aendern(conn, e["id"], {"titel": "Briefkasten"})
    assert not [x for x in suche.suchen(conn, "Klingelschild") if x["typ"] == "ereignis"]
    assert suche.suchen(conn, "Briefkasten")
    vor = sorted((x["typ"], x["id"]) for x in suche.suchen(conn, "Briefkasten", limit=None))
    conn.execute("BEGIN IMMEDIATE")
    suche.rebuild(conn)
    suche.rebuild(conn)
    conn.execute("COMMIT")
    assert sorted((x["typ"], x["id"]) for x in suche.suchen(conn, "Briefkasten", limit=None)) == vor
    assert suche.sicherstellen(conn) is False


# ------------------------------------------------------------------ API
@pytest.fixture
def client(data_dir, monkeypatch):
    monkeypatch.setenv("REIMORA_OPT_MCP_TOKEN", TOKEN)
    from app import auth, mcp
    from app.main import app
    auth.reset_limiter()
    mcp._rate.clear()
    with TestClient(app, base_url="http://testserver") as c:
        assert c.post("/api/login", json={"passwort": PW}).status_code == 200
        yield c


def api_stamm(client):
    o = client.post("/api/objekte", json={"bezeichnung": "Wohnung 12"}).json()
    k = client.post("/api/kontakte", json={"name": "Krüger, Pascal", "rolle": "Mieter"}).json()
    mv = client.post("/api/mietverhaeltnisse", json={"objekt_id": o["id"], "beginn": "2026-01-01", "grundmiete": "1200",
                                                     "nebenkosten_vz": "180", "mieter": [{"kontakt_id": k["id"]}]}).json()
    return o, k, mv


def test_api_routen(client):
    o, k, mv = api_stamm(client)
    r = client.post("/api/ereignisse", json={"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": mv["id"], "jahr": 2025,
                                              "betrag_cent": 5000, "anpassung": {"ab_monat": "2026-09", "nebenkosten_vz": "200"}})
    assert r.status_code == 200 and r.json()["mietanpassung_id"]
    eid = r.json()["id"]
    assert client.post("/api/ereignisse", json={"art": "Einzug", "datum": "kaputt", "mietverhaeltnis_id": mv["id"]}).status_code in (400, 409, 422)
    assert client.get(f"/api/ereignisse?mietverhaeltnis_id={mv['id']}").json()[0]["id"] == eid
    assert client.put(f"/api/ereignisse/{eid}", json={"notiz": "ok"}).json()["notiz"] == "ok"
    z = client.post("/api/zaehler", json={"objekt_id": o["id"], "bezeichnung": "Strom"}).json()
    s = client.post("/api/zaehlerstaende", json={"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": "5"}).json()
    assert client.put(f"/api/zaehlerstaende/{s['id']}", json={"wert": 6}).json()["wert"] == 6
    assert client.put(f"/api/zaehler/{z['id']}", json={"einheit": "m³"}).json()["einheit"] == "m³"
    v = client.post("/api/vertraege", json={"objekt_id": o["id"], "art": "Energie", "bezeichnung": "Gas"}).json()
    assert client.put(f"/api/vertraege/{v['id']}", json={"notiz": "n"}).json()["notiz"] == "n"
    d = client.get(f"/api/mietverhaeltnisse/{mv['id']}").json()
    assert len(d["ereignisse"]) == 1 and d["zaehlerstaende"][0]["wert"] == 6 and d["tickets"] == []
    od = client.get(f"/api/objekte/{o['id']}").json()
    assert od["zaehler"][0]["id"] == z["id"] and od["vertraege"][0]["id"] == v["id"] and od["ereignisse"] == []
    assert client.request("DELETE", f"/api/vertraege/{v['id']}", json={}).status_code in (400, 409, 422)
    assert client.request("DELETE", f"/api/vertraege/{v['id']}", json={"grund": "weg"}).json()["ok"] is True
    assert client.request("DELETE", f"/api/zaehler/{z['id']}", json={"grund": "weg"}).status_code in (400, 409, 422)    # hat Stand
    assert client.request("DELETE", f"/api/zaehlerstaende/{s['id']}", json={"grund": "weg"}).json()["ok"]
    assert client.request("DELETE", f"/api/zaehler/{z['id']}", json={"grund": "weg"}).json()["ok"]
    assert client.request("DELETE", f"/api/ereignisse/{eid}", json={"grund": "weg"}).json()["ok"]


# ------------------------------------------------------------------ MCP
def test_mcp_neue_werkzeuge_und_fehlerfaelle(client, data_dir):
    o, k, mv = api_stamm(client)
    client.cookies.clear()

    def roh(name, arguments):
        r = client.post("/mcp", headers={"Authorization": f"Bearer {TOKEN}"}, json={
            "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        assert r.status_code == 200, r.text
        return r.json()

    def call(name, arguments):
        j = roh(name, arguments)
        assert "result" in j and j["result"]["isError"] is False, (name, j)
        return json.loads(j["result"]["content"][0]["text"])

    def fehler(name, arguments):
        j = roh(name, arguments)
        assert "error" in j or j["result"]["isError"], (name, j)
        return json.dumps(j, ensure_ascii=False)

    e = call("ereignis_neu", {"mietverhaeltnis_id": mv["id"], "art": "Jahresabrechnung", "datum": "2026-06-01", "jahr": 2025,
                              "betrag_cent": -2000, "anpassung": {"ab_monat": "2026-09", "nebenkosten_vz": "190"}})
    assert e["ok"] and e["mietanpassung_id"] and "sollstellungen" in e
    assert "Genau ein Bezug" in fehler("ereignis_neu", {"art": "Einzug", "datum": "2026-01-01"})
    assert "titel" in fehler("ereignis_neu", {"mietverhaeltnis_id": mv["id"], "art": "Sonstiges", "datum": "2026-01-01"})
    assert call("ereignis_aendern", {"id": e["id"], "notiz": "mcp", "grund": "t"})["ok"]
    assert "Unbekanntes Feld: art" in fehler("ereignis_aendern", {"id": e["id"], "art": "Einzug"})      # Art ist im Schema nicht änderbar
    j = call("ereignis_neu", {"objekt_id": o["id"], "art": "Jahresversammlung", "datum": "2026-03-01"})
    z = call("zaehler_neu", {"objekt_id": o["id"], "bezeichnung": "Gas", "einheit": "m³"})
    assert "bezeichnung" in fehler("zaehler_neu", {"objekt_id": o["id"], "bezeichnung": ""})
    assert call("zaehler_aendern", {"id": z["id"], "notiz": "Keller"})["ok"]
    s1 = call("zaehlerstand_neu", {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": "10"})
    s2 = call("zaehlerstand_neu", {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-02-01", "wert": "12,5"})
    assert s1["verbrauch"] is None and s2["verbrauch"] == 2.5
    assert "wert" in fehler("zaehlerstand_neu", {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-03-01", "wert": "-1"})
    assert call("zaehlerstand_aendern", {"id": s2["id"], "wert": "13"})["verbrauch"] == 3
    v = call("vertrag_neu", {"objekt_id": o["id"], "art": "Versicherung", "bezeichnung": "Haftpflicht"})
    assert "art" in fehler("vertrag_neu", {"objekt_id": o["id"], "art": "Handy", "bezeichnung": "x"})
    assert call("vertrag_aendern", {"id": v["id"], "ende": "2030-01-01"})["ok"]
    md = call("mietverhaeltnis_detail", {"id": mv["id"]})
    assert [x["id"] for x in md["ereignisse"]] == [e["id"]] and len(md["zaehlerstaende"]) == 2
    od = call("objekt_detail", {"id": o["id"]})
    assert od["zaehler"][0]["id"] == z["id"] and od["vertraege"][0]["id"] == v["id"] and od["ereignisse"][0]["id"] == j["id"]
    assert "Pflichtfeld fehlt: grund" in fehler("vertrag_loeschen", {"id": v["id"]})
    assert "Grund" in fehler("vertrag_loeschen", {"id": v["id"], "grund": " "})
    assert call("suche", {"q": "Haftpflicht"})["daten"][0]["typ"] == "vertrag"
    assert call("vertrag_loeschen", {"id": v["id"], "grund": "t"})["ok"]
    assert "Zählerstand" in fehler("zaehler_loeschen", {"id": z["id"], "grund": "t"})
    assert call("zaehlerstand_loeschen", {"id": s1["id"], "grund": "t"})["ok"]
    assert call("zaehlerstand_loeschen", {"id": s2["id"], "grund": "t"})["ok"]
    assert call("zaehler_loeschen", {"id": z["id"], "grund": "t"})["ok"]
    assert call("ereignis_loeschen", {"id": j["id"], "grund": "t"})["ok"]
    assert call("ereignis_loeschen", {"id": e["id"], "grund": "t"})["ok"]
    assert call("suche", {"q": "Haftpflicht"})["daten"] == []
    c = db.connect()
    try:
        wer = {r["wer"] for r in c.execute("SELECT wer FROM aenderung WHERE tabelle IN ('ereignis','zaehler','zaehlerstand','vertrag')")}
    finally:
        c.close()
    assert wer == {"mcp"}


# ------------------------------------------------------------------ Vollexport
def test_vollexport_neue_blaetter(conn, tmp_path):
    from datetime import datetime

    from openpyxl import load_workbook

    from app import exporter
    o, k, mv = stamm(conn)
    h = stammdaten.kontakt_anlegen(conn, {"name": "Partner"})
    ereignisse.anlegen(conn, {"art": "Jahresabrechnung", "datum": "2026-06-01", "mietverhaeltnis_id": mv["id"], "jahr": 2025, "betrag_cent": -12345})
    ereignisse.anlegen(conn, {"art": "Jahresversammlung", "datum": "2026-03-01", "objekt_id": o["id"], "titel": "=SUMME(1)"})
    z = zaehler.zaehler_anlegen(conn, {"objekt_id": o["id"], "bezeichnung": "Strom"})
    zaehler.stand_anlegen(conn, {"zaehler_id": z["id"], "mietverhaeltnis_id": mv["id"], "datum": "2026-01-01", "wert": "10,125"})
    vertraege.anlegen(conn, {"objekt_id": o["id"], "art": "Energie", "bezeichnung": "Gas", "partner_kontakt_id": h["id"], "beginn": "2020-01-01"})
    exporter.vollexport(conn, ziel_dir=tmp_path, name="v.xlsx")
    wb = load_workbook(tmp_path / "v.xlsx")
    for blatt in ("Ereignisse", "Zaehler", "Zaehlerstaende", "Vertraege"):
        assert blatt in wb.sheetnames
    zeilen = {r[5].value: r for r in wb["Ereignisse"].iter_rows(min_row=2)}
    ab = zeilen["Jahresabrechnung"]
    assert isinstance(ab[6].value, datetime) and ab[6].number_format == exporter.DATUM_FMT
    assert float(ab[11].value) == -123.45 and ab[11].number_format == exporter.EURO_FMT
    assert ab[1].value == mv["id"] and ab[2].value == "Krüger, Pascal"
    assert zeilen["Jahresversammlung"][7].value == "=SUMME(1)" and zeilen["Jahresversammlung"][7].data_type == "s"       # nie Formel
    assert wb["Zaehlerstaende"]["H2"].value == 10.125 and isinstance(wb["Zaehlerstaende"]["G2"].value, datetime)
    assert wb["Vertraege"]["G2"].value == "Partner" and isinstance(wb["Vertraege"]["H2"].value, datetime)
    uebers = {r[0].value: r[1].value for r in wb["Übersicht"].iter_rows(min_row=7, max_col=2) if r[0].value}
    assert (uebers["Ereignisse"], uebers["Zaehler"], uebers["Zaehlerstaende"], uebers["Vertraege"]) == (2, 1, 1, 1)


# ------------------------------------------------------------------ Migration 6
def test_migration_6_auf_stand_5_mit_daten(tmp_path):
    from conftest import baue_db
    pfad = tmp_path / "alt.sqlite"
    baue_db(pfad, bis=5)
    c = sqlite3.connect(pfad, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.executescript("""
      INSERT INTO objekt(bezeichnung) VALUES ('Haus'); INSERT INTO kontakt(name) VALUES ('Mieter A');
      INSERT INTO mietverhaeltnis(objekt_id,mieter_kontakt_id,beginn,grundmiete_cent) VALUES (1,1,'2026-01-01',100000);
      INSERT INTO zahlung(jahr,verwendung,betrag_cent,richtung) VALUES (2026,'Test',1000,'Ausgabe');
      INSERT INTO vorgang(nummer,titel) VALUES ('V-1','Ticket');
      INSERT INTO suche(typ,ref,titel,text) VALUES ('zahlung','1','Test','x'),('vorgang','1','Ticket','y'),('geist','9','Geist','Geisterwort');
    """)
    tabellen = ["zahlung", "vorgang", "eintrag", "kontakt", "objekt", "mietverhaeltnis", "sollstellung", "mietanpassung", "aenderung"]
    vor = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tabellen}
    assert c.execute("PRAGMA user_version").fetchone()[0] == 5
    assert db.migrate(c) == 6 and db.migrate(c) == 6                  # idempotent
    assert {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tabellen} == vor
    for t in ("ereignis", "zaehler", "zaehlerstand", "vertrag"):
        assert c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert not c.execute("SELECT 1 FROM suche WHERE typ='geist'").fetchone()                  # FTS neu aufgebaut
    assert db.neueste_version() == 6 and db.NACH_MIGRATION[6] is db._nach_006
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO ereignis(art,datum) VALUES ('Einzug','2026-01-01')")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO ereignis(art,datum,mietverhaeltnis_id,objekt_id) VALUES ('Einzug','2026-01-01',1,1)")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO ereignis(art,datum,objekt_id) VALUES ('Quatsch','2026-01-01',1)")
    c.close()
