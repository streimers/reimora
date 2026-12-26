"""0.14.1 (A-142): Einnahmen-Aufschlüsselung zeigt nur Beträge — keine Zeilenzahl (statische JS-Prüfung).

Hintergrund: die Zeilen Küche/Stellplatz/Nebenkosten/Miete/Sonstiges hängten „(N Zeilen)“ an, was bei
0 Zeilen irritierte und in keinem anderen Auswertungsblock vorkommt. `anzahl_zeilen` bleibt in der API.
"""
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_einnahmen_aufschluesselung_ohne_zeilenzahl():
    app = lies("app.js")
    block = app.split("`Einnahmen ${jahr}`")[1].split("const abschnitte")[0]
    assert "anzahl_zeilen" not in block                       # keine Zeilenzahl in der Anzeige
    assert 'h("dd", {}, euro(a[key].betrag_cent))' in block   # nur der Betrag
    assert "einnahmen_alle_aufschl" in app                    # Block selbst bleibt (Q-6)
    assert 'h("dt", {}, "Einnahmen gesamt")' in block          # feste Zeilen bleiben
    for label in ("Küche", "Stellplatz", "Nebenkosten", "Miete", "Sonstiges"):
        assert f'"{label}"' in block


def test_api_feld_anzahl_zeilen_bleibt():
    quelle = (Path(__file__).resolve().parents[1] / "reimora" / "app" / "auswertung.py").read_text(encoding="utf-8")
    assert "anzahl_zeilen" in quelle   # API unverändert: einnahmen_alle_aufschl liefert weiter anzahl_zeilen
