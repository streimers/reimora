"""1.0.6: Nachbesserung 1.0.5 — gestrichelter Rand bei gesperrten Feldern (A-222 Nachtrag),
Buchungsjahr bei Turnusbuchungen gesperrt (A-223, UI + Backend)."""
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"


def _lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- A-222 Nachtrag: Rand

def test_gesperrte_felder_gestrichelt():
    css = _lies("style.css")
    assert ("input:disabled,select:disabled,textarea:disabled { opacity:.55; cursor:not-allowed; "
            "border-style:dashed; }") in css
    # Knöpfe unverändert (kein Randwechsel)
    assert "button:disabled { opacity:.5; cursor:not-allowed; }" in css


def test_design_guide_rand():
    guide = (Path(__file__).resolve().parent.parent.parent / "DESIGN-GUIDE-1.0.0.md").read_text(encoding="utf-8")
    assert "border-style:dashed" in guide
    assert "leichter gestrichelter Rand" in guide
    assert "Buchungsjahr gesperrt" in guide
    assert "kein gestrichelter Rand" not in guide          # alte 1.0.5-Regel ersetzt


# ---------------------------------------------------------------- A-223: Buchungsjahr bei Turnusbuchung

def test_ui_jahr_bei_vorgangsbuchung_gesperrt():
    js = _lies("app.js")
    assert "if (z.vorgangsbuchung) eJahr.disabled = true;" in js
    # doppelte Sicherung: bei Turnusbuchungen wird jahr nie mitgesendet (auch nicht aus Restwert)
    assert "if (eJahr.value && !z.vorgangsbuchung) body.jahr = +eJahr.value;" in js
    # die übrigen Sperren unverändert
    assert "if (z.vorgangsbuchung) { eBez.disabled = true; eDz.disabled = true; eKat.disabled = true; }" in js


def test_backend_jahr_bei_vorgangsbuchung_gesperrt():
    from app import core
    assert "jahr" in core._GESPERRT_BEI_VORGANG
    assert set(core._GESPERRT_BEI_VORGANG) >= {"bezahlt", "datum_zahlung", "kategorie", "jahr"}


PW = "test-passwort-123"


@pytest.fixture
def c(data_dir):
    from fastapi.testclient import TestClient
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as client:
        assert client.post("/api/login", json={"passwort": PW}).status_code == 200
        yield client


def test_jahr_aendern_vorgangsbuchung_abgelehnt_normale_frei(c):
    from app import config
    # Turnusbuchung über Mieteingang bestätigen erzeugen
    o = c.post("/api/objekte", json={"bezeichnung": "Whg 61"}).json()
    k = c.post("/api/kontakte", json={"name": "Probe, Jahr", "rolle": "Mieter"}).json()
    m = c.post("/api/mietverhaeltnisse", json={"objekt_id": o["id"], "mieter": [{"kontakt_id": k["id"]}],
                                              "beginn": "2026-06-01", "grundmiete": "1200"}).json()
    periode = config.heute().strftime("%Y-%m")
    pos = c.get(f"/api/mieteingang/{m['id']}/{periode}").json()["positionen"]
    r = c.post("/api/mieteingang/bestaetigen", json={"mietverhaeltnis_id": m["id"], "periode": periode,
        "datum": config.heute().isoformat(), "grund": "Test",
        "positionen": [{"sollstellung_id": p["id"], "betrag": f"{p['soll_cent'] / 100:.2f}"} for p in pos]})
    assert r.status_code == 200, r.text
    zid = r.json()["id"]
    assert c.get(f"/api/zahlungen/{zid}").json()["vorgangsbuchung"] is True
    # Jahr bleibt gesperrt (wie bezahlt/kategorie/datum_zahlung)
    r2 = c.put(f"/api/zahlungen/{zid}", json={"jahr": 2030, "grund": "Test"})
    assert r2.status_code == 422
    assert "jahr ist bei einer Vorgangsbuchung" in r2.json()["detail"]
    assert c.get(f"/api/zahlungen/{zid}").json()["jahr"] == config.heute().year
    # normale Buchung: Jahr bleibt von Hand setzbar (W4/A-109)
    z = c.post("/api/zahlungen", json={"verwendung": "Reparatur", "betrag": "120,00", "richtung": "Ausgabe",
                                      "datum_rechnung": "2026-05-02", "bezahlt": "nein"}).json()
    r3 = c.put(f"/api/zahlungen/{z['id']}", json={"jahr": 2030, "grund": "bewusst anderes Jahr"})
    assert r3.status_code == 200, r3.text
    assert c.get(f"/api/zahlungen/{z['id']}").json()["jahr"] == 2030
