"""1.0.0 WP4a: Mietverhältnis-Backend — Mieter-Kontakt über Name sicherstellen, Mitbewohner-Name
aus dem Kontakt, Soll-Guard in soll_aendern, Mietanpassung erbt von der letzten Anpassung."""
import pytest

from app import config, core, stammdaten
from app.core import Fehler


def objekt(conn, bez):
    return stammdaten.objekt_anlegen(conn, {"bezeichnung": bez}, wer="t")["id"]


def kontakt_rolle(conn, name):
    r = conn.execute("SELECT w.text FROM kontakt k JOIN werteliste w ON w.id=k.rolle_id WHERE k.name=?",
                     (name,)).fetchone()
    return r[0] if r else None


def soll_id(conn, mid, periode, art="Miete"):
    r = conn.execute("SELECT id FROM sollstellung WHERE mietverhaeltnis_id=? AND periode=? AND art=?",
                     (mid, periode, art)).fetchone()
    assert r, (mid, periode, art)
    return r[0]


def test_mieter_ohne_kontakt_id_legt_kontakt_rolle_mieter_an(conn):
    oid = objekt(conn, "Wohnung WP4a")
    mv = stammdaten.mv_neu(conn, {"objekt_id": oid, "beginn": config.heute().isoformat(),
                                  "grundmiete": "1000", "mieter": [{"name": "  Anna Muster  "}]}, wer="t")
    assert kontakt_rolle(conn, "Anna Muster") == "Mieter"            # Name wird getrimmt
    d = stammdaten.detail(conn, mv["id"])
    assert [p["name"] for p in d["personen"]] == ["Anna Muster"]     # Person am MV sichtbar
    kid = conn.execute("SELECT id FROM kontakt WHERE name='Anna Muster'").fetchone()[0]
    assert d["personen"][0]["kontakt_id"] == kid
    with pytest.raises(Fehler):                                      # ohne Kontakt und Namen
        stammdaten.mv_neu(conn, {"objekt_id": oid, "beginn": config.heute().isoformat(),
                                 "mieter": [{"einzug": "2026-01-01"}]}, wer="t")


def test_mitbewohner_ohne_kontakt_wie_heute_rolle_sonstiges_beim_anlegen(conn):
    """Ohne kontakt_id bleiben Name+Verhaeltnis wie heute (BAUPLAN WP4a.2, bestehender Test
    test_stammdaten_erfassung: keine Kontaktzeile). Die Rolle für Mitbewohner-Kontakte
    („Sonstiges“, BAUPLAN §3) trägt _kontakt_sicherstellen beim expliziten Anlegen."""
    oid = objekt(conn, "Wohnung WP4a")
    mv = stammdaten.mv_neu(conn, {"objekt_id": oid, "beginn": config.heute().isoformat(),
                                  "mieter": [{"name": "Max Mustermann"}]}, wer="t")
    d = stammdaten.person_neu(conn, mv["id"], "Mitbewohner", {"name": "Lisa", "verhaeltnis": "Kind"}, wer="t")
    p = [p for p in d["personen"] if p["rolle"] == "Mitbewohner"][0]
    assert (p["name"], p["verhaeltnis"], p["kontakt_id"]) == ("Lisa", "Kind", None)
    assert conn.execute("SELECT COUNT(*) FROM kontakt WHERE name='Lisa'").fetchone()[0] == 0
    kid = stammdaten._kontakt_sicherstellen(conn, "Lisa", "Sonstiges")   # BAUPLAN §3: Mitbewohner-Rolle
    assert kontakt_rolle(conn, "Lisa") == "Sonstiges" and kid > 0


def test_gleicher_name_zweites_mv_nimmt_den_selben_kontakt(conn):
    o1, o2 = objekt(conn, "Haus A"), objekt(conn, "Haus B")
    beginn = config.heute().isoformat()
    mv1 = stammdaten.mv_neu(conn, {"objekt_id": o1, "beginn": beginn, "mieter": [{"name": "Dora Doppel"}]}, wer="t")
    mv2 = stammdaten.mv_neu(conn, {"objekt_id": o2, "beginn": beginn, "mieter": [{"name": "Dora Doppel"}]}, wer="t")
    ids = [r[0] for r in conn.execute("SELECT id FROM kontakt WHERE name='Dora Doppel'")]
    assert len(ids) == 1                                              # kein zweiter Datensatz
    assert mv1["personen"][0]["kontakt_id"] == ids[0] == mv2["personen"][0]["kontakt_id"]


