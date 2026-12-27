"""0.9.1 (UI): keine nativen Browser-Abfragen mehr, Inline-Bestätigung vorhanden, Neu-Einstieg der Daten-Listen. Statisch, kein Browser."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"
SKRIPTE = ("app.js", "p2.js", "p3.js", "p4.js", "p5.js")


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_keine_nativen_confirm_prompt_alert():
    for name in SKRIPTE:
        assert not re.search(r"(?<![\w.])(confirm|prompt|alert)\s*\(", lies(name)), f"{name}: natives confirm/prompt/alert"
    assert "frageGrund" not in "".join(lies(n) for n in SKRIPTE)


def test_bestaetigen_im_panel_stil_und_an_den_stellen_benutzt():
    app = lies("app.js")
    assert "function bestaetigen(" in app and "neu-panel bestaetigung" in app
    nutzung = {n: len(re.findall(r"bestaetigen\(", lies(n))) for n in SKRIPTE}
    assert nutzung["app.js"] >= 4 and nutzung["p2.js"] >= 2 and nutzung["p3.js"] >= 1
    assert nutzung["p4.js"] >= 1 and nutzung["p5.js"] >= 1   # 1.0.0 (WP4b): Soll-Zeilen-„ändern“ entfällt → nur noch Personen-entfernen


def test_daten_listen_haben_neu_knopf_und_aufklapper_ohne_plus():
    p4 = lies("p4.js")
    assert 'class: "title-action"' in p4 and "?neu=1" in p4 and 'class: "neu-panel"' in p4 and "Abbrechen" in p4
    assert "<details" not in p4 and '"+ ' not in p4


def test_bestaetigung_css_vorhanden():
    assert ".bestaetigung" in lies("style.css")
