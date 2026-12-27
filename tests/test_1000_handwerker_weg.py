"""1.0.0 WP6 (Teil 1): Handwerker-Seite entfernt — String-Tests auf app.js, p4.js,
scripts/validierung.py. Teil 2 (Mobil-Checks) ergänzt WP7."""
import re
from pathlib import Path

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
