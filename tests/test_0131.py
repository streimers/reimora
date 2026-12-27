"""0.13.1 — Korrekturrunde: verbindliche Q-Entscheidungen und L-Fixes.

Backend: Q-1 (/uebersicht `alle`), Q-4 (Begründung optional), Q-6 (einnahmen_alle_aufschl),
Q-7 (AfA-Basis raus), Q-9 (Ticket-Richtung, Migration 015), Q-11 (Betrag im Bearbeiten),
L-08 (Verläufe neueste zuerst), L-12 (Wertelisten-Begründung + /verlauf), L-46 (Suche:
Soll-Zeilen und Begründungen), L-75 (Häkchen bei Erhaltungsrücklage), L-81 (Zahlungsfilter
über die API). Frontend: statische Checks wie in test_ui_093.
"""
from pathlib import Path

import pytest
from datetime import date
from fastapi.testclient import TestClient

PW = "test-passwort-123"
APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


@pytest.fixture
def client(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as c:
        yield c


@pytest.fixture
def login(client):
    r = client.post("/api/login", json={"passwort": PW})
    assert r.status_code == 200
    return client


def stamm(conn):
    """Ein Objekt, ein Kontakt, ein Mietverhältnis mit Soll-Zeilen (wie andere Tests)."""
    from app import stammdaten
    o = stammdaten.objekt_anlegen(conn, {"bezeichnung": "Wohnung 1"})
    k = stammdaten.kontakt_anlegen(conn, {"name": "Mieterin", "rolle": "Mieter"})
    mv = stammdaten.mv_neu(conn, {"objekt_id": o["id"], "beginn": "2026-01-01", "grundmiete": "1000",
                                  "nebenkosten_vz": "100", "mieter": [{"kontakt_id": k["id"]}]})
    return o, k, mv


# ------------------------------------------------------------------ Q-4: Begründung optional
def test_q4_storno_ohne_grund(conn):
    from app import core
    z = core.zahlung_anlegen(conn, dict(verwendung="X", betrag="10,00", datum_zahlung="2026-02-01", steuerart="Sofort"))
    r = core.storno(conn, z["id"], "   ")                       # leer = keine Begründung, kein Fehler
    assert r["storno"]["betrag_cent"] == -1000
    v = core.verlauf(conn, "zahlung", z["id"])[0]               # L-08: neueste zuerst
    assert v["aktion"] == "storniert" and not v["grund"]


def test_q4_loeschen_und_person_ohne_grund(conn):
    from app import loeschen, stammdaten
    o, k, mv = stamm(conn)
    k2 = stammdaten.kontakt_anlegen(conn, {"name": "Zweitmieter", "rolle": "Mieter"})
    stammdaten.person_neu(conn, mv["id"], "Mieter", {"kontakt_id": k2["id"]})
    pid = mv["personen"][0]["id"]
    stammdaten.person_entfernen(conn, mv["id"], pid, "")        # leer erlaubt (Q-4)
    assert len(stammdaten.detail(conn, mv["id"])["personen"]) == 1
    r = loeschen.loeschen(conn, "objekt", o["id"], "")          # Löschen ohne Begründung
    assert r["ok"]


def test_q4_bestaetigung_ohne_grund(login):
    r = login.post("/api/zahlungen", json={"verwendung": "Y", "betrag": "5", "datum_zahlung": "2026-03-01", "steuerart": "Sofort"})
    zid = r.json()["id"]
    r = login.put(f"/api/zahlungen/{zid}", json={"bezahlt": "ja", "datum_zahlung": "2026-03-02"})   # ohne grund
    assert r.status_code == 200 and r.json()["bezahlt"] == "ja"


# ------------------------------------------------------------------ Q-11: Betrag im Bearbeiten
def test_q11_betrag_aendern_vorzeichen_und_verlauf(conn):
    from app import core
    z = core.zahlung_anlegen(conn, dict(verwendung="B", betrag="20,00", datum_zahlung="2026-04-01", steuerart="Sofort"))
    n = core.zahlung_aendern(conn, z["id"], {"betrag": "15,50"}, "")
    assert n["betrag_cent"] == 1550                              # Ausgabe bleibt positiv
    e = core.zahlung_anlegen(conn, dict(verwendung="E", betrag="7,30", richtung="Einnahme", kategorie="Sonstiges",
                                        datum_zahlung="2026-04-02"))
    n2 = core.zahlung_aendern(conn, e["id"], {"betrag": "9,00"}, "Korrektur")
    assert n2["betrag_cent"] == -900                              # Einnahme negativ (Buchungssicht)
    v = core.verlauf(conn, "zahlung", e["id"])[0]
    import json as _json
    assert _json.loads(v["vorher_json"])["betrag_cent"] == -730   # Verlauf trägt den alten Betrag (alt → neu)


def test_q11_betrag_gesperrte_faelle(conn):
    from app import core
    z = core.zahlung_anlegen(conn, dict(verwendung="B", betrag="20,00", datum_zahlung="2026-04-01", steuerart="Sofort"))
    with pytest.raises(core.Fehler, match="betrag_cent ist als Eingabe gesperrt"):
        core.zahlung_aendern(conn, z["id"], {"betrag_cent": 5}, "x")
    with pytest.raises(core.Fehler, match="kein Minus"):
        core.zahlung_aendern(conn, z["id"], {"betrag": "-12,34"}, "x")      # Fix (Luna 8): kein stilles abs()
    with pytest.raises(core.Fehler, match="größer als 0"):
        core.zahlung_aendern(conn, z["id"], {"betrag": "0"}, "x")
    s = core.storno(conn, z["id"], "doppelt")
    with pytest.raises(core.Fehler, match="Storno-Paar"):
        core.zahlung_aendern(conn, s["storno"]["id"], {"betrag": "3"}, "x")


def test_q11_vorgangsbuchung_gesperrt(conn):
    from app import core
    o, k, mv = stamm(conn)
    soll = [z for z in core.abgleich(conn, mv["id"], date(2026, 6, 1))["zeilen"] if z["status"] != "bezahlt"]
    r = core.mieteingang_bestaetigen(conn, {"mietverhaeltnis_id": mv["id"], "periode": soll[0]["periode"],
                                            "datum": "2026-06-01",
                                            "positionen": [{"sollstellung_id": soll[0]["id"], "haken": True,
                                                            "betrag": str(soll[0]["soll_cent"] / 100).replace(".", ","), "akzeptiert": 0, "grund": ""}]},
                                    heute=date(2026, 6, 1))
    with pytest.raises(core.Fehler, match="Vorgangsbuchung"):
        core.zahlung_aendern(conn, r["id"], {"betrag": "100"}, "x")


# ------------------------------------------------------------------ L-75: Häkchen bei Erhaltungsrücklage
def test_l75_haken_bei_erhaltungsruecklage_verboten(conn):
    from app import core
    with pytest.raises(core.Fehler, match="weg_topf: Erhaltungsrücklage"):
        core.zahlung_anlegen(conn, dict(verwendung="RL", betrag="50", kategorie="Erhaltungsrücklage",
                                        steuerart="keine", datum_zahlung="2026-07-01", bezahlt="ja", weg_topf=1))
    z = core.zahlung_anlegen(conn, dict(verwendung="RL2", betrag="50", kategorie="Erhaltungsrücklage",
                                        steuerart="keine", datum_zahlung="2026-07-02", bezahlt="ja"))
    with pytest.raises(core.Fehler, match="weg_topf: Erhaltungsrücklage"):
        core.zahlung_aendern(conn, z["id"], {"weg_topf": 1}, "x")


# ------------------------------------------------------------------ Q-1 / Q-6 / Q-7: Auswertung
def test_q1_uebersicht_alle(login):
    login.post("/api/zahlungen", json={"verwendung": "A", "betrag": "100", "datum_zahlung": "2025-01-05", "steuerart": "Sofort"})
    login.post("/api/zahlungen", json={"verwendung": "B", "betrag": "40", "datum_zahlung": "2026-02-05", "steuerart": "Sofort"})
    u = login.get("/api/uebersicht").json()
    assert set(u["alle"]) == {"bezahlt_cent", "offen_cent"}
    assert u["alle"]["bezahlt_cent"] == 14000 and u["alle"]["offen_cent"] == 0   # über alle Jahre


def test_q6_einnahmen_aufschluesselung_feste_schluessel(conn):
    from app import auswertung, core
    for verw, betrag, kat in (("Küche", "100", "Küche"), ("Stellplatz", "50", "Stellplatz"),
                              ("Miete", "1200", "Miete"), ("Rückfluss", "10", "Darlehensrückfluss")):
        core.zahlung_anlegen(conn, dict(verwendung=verw, betrag=betrag, richtung="Einnahme", kategorie=kat,
                                        datum_zahlung="2026-08-01", bezahlt="ja"))
    w = auswertung.jahreswerte(conn, 2026)
    a = w["einnahmen_alle_aufschl"]
    assert set(a) == {"kueche", "stellplatz", "nebenkosten", "miete", "sonstiges"}
    assert a["kueche"]["betrag_cent"] == 10000 and a["miete"]["betrag_cent"] == 120000
    assert a["sonstiges"]["betrag_cent"] == 1000                      # Darlehensrückfluss → Sonstiges
    assert a["kueche"]["anzahl_zeilen"] == 1
    summe = sum(x["betrag_cent"] for x in a.values())
    assert summe == w["einnahmen_alle_cent"]                          # Zeilen summieren zur Kachel


def test_q7_afa_basis_raus_weg_topf_zeilen_dafuer(conn):
    from app import auswertung
    w = auswertung.jahreswerte(conn, 2026)
    for feld in ("afa_wohnung_leitwert_cent", "afa_wohnung_davon_bezahlt_cent",
                 "afa_kueche_leitwert_cent", "afa_kueche_davon_bezahlt_cent"):
        assert feld not in w, feld
    for feld in ("weg_topf_cent", "weg_topf_zufluss_jahr_cent", "weg_topf_minderung_jahr_cent"):
        assert feld in w, feld


# ------------------------------------------------------------------ L-12: Wertelisten-Begründung
def test_l12_wertelisten_grund_in_verlauf(conn):
    from app import wertelisten
    e = wertelisten.neu(conn, "zahlung_kategorie", "Neu-Kategorie", gilt_fuer="beide", steuerrelevant=1, grund="Probe")
    assert conn.execute("SELECT grund FROM aenderung WHERE tabelle='werteliste' AND aktion='angelegt'").fetchone()["grund"] == "Probe"
    wertelisten.umbenennen(conn, e["id"], "Neu-Kategorie-2", grund="Tippfehler")
    assert conn.execute("SELECT grund FROM aenderung WHERE tabelle='werteliste' AND aktion='geändert'").fetchone()["grund"] == "Tippfehler"
    wertelisten.loeschen(conn, e["id"], grund="Doppelt")
    assert conn.execute("SELECT grund FROM aenderung WHERE tabelle='werteliste' AND aktion='gelöscht'").fetchone()["grund"] == "Doppelt"


def test_l12_verlauf_route_kennt_werteliste_und_sollstellung(login, conn):
    from app import wertelisten
    e = wertelisten.neu(conn, "zahlung_kategorie", "Route-Test", gilt_fuer="beide", steuerrelevant=1, grund="per API sichtbar")
    r = login.get(f"/api/verlauf?tabelle=werteliste&id={e['id']}")
    assert r.status_code == 200 and r.json()[0]["grund"] == "per API sichtbar"


# ------------------------------------------------------------------ Q-9: Ticket-Richtung (Migration 015)
def test_q9_ticket_richtung(conn):
    from app import db, vorgaenge
    assert db.neueste_version() == 18
    a = vorgaenge.anlegen(conn, {"titel": "Mit Richtung", "richtung": "ein"}, heute=date(2026, 9, 1))
    assert a["richtung"] == "ein"
    d = vorgaenge.detail(conn, a["id"], date(2026, 9, 1))
    assert d["richtung"] == "ein"
    from app.core import Fehler
    with pytest.raises(Fehler, match="richtung"):
        vorgaenge.anlegen(conn, {"titel": "Kaputt", "richtung": "quer"}, heute=date(2026, 9, 1))
    d = vorgaenge.aendern(conn, a["id"], {"richtung": "aus"}, grund="gedreht", heute=date(2026, 9, 1))
    assert d["richtung"] == "aus"
    d = vorgaenge.aendern(conn, a["id"], {"richtung": ""}, grund="leer", heute=date(2026, 9, 1))
    assert d["richtung"] is None                                       # leer löscht die Richtung


def test_q9_richtung_ueber_api(login):
    r = login.post("/api/vorgaenge", json={"titel": "API-Richtung", "richtung": "aus"})
    assert r.status_code == 200 and r.json()["richtung"] == "aus"


# ------------------------------------------------------------------ L-46: Suche indexiert Soll-Zeilen und Begründungen
def test_l46_suche_findet_soll_zeilen_und_begruendungen(conn):
    from app import core, suche
    o, k, mv = stamm(conn)
    from app import suche as suchmod
    suchmod.rebuild(conn)                                       # Soll-Zeilen indexieren (L-46)
    treffer = [x for x in suchmod.suchen(conn, "Miete") if x["typ"] == "sollstellung"]
    assert treffer and treffer[0]["mietverhaeltnis_id"] == mv["id"]
    z = core.zahlung_anlegen(conn, dict(verwendung="Z", betrag="12,34", datum_zahlung="2026-10-01", steuerart="Sofort"))
    core.zahlung_aendern(conn, z["id"], {"notiz": "danach"}, "Liquiditätsprüfung September")
    treffer = [x for x in suche.suchen(conn, "Liquiditätsprüfung") if x["typ"] == "aenderung"]
    assert treffer and "Liquiditätsprüfung" in treffer[0]["titel"] + treffer[0]["auszug"]


# ------------------------------------------------------------------ L-81: Zahlungsfilter über die API
def test_l81_zahlungsfilter_richtung_status_zeitraum(login):
    login.post("/api/zahlungen", json={"verwendung": "F1", "betrag": "100", "datum_zahlung": "2026-11-01", "steuerart": "Sofort"})
    login.post("/api/zahlungen", json={"verwendung": "F2", "betrag": "200", "datum_zahlung": "2025-11-01", "steuerart": "Sofort"})
    login.post("/api/zahlungen", json={"verwendung": "E1", "betrag": "300", "richtung": "Einnahme", "kategorie": "Sonstiges",
                                       "datum_zahlung": "2026-11-02"})
    def verw(params):
        return [z["verwendung"] for z in login.get("/api/zahlungen?" + params).json()]
    assert verw("richtung=Einnahme") == ["E1"]
    assert sorted(verw("bezahlt=ja")) == ["E1", "F1", "F2"]
    assert verw("richtung=Ausgabe&von=2026-01-01") == ["F1"]
    assert verw("richtung=Ausgabe&bis=2025-12-31") == ["F2"]
    assert verw("von=2025-06-01&bis=2026-06-01") == ["F2"]


# ------------------------------------------------------------------ Frontend (statisch, wie test_ui_093)
def test_frontend_dashboard_alle_jahre_und_jahreskarte():
    app = lies("app.js")
    # Q-1: Kacheln aus /uebersicht `alle`, Links ohne Jahr
    # 0.14.9 (A-206): Kachel 1 = Saldo des laufenden Jahres, Link auf die Auswertungen des Jahres
    assert 'const saldoJahr = u.werte.einnahmen_alle_cent - u.werte.gesamt_cent;' in app
    assert 'zahlenZelle("Saldo", euro(saldoJahr), "in diesem Jahr", saldoJahr < 0 ? "open" : "bezahlt", saldoJahr < 0, "#/auswertungen?jahr=" + u.jahr)' in app
    assert 'zahlenZelle("Unbezahlt", euro(alle.offen_cent), zaehlText(offen.length, "offener Posten", "offene Posten"), "open", alle.offen_cent > 0, "#/buchungen?status=offen&jahr=alle")' in app
    # Q-2: untere Karte nur aktuelles Jahr — Einnahmen/Ausgaben/Saldo, keine Grafik
    assert '`Im Jahr ${u.jahr}`' in app and '"Saldo"' in app
    dashboard = app.split("async function viewDashboard()")[1].split("async function ")[0]
    assert "chart" not in dashboard.lower()                     # Q-2: keine Grafik
    # L-03: Singular/Plural-Zähler
    assert 'const zaehlText = (n, singular, plural)' in app


def test_frontend_buchungsliste_filter_und_kacheln():
    app = lies("app.js")
    # L-31: Anzeige-Aliasse „unbezahlt“/„beglichen“ werden auf die kanonischen Werte abgebildet
    assert 'const STATUS_ALIAS = { unbezahlt: "offen", beglichen: "bezahlt" };' in app
    # Q-12/L-88: Zeitraum verdrängt den Jahr-Filter; Sören 26.12.2026: Jahr als Mehrfachauswahl
    assert 'const jahrSet = new Set(zeitraum ? [] : (jahrRoh === null ? [String(state.jahr || u.jahr)] : jahrTeile));' in app
    assert 'go({ jahr: j.length ? j.join(",") : "alle", von: "", bis: "" });' in app
    # L-30: Kacheln rechnen clientseitig aus der gefilterten Liste
    assert 'const kBezahlt = zGefiltert.filter((x) => x.richtung === "Ausgabe" && x.bezahlt === "ja" && keinStorno(x));' in app
    assert 'const kachelLink = (status) => "#/buchungen?" + filterUrl(new URLSearchParams(), { status });' in app
    # L-29: Monatsvorgänge bleiben außer beim Status-Filter sichtbar
    assert 'if (!statusSet.size || statusSet.has("offen") || statusSet.has("zu_bestaetigen")) {' in app


def test_frontend_einnahmeformular_von_statt_quelle():
    p2 = lies("p2.js")
    # L-06/Q-3: „von“ geht in empfaenger, quelle bleibt Import
    assert 'fld("von (wer gezahlt hat)", eemp)' in p2
    assert "quelle: eq.value" not in p2
    assert "empfaenger: eemp.value" in p2
    # L-58: eigene Vorlagen für Einnahmen + Vorbelegung aus der letzten Einnahme
    assert 'vs.verwendungen.filter((v) => vs.vorlagen[v] && vs.vorlagen[v].richtung === "Einnahme")' in p2
    assert "vs.letzte_einnahme) euebernehmen(" in p2
    # L-07: Datei-Auswahl sammelt
    assert "puffer = [...puffer, ...(el.files || [])];" in p2


def test_frontend_detailseiten_aktionen_und_historie():
    app, p2, p6 = lies("app.js"), lies("p2.js"), lies("p6.js")
    # L-09/L-10: Historie klappbar, zerstörende Aktionen oben rechts
    assert "function historieBlock(eintraege) {" in app and "Historie (${eintraege.length})" in app
    assert 'details.historie > summary' in lies("style.css")
    assert "aktionen.replaceChildren(" in app and 'const aktionen = h("div", { class: "row aktionen" });' in p2
    # Q-9/L-47: Richtung im Ticket-Anlegen
    assert 'const richtung = h("select", {}, opts([["", "– keine –"], ["ein", "ein"], ["aus", "aus"]], ""));' in p2
    assert 'fld("Richtung", bricht)' in p2
    # L-52: „als erledigt markieren“
    assert '"als erledigt markieren"' in p2
    # L-33: Monatsvorgangs-Zeile im Buchungszeilen-Layout
    assert 'h("span", { class: "booking-amount" }, h("strong", {}, x.betrag), h("small", {}, "offen"))' in p6
    # L-70: WEG-Stammdaten bearbeitbar
    assert 'await api("/wege/" + id, { method: "PUT"' in p6


def test_frontend_q5_statusbegriffe_in_soll_ist():
    p4 = lies("p4.js")
    assert 'const sollStatusText = (z) => z.status === "bezahlt" ? "Beglichen" : z.status === "teilbezahlt" ? "Unbezahlt (teilweise bezahlt)" : "Unbezahlt";' in p4
    assert '"Beglichen"' in p4 and '"Zu bestätigen"' in lies("p6.js")


def test_frontend_theme_und_marke():
    app, css = lies("app.js"), lies("style.css")
    # L-18/L-19: Gold-Punkt + feste Submarke an allen drei Marken
    assert app.count('h("span", { class: "punkt" }, ".")') == 4   # 0.14.12: +1 im Submarken-Helfer
    assert '"Meine Immobilien"' not in app and 'SUBMARKE = ["einfach", "vermieten"]' in app
    # L-20: Ziel-Theme-Icons
    assert "tIcon-sonne" in app and "tIcon-mond" in app
    assert 'html[data-theme="dark"] .tIcon-mond { display: none; }' in css
    # L-16: Icons feste Größe + flex:none
    assert ".tIcon svg { width: 18px; height: 18px; flex: 0 0 18px; }" in css
