from datetime import date

import pytest

from app import auswertung, core, db


def _mv(conn, beginn="2026-11-01", ende=None, **kw):
    conn.execute("INSERT INTO objekt(bezeichnung) VALUES ('Whg 20')")
    conn.execute("INSERT INTO kontakt(name,rolle_id) VALUES ('Mieter Test',"
                 "(SELECT id FROM werteliste WHERE liste='kontakt_rolle' AND schluessel='mieter'))")
    w = dict(objekt_id=1, mieter_kontakt_id=1, beginn=beginn, ende=ende, grundmiete_cent=120000,
             stellplatz_cent=5000, kueche_cent=7500, nebenkosten_vz_cent=18000, faellig_tag=3)
    w.update(kw)
    cur = conn.execute(f"INSERT INTO mietverhaeltnis({','.join(w)}) VALUES ({','.join('?' * len(w))})", tuple(w.values()))
    return cur.lastrowid


HEUTE = date(2026, 12, 21)


def test_sollstellungen_automatisch(conn):
    mv = _mv(conn)
    r = core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    # Nov 2026 … Jan 2027 = laufender + Folgemonat (B1/U-31) × 4 Arten
    assert r["neu"] == 3 * 4
    s = conn.execute("SELECT SUM(soll_cent) FROM sollstellung WHERE periode='2026-11'").fetchone()[0]
    assert s == 150500                                    # 1.505,00 €
    assert conn.execute("SELECT faellig FROM sollstellung WHERE periode='2026-12' AND art='Miete'").fetchone()[0] == "2026-12-03"
    # idempotent
    assert core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)["neu"] == 0


def test_mieterhoehung_ab_monat(conn):
    mv = _mv(conn)
    core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    conn.execute("INSERT INTO mietanpassung(mietverhaeltnis_id,ab_monat,grundmiete_cent,stellplatz_cent,kueche_cent,nebenkosten_vz_cent) "
                 "VALUES (?,?,?,?,?,?)", (mv, "2027-01", 125000, 5000, 7500, 18000))
    r = core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    assert r["angepasst"] == 1                            # nur die Miete ändert sich, und nur Jan 2027 liegt im Horizont (B1)
    get = lambda per: conn.execute("SELECT soll_cent FROM sollstellung WHERE periode=? AND art='Miete'", (per,)).fetchone()[0]
    assert get("2026-12") == 120000 and get("2027-01") == 125000


def test_ende_blendet_spaetere_aus(conn):
    mv = _mv(conn)
    core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    conn.execute("UPDATE mietverhaeltnis SET ende='2026-12-31' WHERE id=?", (mv,))
    r = core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    assert r["ausgeblendet"] == 4                          # nur Jan 2027 ist überzählig (Horizont B1)
    assert conn.execute("SELECT MAX(periode) FROM sollstellung WHERE ausgeblendet=0").fetchone()[0] == "2026-12"


def _einnahme(conn, mv, betrag, datum, **kw):
    return core.zahlung_anlegen(conn, dict(verwendung="Miete", betrag=betrag, richtung="Einnahme", datum_zahlung=datum,
                                           mietverhaeltnis_id=mv, **kw), heute=HEUTE)


def test_auto_zuordnung_eindeutig_und_monatssumme(conn):
    mv = _mv(conn)
    core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    a = _einnahme(conn, mv, "1505,00", "2026-11-03")      # = Summe aller offenen Zeilen im Monat
    assert a["zuordnung"] == {"zugeordnet": True, "regel": "monatssumme", "sollstellungen": a["zuordnung"]["sollstellungen"]}
    assert len(a["zuordnung"]["sollstellungen"]) == 4
    b = _einnahme(conn, mv, "180,00", "2026-12-03")       # genau eine offene Zeile mit 180 € im Dezember
    assert b["zuordnung"]["regel"] == "eindeutig"
    ab = core.abgleich(conn, mv, HEUTE)
    # Dezember: 1325 offen und fällig (Dez 3. < 21.12.)
    assert ab["rueckstand_cent"] == 132500
    assert ab["ist_cent"] == 150500 + 18000
    assert ab["naechste_erwartete"]["periode"] == "2027-01"


