"""0.10.4 — Fixes aus dem Diff-Review A-110: Mieteingang Haken-weg-Schutz (N1), „gezahlt“ = Monatssumme
und Buchung = Differenz (N2), Jahresabrechnung am WEG (N3); statische Prüfungen für die JS-Fixes
N4 (Buchungssuche-Wrapper), N5 (zeigeEreignis), N6 (ab.required), N7 (Mieteingang-Link folgt Monat)."""
from pathlib import Path

import pytest

PW = "test-passwort-123"
STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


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


def _mv(c):
    o = c.post("/api/objekte", json={"bezeichnung": "Whg 20"}).json()
    k = c.post("/api/kontakte", json={"name": "Krüger, Pascal", "rolle": "Mieter"}).json()
    return c.post("/api/mietverhaeltnisse", json={"objekt_id": o["id"], "mieter": [{"kontakt_id": k["id"]}],
                                                  "beginn": "2026-06-01", "grundmiete": "1200", "stellplatz": "50",
                                                  "kueche": "75", "nebenkosten_vz": "180"}).json()


def _positionen(c, mv_id, periode):
    return {p["art"]: p for p in c.get(f"/api/mieteingang/{mv_id}/{periode}").json()["positionen"]}


def _bestaetigen(c, mv, periode, positionen, datum=None):
    from app import config
    return c.post("/api/mieteingang/bestaetigen", json={"mietverhaeltnis_id": mv["id"], "periode": periode,
        "datum": datum or config.heute().isoformat(), "positionen": positionen})


# ---------------------------------------------------------------- N1: Haken weg nur auf unberührten Zeilen
def test_n1_haken_weg_nach_teilzahlung_abgelehnt(c):
    from app import config
    mv = _mv(c)
    periode = config.heute().strftime("%Y-%m")
    pos = _positionen(c, mv["id"], periode)
    r = _bestaetigen(c, mv, periode, [{"sollstellung_id": pos["Miete"]["id"], "betrag": "400,00"}])
    assert r.status_code == 200, r.text
    r2 = _bestaetigen(c, mv, periode, [{"sollstellung_id": pos["Miete"]["id"], "haken": False, "grund": "schuldet nicht"}])
    assert r2.status_code == 422
    assert "bereits gezahlt" in r2.json()["detail"]
    # unberührte Zeile bleibt erlaubt
    r3 = _bestaetigen(c, mv, periode, [{"sollstellung_id": pos["Stellplatz"]["id"], "haken": False, "grund": "entfällt"},
                                       {"sollstellung_id": pos["Nebenkosten"]["id"], "betrag": "180,00"}])
    assert r3.status_code == 200, r3.text
    assert _positionen(c, mv["id"], periode)["Stellplatz"]["soll_cent"] == 0
    # Soll 0 ist bereits 0 → Haken weg abgelehnt
    r4 = _bestaetigen(c, mv, periode, [{"sollstellung_id": pos["Stellplatz"]["id"], "haken": False, "grund": "nochmal"}])
    assert r4.status_code == 422 and "bereits 0" in r4.json()["detail"]


# ---------------------------------------------------------------- N2: „gezahlt“ = Monatssumme, Buchung = Differenz
def test_n2_akzeptiert_bei_teilzahlung_bucht_differenz(c):
    from app import config
    mv = _mv(c)
    periode = config.heute().strftime("%Y-%m")
    pos = _positionen(c, mv["id"], periode)
    sid = pos["Miete"]["id"]
    assert _bestaetigen(c, mv, periode, [{"sollstellung_id": sid, "betrag": "400,00"}]).status_code == 200
    r = _bestaetigen(c, mv, periode, [{"sollstellung_id": sid, "betrag": "600,00", "akzeptiert": 1, "grund": "Minderung"}])
    assert r.status_code == 200, r.text
    z = r.json()
    assert z["betrag_cent"] == -20000                      # 600 − bereits 400 = 200 gebucht
    det = c.get(f"/api/zahlungen/{z['id']}").json()
    assert [x["betrag_cent"] for x in det["zuordnungen"]] == [20000]
    p = _positionen(c, mv["id"], periode)["Miete"]
    assert p["soll_cent"] == 60000 and p["manuell"] == 1 and p["rest_cent"] == 0 and p["ist_cent"] == 60000


