"""1.0.0 WP6 (Teil 1): Handwerker-Seite entfernt — String-Tests auf app.js, p4.js,
scripts/validierung.py. Teil 2 (WP7): WEG-Backend (Verwaltung/IBAN/BIC, Empfänger,
Einheiten/Ereignisse pflegbar, Export-Roundtrip) und UI-Strings p6.js."""
import re
from pathlib import Path

import pytest

ADDON = Path(__file__).resolve().parent.parent
STATIC = ADDON / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- app.js: DATEN_SEITEN
def test_app_js_handwerker_nicht_in_daten_seiten():
    quelltext = lies("app.js").split("const DATEN_SEITEN =")[1].splitlines()[0]
    assert '["handwerker"' not in quelltext


def test_app_js_daten_seiten_genau_vier_eintraege():
    quelltext = lies("app.js").split("const DATEN_SEITEN =")[1].splitlines()[0]
    ids = re.findall(r'\["([a-z]+)"', quelltext)
    assert ids == ["mietverhaeltnisse", "objekte", "kontakte", "wege"]


# ---------------------------------------------------------------- p4.js
def test_p4_kein_handwerker_in_daten_maps():
    quelltext = lies("p4.js")
    for name in ("const DATEN_TITEL", "const DATEN_UNTERZEILE", "const NEU_TEXT"):
        zeile = quelltext.split(name)[1].splitlines()[0]
        assert "handwerker" not in zeile, name


def test_p4_kein_von_handwerker():
    assert "?von=handwerker" not in lies("p4.js")


def test_p4_kein_nur_handwerker():
    assert "nurHandwerker" not in lies("p4.js")


def test_p4_kein_ist_handwerker():
    assert "istHandwerker" not in lies("p4.js")


def test_p4_view_daten_redirect_kontakte():
    quelltext = lies("p4.js").split("async function viewDaten(seite)")[1].split("const box")[0]
    assert 'location.replace("#/daten/kontakte")' in quelltext


def test_p4_view_kontakt_zurueck_kontakte():
    quelltext = lies("p4.js").split("async function viewKontakt(id)")[1].split("// ------")[0]
    assert '"← Kontakte"' in quelltext


def test_p4_mehrfachfeld_alle_rollen_bleibt():
    assert 'mehrfachFeld("alle Rollen"' in lies("p4.js")


# ---------------------------------------------------------------- validierung.py
def test_validierung_handwerker_redirect_kontakte():
    quelltext = (ADDON / "scripts" / "validierung.py").read_text(encoding="utf-8")
    assert '("daten-handwerker", "#/daten/handwerker", "Kontakte")' in quelltext


# ================================================================ 1.0.0 WP7 (Teil 2): WEG
PW = "test-passwort-123"


@pytest.fixture
def client(data_dir):
    from fastapi.testclient import TestClient
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as c:
        yield c


@pytest.fixture
def c(client):
    assert client.post("/api/login", json={"passwort": PW}).status_code == 200
    return client


def _weg_body(bezeichnung, **extra):
    body = {"bezeichnung": bezeichnung, "beginn": "2026-01-01",
            "einheiten": [{"bezeichnung": "Wohnung Nr. 20", "nummer": "20", "anteil_tsd": "62",
                           "hausgeld": "299,00", "ruecklage": "37,18"}]}
    body.update(extra)
    return body


def test_wp7_weg_anlegen_mit_verwaltung_name_iban_bic(c):
    r = c.post("/api/wege", json=_weg_body("WEG Neue Verwaltung", verwaltung_name="Neue Verwaltung GmbH",
                                           iban="DE28600501017009629571", bic="SOLADEST600"))
    assert r.status_code == 200, r.text
    w = r.json()
    kid = w["verwaltung_kontakt_id"]
    assert kid
    assert w["iban"] == "DE28600501017009629571" and w["bic"] == "SOLADEST600"
    k = c.get(f"/api/kontakte/{kid}").json()
    assert k["name"] == "Neue Verwaltung GmbH" and k["rolle"] == "Verwalter"
    # gleicher Name beim zweiten WEG nutzt denselben Kontakt (finden statt anlegen)
    w2 = c.post("/api/wege", json=_weg_body("WEG Zwei", verwaltung_name="Neue Verwaltung GmbH")).json()
    assert w2["verwaltung_kontakt_id"] == kid
    # Liste liefert den Verwaltungsnamen (statt kontoinhaber im Suchtext)
    liste = {x["bezeichnung"]: x for x in c.get("/api/wege").json()}
    assert liste["WEG Neue Verwaltung"]["verwaltung"] == "Neue Verwaltung GmbH"


def test_wp7_weg_leerer_verwaltungsname_ohne_verwaltung(c):
    w = c.post("/api/wege", json=_weg_body("WEG Ohne", verwaltung_name="")).json()
    assert w["verwaltung_kontakt_id"] is None
    assert {x["bezeichnung"]: x for x in c.get("/api/wege").json()}["WEG Ohne"]["verwaltung"] is None


def test_wp7_weg_empfaenger_ist_bezeichnung(c):
    from app import config
    w = c.post("/api/wege", json=_weg_body("WEG Musterweg 1", kontoinhaber="Bestandskonto")).json()
    periode = config.heute().strftime("%Y-%m")
    soll = c.get(f"/api/wege/{w['id']}/soll/{periode}").json()["einheiten"]
    r = c.post("/api/wege/zahlung", json={"weg_id": w["id"], "periode": periode, "datum": config.heute().isoformat(),
        "einheiten": [{"einheit_id": soll[0]["weg_einheit_id"], "hausgeld": "299,00", "ruecklage": "37,18"}]})
    assert r.status_code == 200, r.text
    hg = [b for b in r.json()["buchungen"] if b["art"] == "Hausgeld"][0]
    z = c.get(f"/api/zahlungen/{hg['id']}").json()
    assert z["empfaenger"] == "WEG Musterweg 1"          # nicht mehr Verwalter/Kontoinhaber