def test_mitbewohner_mit_kontakt_id_uebernimmt_kontaktnamen(conn):
    oid = objekt(conn, "Wohnung WP4a")
    k = stammdaten.kontakt_anlegen(conn, {"name": "Erik Eggers", "rolle": "Sonstiges"}, wer="t")
    mv = stammdaten.mv_neu(conn, {"objekt_id": oid, "beginn": config.heute().isoformat(),
                                  "mieter": [{"name": "Max Mustermann"}]}, wer="t")
    d = stammdaten.person_neu(conn, mv["id"], "Mitbewohner",
                              {"kontakt_id": k["id"], "name": "Anderer Name", "verhaeltnis": "Partner"}, wer="t")
    p = [p for p in d["personen"] if p["rolle"] == "Mitbewohner"][0]
    assert (p["name"], p["kontakt_id"]) == ("Erik Eggers", k["id"])   # Payload-Name wird ignoriert
    with pytest.raises(Fehler):                                       # verhaeltnis ist Pflicht
        stammdaten.person_neu(conn, mv["id"], "Mitbewohner", {"kontakt_id": k["id"]}, wer="t")
    with pytest.raises(Fehler):                                       # Kontakt fehlt
        stammdaten.person_neu(conn, mv["id"], "Mitbewohner",
                              {"kontakt_id": 99999, "verhaeltnis": "Partner"}, wer="t")


def test_person_aendern_mieter_ohne_kontakt_legt_kontakt_an(conn):
    oid = objekt(conn, "Wohnung WP4a")
    mv = stammdaten.mv_neu(conn, {"objekt_id": oid, "beginn": config.heute().isoformat(),
                                  "mieter": [{"name": "Max Mustermann"}]}, wer="t")
    # Legacy-Zeile: Mieter ohne kontakt_id (älterer Bestand) direkt anlegen
    conn.execute("INSERT INTO mietverhaeltnis_person(mietverhaeltnis_id,rolle,kontakt_id,name,sortierung) "
                 "VALUES (?,?,?,?,?)", (mv["id"], "Mieter", None, "Alt Name", 9))
    pid = conn.execute("SELECT id FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=? AND kontakt_id IS NULL",
                       (mv["id"],)).fetchone()[0]
    d = stammdaten.person_aendern(conn, mv["id"], pid, {"name": "Neu Name"}, wer="t")
    p = [p for p in d["personen"] if p["id"] == pid][0]
    kid = conn.execute("SELECT id FROM kontakt WHERE name='Neu Name'").fetchone()
    assert kid and p["kontakt_id"] == kid[0] and p["name"] == "Neu Name"
    assert kontakt_rolle(conn, "Neu Name") == "Mieter"


def test_person_aendern_mieter_neuer_name_wechselt_kontakt(conn):
    """Luna-Befund WP4a: name ohne kontakt_id auch bei einem Mieter mit vorhandener kontakt_id."""
    oid = objekt(conn, "Wohnung WP4a")
    mv = stammdaten.mv_neu(conn, {"objekt_id": oid, "beginn": config.heute().isoformat(),
                                  "mieter": [{"name": "Max Mustermann"}]}, wer="t")
    pid = mv["personen"][0]["id"]
    d = stammdaten.person_aendern(conn, mv["id"], pid, {"name": "Moritz Muster"}, wer="t")
    p = [p for p in d["personen"] if p["id"] == pid][0]
    kid = conn.execute("SELECT id FROM kontakt WHERE name='Moritz Muster'").fetchone()[0]
    assert p["kontakt_id"] == kid and p["name"] == "Moritz Muster"
    assert kontakt_rolle(conn, "Moritz Muster") == "Mieter"


def test_rolle_id_kleinschreibung_und_fallback(conn):
    mieter = conn.execute("SELECT id FROM werteliste WHERE liste='kontakt_rolle' AND text='Mieter'").fetchone()[0]
    sonst = conn.execute("SELECT id FROM werteliste WHERE liste='kontakt_rolle' AND text='Sonstiges'").fetchone()[0]
    assert stammdaten._rolle_id(conn, "mieter") == mieter
    assert stammdaten._rolle_id(conn, "Unbekannte Rolle") == sonst
    assert stammdaten._rolle_id(conn, None) == sonst
    # ohne „Sonstiges" greift der erste Eintrag alphabetisch (Luna-Befund zum Fallback)
    conn.execute("DELETE FROM werteliste WHERE liste='kontakt_rolle' AND text='Sonstiges'")
    erster = conn.execute("SELECT id FROM werteliste WHERE liste='kontakt_rolle' ORDER BY text LIMIT 1").fetchone()[0]
    assert stammdaten._rolle_id(conn, "Unbekannte Rolle") == erster