def test_n2_teilzahlung_ohne_akzeptiert_bucht_differenz(c):
    from app import config
    mv = _mv(c)
    periode = config.heute().strftime("%Y-%m")
    sid = _positionen(c, mv["id"], periode)["Miete"]["id"]
    assert _bestaetigen(c, mv, periode, [{"sollstellung_id": sid, "betrag": "400,00"}]).status_code == 200
    r = _bestaetigen(c, mv, periode, [{"sollstellung_id": sid, "betrag": "600,00"}])
    assert r.status_code == 200, r.text
    assert r.json()["betrag_cent"] == -20000
    p = _positionen(c, mv["id"], periode)["Miete"]
    assert p["soll_cent"] == 120000 and p["ist_cent"] == 60000 and p["rest_cent"] == 60000
    # gezahlt kleiner als bereits zugeordnet → Fehler
    r2 = _bestaetigen(c, mv, periode, [{"sollstellung_id": sid, "betrag": "300,00"}])
    assert r2.status_code == 422 and "kleiner als bereits zugeordnet" in r2.json()["detail"]
    # gezahlt über Soll ohne akzeptiert → Fehler
    r3 = _bestaetigen(c, mv, periode, [{"sollstellung_id": sid, "betrag": "1300,00"}])
    assert r3.status_code == 422 and "übersteigt das Soll" in r3.json()["detail"]


# ---------------------------------------------------------------- N3: Jahresabrechnung am WEG
def test_n3_jahresabrechnung_am_weg(c):
    w = c.post("/api/wege", json={"bezeichnung": "WEG Musterweg 1", "beginn": "2026-01-01",
                                  "einheiten": [{"bezeichnung": "Wohnung Nr. 20", "hausgeld": "299,00", "ruecklage": "37,18"}]}).json()
    r = c.post("/api/ereignisse", json={"weg_id": w["id"], "art": "Jahresabrechnung", "datum": "2026-06-30",
                                        "jahr": 2025, "betrag_cent": -12345, "notiz": "WEG-Abrechnung 2025"})
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["art"] == "Jahresabrechnung" and e["weg_id"] == w["id"] and e["betrag_cent"] == -12345
    # jahr bleibt Pflicht
    r2 = c.post("/api/ereignisse", json={"weg_id": w["id"], "art": "Jahresabrechnung", "datum": "2026-06-30"})
    assert r2.status_code == 422
    # am Objekt weiter abgelehnt
    o = c.post("/api/objekte", json={"bezeichnung": "Whg 21"}).json()
    r3 = c.post("/api/ereignisse", json={"objekt_id": o["id"], "art": "Jahresabrechnung", "datum": "2026-06-30", "jahr": 2025})
    assert r3.status_code == 422 and "Mietverhältnis oder an den WEG" in r3.json()["detail"]
    # ohne Mietverhältnis keine Anpassung
    r4 = c.post("/api/ereignisse", json={"weg_id": w["id"], "art": "Jahresabrechnung", "datum": "2026-06-30", "jahr": 2025,
                                         "anpassung": {"ab_monat": "2026-07", "grundmiete": "1300", "grund": "x"}})
    assert r4.status_code == 422 and "am Mietverhältnis" in r4.json()["detail"]


# ---------------------------------------------------------------- N4–N7: statische JS-Prüfungen
def test_n4_buchungssuche_nutzt_zahlung_wrapper():
    s = lies("app.js")
    assert "buchungStatus(x.zahlung)]" in s and "x.zahlung.verwendung" in s
    assert "buchungStatus(x)]" not in s


def test_n5_zeigeEreignis_richtig_verdrahtet():
    s = lies("p6.js")
    assert 'addEventListener("change", zeigeEreignis)' in s
    assert "zeigeEreign)" not in s


def test_n6_ab_required_nur_bei_wirtschaftsplan():
    assert 'ab.required = a === "Wirtschaftsplan"' in lies("p6.js")


def test_n7_mieteingang_link_folgt_monat():
    s = lies("p4.js")
    # 1.0.0 (WP4b): Der Link „Mieteingang … bestätigen“ steht nicht mehr im Mietverhältnis-Detail
    assert "#/mieteingang/" not in s