def test_wp7_weg_einheit_aendern_und_loeschen(c):
    w = c.post("/api/wege", json=_weg_body("WEG Einheiten", einheiten=[
        {"bezeichnung": "Wohnung Nr. 20", "hausgeld": "299,00", "ruecklage": "37,18"},
        {"bezeichnung": "Tiefgarage Nr. 44", "hausgeld": "38,00", "ruecklage": "4,73"}])).json()
    eid = w["einheiten"][0]["id"]
    r = c.put(f"/api/wege/einheiten/{eid}", json={"bezeichnung": "Wohnung Nr. 21", "nummer": "21",
                                                 "anteil_tsd": "63", "hausgeld": "310,00", "ruecklage": "40,00",
                                                 "grund": "Test"})
    assert r.status_code == 200, r.text
    e = [x for x in r.json()["einheiten"] if x["id"] == eid][0]
    assert e["bezeichnung"] == "Wohnung Nr. 21" and e["hausgeld"] == "310,00" and e["ruecklage"] == "40,00"
    r2 = c.request("DELETE", f"/api/wege/einheiten/{eid}", json={"grund": "Test"})
    assert r2.status_code == 200, r2.text
    det = c.get(f"/api/wege/{w['id']}").json()
    assert eid not in [x["id"] for x in det["einheiten"]]


def test_wp7_ereignis_aendern_und_loeschen(c):
    w = c.post("/api/wege", json=_weg_body("WEG Chronik")).json()
    ev = c.post("/api/ereignisse", json={"weg_id": w["id"], "art": "Jahresversammlung", "datum": "2026-03-01",
                                         "titel": "Erstversammlung", "notiz": "alt"}).json()
    r = c.put(f"/api/ereignisse/{ev['id']}", json={"datum": "2026-03-02", "titel": "Verschoben",
                                                   "notiz": "neu", "grund": "Test"})
    assert r.status_code == 200, r.text
    assert r.json()["datum"] == "2026-03-02" and r.json()["titel"] == "Verschoben" and r.json()["notiz"] == "neu"
    assert r.json()["art"] == "Jahresversammlung"
    d = c.request("DELETE", f"/api/ereignisse/{ev['id']}", json={"grund": "Test"})
    assert d.status_code == 200, d.text
    det = c.get(f"/api/wege/{w['id']}").json()
    assert ev["id"] not in [x["id"] for x in det["ereignisse"]]


def test_wp7_vollexport_reimport_kontoinhaber_bleibt(conn, tmp_path):
    from app import db, exporter, importer, weg
    from openpyxl import load_workbook
    w = weg.neu(conn, {"bezeichnung": "WEG Bestand", "beginn": "2026-01-01", "kontoinhaber": "Bestandskonto",
                       "einheiten": [{"bezeichnung": "Whg 20", "hausgeld": "100,00", "ruecklage": "10,00"}]})
    ziel = tmp_path / "ex"
    v = exporter.vollexport(conn, ziel_dir=ziel)
    ws = load_workbook(ziel / v["datei"])["WEG"]
    kopf = [x.value for x in ws[1]]
    zeile = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[1] == "WEG Bestand"][0]
    assert zeile[kopf.index("Kontoinhaber")] == "Bestandskonto"     # Export führt den Bestandswert weiter
    c2 = db.connect(tmp_path / "zweite.sqlite")
    try:
        db.migrate(c2)
        r = importer.excel_importieren(c2, ziel / v["datei"])       # Import läuft sauber durch
        assert r["neu"] == 0 and r["uebersprungen"] == 0
    finally:
        c2.close()
    assert weg.detail(conn, w["id"])["kontoinhaber"] == "Bestandskonto"   # am WEG weiterhin gesetzt


# ---------------------------------------------------------------- WP7: UI-Strings p6.js
def test_wp7_p6_kein_offene_weg_zahlungen_block():
    p6 = lies("p6.js")
    assert "Offene WEG-Zahlungen" not in p6
    assert "Keine offenen Monate." not in p6


def test_wp7_p6_kein_kontoinhaber_in_der_ansicht():
    p6 = lies("p6.js")
    assert "Kontoinhaber" not in p6
    assert "w.kontoinhaber" not in p6
    assert "kontoinhaber: kto.value" not in p6


def test_wp7_p6_suchtext_nutzt_verwaltung():
    p6 = lies("p6.js")
    suchtext = p6.split("filterListe(wege, zeile, (w) =>")[1].splitlines()[0]
    assert "w.verwaltung" in suchtext and "w.kontoinhaber" not in suchtext


def test_wp7_p6_struktur_ansicht():
    p6 = lies("p6.js")
    assert 'verlaufBlock("weg", id)' in p6
    assert 'bearbeitenKlapp("Einheit hinzufügen"' in p6
    assert "einheitBearbeiten" in p6 and "ereignisBearbeiten" in p6


def test_wp7_p6_verwaltungs_select_mit_neuem_kontakt():
    p6 = lies("p6.js")
    assert '"– kein Verwalter –"' in p6
    assert '" Neuer Kontakt …"' in p6 and '"+"' in p6
    assert "verwaltung_name" in p6 and "verwaltung_kontakt_id" in p6