def test_teilzahlung_und_vorschlag_bestaetigen(conn):
    mv = _mv(conn)
    core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    z = _einnahme(conn, mv, "1000,00", "2026-11-05")
    assert not z["zuordnung"]["zugeordnet"]
    v = z["vorschlaege"]
    assert v and v[0]["periode"] == "2026-11"
    miete = conn.execute("SELECT id FROM sollstellung WHERE periode='2026-11' AND art='Miete'").fetchone()[0]
    core.zuordnen(conn, z["id"], [{"sollstellung_id": miete, "betrag_cent": 100000}])
    ab = core.abgleich(conn, mv, HEUTE)
    zeile = next(x for x in ab["zeilen"] if x["id"] == miete)
    assert zeile["status"] == "teilbezahlt" and zeile["rest_cent"] == 20000
    assert ab["rueckstand_cent"] >= 20000
    with pytest.raises(core.Fehler):                       # mehr als verfügbar
        core.zuordnen(conn, z["id"], [{"sollstellung_id": miete, "betrag_cent": 1}])


def test_ueberzahlung_wird_angezeigt(conn):
    mv = _mv(conn)
    core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    z = _einnahme(conn, mv, "2000,00", "2026-11-05")
    soll = conn.execute("SELECT id FROM sollstellung WHERE periode='2026-11' AND art='Miete'").fetchone()[0]
    core.zuordnen(conn, z["id"], [{"sollstellung_id": soll, "betrag_cent": 120000}])
    ab = core.abgleich(conn, mv, HEUTE)
    assert ab["unzugeordnet_cent"] == 200000 - 120000


def test_einnahmen_zaehlen_nicht_in_kostensummen_und_sind_negativ(conn):
    mv = _mv(conn)
    core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    z = _einnahme(conn, mv, "1505,00", "2026-11-03")
    assert z["betrag_cent"] == -150500
    assert auswertung.jahreswerte(conn, 2026)["gesamt_cent"] == 0


def test_storno_gegenbuchung_beide_sichtbar(conn):
    mv = _mv(conn)
    core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    z = _einnahme(conn, mv, "1505,00", "2026-11-03")
    r = core.storno(conn, z["id"], "Fehlbuchung", datum="2026-11-04")
    assert r["storno"]["betrag_cent"] == 150500 and r["storno"]["storno_von_id"] == z["id"]
    ab = core.abgleich(conn, mv, HEUTE)
    assert ab["ist_cent"] == 0                             # Soll-Zeilen wieder offen
    assert len(core.zahlungen_liste(conn)) == 2            # beide sichtbar
    with pytest.raises(core.Fehler):
        core.storno(conn, z["id"], "nochmal")
    with pytest.raises(core.Fehler):
        core.storno(conn, r["storno"]["id"], "storno vom storno")
    with pytest.raises(core.Fehler):
        core.ausblenden(conn, z["id"], "x")                # stornierte bleiben sichtbar
    assert any(v["aktion"] == "storniert" for v in core.verlauf(conn, "zahlung", z["id"]))


def test_storno_ausgabe_summen_netto_null(conn):
    z = core.zahlung_anlegen(conn, dict(verwendung="Reparatur Heizung", betrag="500,00", richtung="Ausgabe",
                                        datum_zahlung="2026-05-01", steuerart="Sofort"))
    assert auswertung.jahreswerte(conn, 2026)["sofort_cent"] == 50000
    core.storno(conn, z["id"], "doppelt gebucht")
    assert auswertung.jahreswerte(conn, 2026)["sofort_cent"] == 0