def test_soll_guard_vergangener_und_laufender_monat(conn):
    jetzt = config.heute().strftime("%Y-%m")
    vergangen = core._month_add(jetzt, -2)
    oid = objekt(conn, "Wohnung WP4a")
    mv = stammdaten.mv_neu(conn, {"objekt_id": oid, "beginn": vergangen + "-01", "grundmiete": "1000",
                                  "mieter": [{"name": "Gerd Guard"}]}, wer="t")
    sid_alt, sid_jetzt = soll_id(conn, mv["id"], vergangen), soll_id(conn, mv["id"], jetzt)
    with pytest.raises(Fehler):                       # vergangener Monat, ohne Zuordnung
        stammdaten.soll_aendern(conn, sid_alt, "zu spät", betrag="900", wer="t")
    r = stammdaten.soll_aendern(conn, sid_jetzt, "läuft", betrag="900", wer="t")
    assert (r["soll_cent"], r["manuell"]) == (90000, 1)


def test_soll_guard_mit_zuordnung_differenz_akzeptiert_bleibt_ok(conn):
    h = config.heute()
    jetzt = h.strftime("%Y-%m")
    oid = objekt(conn, "Wohnung WP4a")
    mv = stammdaten.mv_neu(conn, {"objekt_id": oid, "beginn": jetzt + "-01", "grundmiete": "1000",
                                  "mieter": [{"name": "Zora Zuordnung"}]}, wer="t")
    sid = soll_id(conn, mv["id"], jetzt)
    z = core.zahlung_anlegen(conn, {"verwendung": "Guard-Teilzahlung", "betrag": "7", "richtung": "Einnahme",
                                    "kategorie": "Miete", "steuerart": "keine",
                                    "datum_zahlung": h.isoformat()}, wer="t")
    conn.execute("INSERT INTO zuordnung(zahlung_id,sollstellung_id,betrag_cent) VALUES (?,?,?)", (z["id"], sid, 700))
    with pytest.raises(Fehler):                       # zugeordnete Zeile → Guard
        stammdaten.soll_aendern(conn, sid, "geht nicht", betrag="500", wer="t")
    r = stammdaten.soll_aendern(conn, sid, "Differenz akzeptiert", wer="t", differenz="akzeptiert")
    assert (r["soll_cent"], r["manuell"]) == (700, 1)  # Teilzahlung: Soll = gezahlt, Guard greift nicht


def test_mieteingang_bestaetigen_teilzahlung_trotz_guard(conn):
    h = config.heute()
    jetzt = h.strftime("%Y-%m")
    oid = objekt(conn, "Wohnung WP4a")
    mv = stammdaten.mv_neu(conn, {"objekt_id": oid, "beginn": jetzt + "-01", "grundmiete": "1000",
                                  "mieter": [{"name": "Thea Teilzahl"}]}, wer="t")
    sid = soll_id(conn, mv["id"], jetzt)
    r1 = core.mieteingang_bestaetigen(conn, {"periode": jetzt, "datum": h.isoformat(),
                                             "positionen": [{"sollstellung_id": sid, "betrag": "400"}]}, wer="t")
    assert r1["zuordnungen"] == 1 and r1["offen"] is True      # Teilzahlung bleibt offen
    r2 = core.mieteingang_bestaetigen(conn, {"periode": jetzt, "datum": h.isoformat(),
                                             "positionen": [{"sollstellung_id": sid, "betrag": "1000"}]}, wer="t")
    assert r2["zuordnungen"] == 1 and r2["offen"] is False     # Rest nachbuchen bleibt möglich


def test_mietanpassung_erbt_von_der_letzten_anpassung(conn):
    oid = objekt(conn, "Wohnung WP4a")
    mv = stammdaten.mv_neu(conn, {"objekt_id": oid, "beginn": "2026-01-01", "grundmiete": "1000",
                                  "stellplatz": "50", "kueche": "30", "nebenkosten_vz": "100",
                                  "mieter": [{"name": "Adam Anpassung"}]}, wer="t")
    stammdaten.mietanpassung_neu(conn, mv["id"], {"ab_monat": "2027-01", "grundmiete": "1500"}, wer="t")
    stammdaten.mietanpassung_neu(conn, mv["id"], {"ab_monat": "2027-03", "nebenkosten_vz": "200"}, wer="t")
    stammdaten.mietanpassung_neu(conn, mv["id"], {"ab_monat": "2027-05", "nebenkosten_vz": "0"}, wer="t")

    def zeile(ab):
        return conn.execute("SELECT grundmiete_cent, stellplatz_cent, kueche_cent, nebenkosten_vz_cent "
                            "FROM mietanpassung WHERE mietverhaeltnis_id=? AND ab_monat=?", (mv["id"], ab)).fetchone()

    assert tuple(zeile("2027-01")) == (150000, 5000, 3000, 10000)
    assert tuple(zeile("2027-03")) == (150000, 5000, 3000, 20000)   # erbt Miete der letzten Anpassung
    assert tuple(zeile("2027-05")) == (150000, 5000, 3000, 0)       # "0" = Position entfällt
