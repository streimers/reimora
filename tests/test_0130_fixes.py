"""0.13.0-Fixes (Luna-Pro-Review, AENDERUNGEN-FUER-GLM-0.13.0.md, Punkte 1–6):
1. „alle Jahre“ darf keine API-URLs mit jahr=alle erzeugen (Frontend, statisch geprüft).
2. Zeitraumfilter von/bis: Werte aus den Parametern, nicht aus der Closure; von/bis gehen an die API.
3. wertelisten.neu für alle Listen (steuerrelevant-Default statt NOT-NULL-IntegrityError).
4. HTTP-Routen /wertelisten POST/PUT reichen steuerrelevant durch.
5./6. sind Frontend-Logik in p2.js (statisch geprüft in test_ui_*-Stil)."""
from pathlib import Path

from fastapi.testclient import TestClient

from app import wertelisten as wl

PW = "test-passwort-123"
STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- Fix 1: „alle Jahre“
def test_fix1_alle_jahre_ohne_jahr_parameter():
    """jahr=alle darf nicht mehr in /zahlungen?jahr=… oder /auswertung/… landen (beides war 422)."""
    app = lies("app.js")
    buchungen = app.split("async function viewBuchungen(")[1].split("// ---------------------------------------------------------------")[0]
    assert "jahr=${jahr}`" not in buchungen and '"/auswertung/" + jahr)' not in buchungen
    # statt dessen: ohne jahr-Parameter laden, Auswertung mit dem Fokus-Jahr
    assert 'if (jahr !== "alle") zq.set("jahr", jahr);' in buchungen
    assert 'api("/auswertung/" + jahrZahlen)' in buchungen
    assert 'const jahrZahlen = jahr === "alle" ? String(state.jahr || u.jahr) : jahr;' in buchungen


# ---------------------------------------------------------------- Fix 2: von/bis
def test_fix2_zeitraumfilter_wirklich_in_der_url_und_anfrage():
    app = lies("app.js")
    # filterUrl nimmt von/bis aus den Parametern — sonst überschreibt die Closure jede Änderung
    assert 'const v = "von" in p ? p.von : fVon, b = "bis" in p ? p.bis : fBis;' in app
    # von/bis gehen an die API (die seit 0.13.0 filtert), nicht nur in die URL
    assert 'if (fVon) zq.set("von", fVon);' in app and 'if (fBis) zq.set("bis", fBis);' in app
    # Leeren des Datums landet als leerer Wert in p und verschwindet aus der URL
    assert 'go({ von: e.target.value, bis: fBis })' in app and 'go({ von: fVon, bis: e.target.value })' in app


# ---------------------------------------------------------------- Fix 3: werteliste anlegen
def test_fix3_werteliste_neu_fuer_alle_listen(conn):
    """Vor dem Fix: INSERT mit steuerrelevant=NULL gegen NOT NULL → IntegrityError, falsch als
    „gibt es schon“ gemeldet; Anlegen in jeder Liste außer zahlung_kategorie war kaputt."""
    for liste in ("kontakt_rolle", "vorgang_kategorie", "eintrag_art", "vertrag_art", "zaehler_einheit"):
        e = wl.neu(conn, liste, "Testeintrag Fix 3")
        assert e["liste"] == liste and e["steuerrelevant"] == 1
    # Buchungskategorie: ohne Vorgabe steuerrelevant (Default 1), mit 0 übernommen
    z = wl.neu(conn, "zahlung_kategorie", "Testkategorie Fix 3", gilt_fuer="beide")
    assert z["steuerrelevant"] == 1
    z0 = wl.neu(conn, "zahlung_kategorie", "Testkategorie Fix 3b", gilt_fuer="beide", steuerrelevant=0)
    assert z0["steuerrelevant"] == 0
    # echte Dublette meldet weiterhin den Duplicate-Text (nicht der NOT-NULL-Fehler)
    import pytest
    from app.core import Fehler
    with pytest.raises(Fehler, match="gibt es"):
        wl.neu(conn, "kontakt_rolle", "Testeintrag Fix 3")


# ---------------------------------------------------------------- Fix 4: HTTP-Routen
def test_fix4_http_routen_reichen_steuerrelevant_durch(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as c:
        assert c.post("/api/login", json={"passwort": PW}).status_code == 200
        # anlegen mit Flag 0 über die Route (vor dem Fix kam 1 zurück, das Flag fiel weg)
        r = c.post("/api/wertelisten", json={"liste": "zahlung_kategorie", "text": "Fix4-Kategorie",
                                             "gilt_fuer": "einnahme", "steuerrelevant": 0})
        assert r.status_code == 200, r.text
        e = r.json()
        assert e["steuerrelevant"] == 0 and e["gilt_fuer"] == "einnahme"
        # umschalten über PUT (Admin-Checkbox)
        r = c.put(f"/api/wertelisten/{e['id']}", json={"text": "Fix4-Kategorie", "steuerrelevant": 1})
        assert r.status_code == 200 and r.json()["steuerrelevant"] == 1
        eintraege = c.get("/api/wertelisten").json()["zahlung_kategorie"]
        assert next(x for x in eintraege if x["text"] == "Fix4-Kategorie")["steuerrelevant"] == 1


# ---------------------------------------------------------------- Fix 5 + 6 (Frontend, statisch)
def test_fix5_kontaktfilter_ohne_nur_wenn_allein():
    p2 = lies("p2.js")
    # „ohne Kontakt“ + IDs von Hand parsen — filterWerte() mit leerer Erlaubt-Liste verwirft alles
    assert 'const kontaktFilter = new Set((q.get("kontakt") || "").split(",").map((s) => s.trim()).filter(Boolean));' in p2
    assert 'const nurOhne = ohne && kontaktFilter.size === 1;' in p2
    assert '${nurOhne ? "kontakt_id=0" : ""}' in p2


def test_fix6_ausgabe_hat_eigenes_notizfeld():
    p2 = lies("p2.js")
    assert 'const an = h("input", { placeholder: "optional" })' in p2
    assert "an.value = x.notiz" in p2 and "notiz: an.value" in p2
    assert 'fld("Notiz", an, "voll")' in p2
    # „Vorlage leeren“ leert das Ausgabe-Notizfeld, nicht das Einnahme-Feld
    assert 'rnr.value = ""; an.value = "";' in p2 and "en2.value = \"\"; kat.value" not in p2