def test_ausblenden_wiederherstellen_summen_und_suche(conn):
    from app import suche
    z = core.zahlung_anlegen(conn, dict(verwendung="Test Schornsteinfeger", betrag="80,00", datum_zahlung="2026-06-01",
                                        steuerart="Sofort", empfaenger="Müller"))
    assert suche.suchen(conn, "Schornstein")
    with pytest.raises(core.Fehler):
        core.ausblenden(conn, z["id"], "  ")     # Ausblenden ist nicht in der Q-4-Liste: Grund bleibt Pflicht
    core.ausblenden(conn, z["id"], "Eingabefehler")
    assert auswertung.jahreswerte(conn, 2026)["sofort_cent"] == 0
    assert not suche.suchen(conn, "Schornstein")
    assert core.zahlungen_liste(conn) == []
    assert len(core.zahlungen_liste(conn, ausgeblendet=True)) == 1
    core.wiederherstellen(conn, z["id"], "doch richtig")
    assert auswertung.jahreswerte(conn, 2026)["sofort_cent"] == 8000
    assert suche.suchen(conn, "Schornstein")
    # 0.13.1 (L-08): Verläufe kommen neueste zuerst
    assert [v["aktion"] for v in core.verlauf(conn, "zahlung", z["id"])] == ["wiederhergestellt", "ausgeblendet", "angelegt"]


def test_aendern_grund_optional_und_schreibt_verlauf(conn):
    """0.13.0: Begründung im Bearbeiten optional — MCP verlangt weiterhin einen Grund."""
    z = core.zahlung_anlegen(conn, dict(verwendung="X", betrag="1,00", datum_zahlung="2026-01-01"))
    core.zahlung_aendern(conn, z["id"], {"notiz": "a"}, "")             # ohne Grund erlaubt
    with pytest.raises(core.Fehler):
        core.zahlung_aendern(conn, z["id"], {"betrag_cent": 5}, "Korrektur")   # Betrag nur per Storno
    core.zahlung_aendern(conn, z["id"], {"notiz": "neu"}, "Notiz ergänzt")
    v = core.verlauf(conn, "zahlung", z["id"])[0]   # 0.13.1 (L-08): neueste zuerst
    assert v["aktion"] == "geändert" and v["grund"] == "Notiz ergänzt"


def test_validierung(conn):
    for bad in (dict(verwendung="", betrag="1"), dict(verwendung="a", betrag="abc"), dict(verwendung="a", betrag="1,234"),
                dict(verwendung="a", betrag="1", richtung="Quatsch"), dict(verwendung="a", betrag="1", steuerart="x"),
                dict(verwendung="a", betrag="1", richtung="Einnahme")):
        with pytest.raises(core.Fehler):
            core.zahlung_anlegen(conn, bad)


def test_negative_ausgabe_und_null_abgelehnt(conn):
    for bad in (dict(verwendung="a", betrag_cent=-100), dict(verwendung="a", betrag="-1,00"), dict(verwendung="a", betrag="0")):
        with pytest.raises(core.Fehler):
            core.zahlung_anlegen(conn, bad)
    ok = core.zahlung_anlegen(conn, dict(verwendung="(davon Erhaltungsrücklage)", betrag="-37,18", kategorie="Erhaltungsrücklage",
                                         steuerart="Sofort", datum_zahlung="2026-12-02"))
    assert ok["betrag_cent"] == -3718


def test_datumsaenderung_verschiebt_jahr_bei_app_buchung(conn):
    z = core.zahlung_anlegen(conn, dict(verwendung="X", betrag="10", datum_zahlung="2025-12-30", steuerart="Sofort"))
    assert z["jahr"] == 2025
    n = core.zahlung_aendern(conn, z["id"], {"datum_zahlung": "2026-01-02"}, "Datum korrigiert")
    assert n["jahr"] == 2026
    assert auswertung.jahreswerte(conn, 2025)["sofort_cent"] == 0 and auswertung.jahreswerte(conn, 2026)["sofort_cent"] == 1000
    assert core.verlauf(conn, "zahlung", z["id"])[0]["vorher_json"].count("2025") >= 1   # 0.13.1 (L-08): neueste zuerst
