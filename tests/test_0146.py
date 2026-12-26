"""0.14.6 (Sören 26.12.2026): Kachel-Label „Bestätigen“ + Aufklapper gestylt (Desktop + mobil).

Kleine Korrektur zu 0.14.5, statisch geprüft wie test_0145: Kachel-Label in Dashboard und
Buchungs-Jahresansicht heißt „Bestätigen“ (der Status-Filter weiter „Zu bestätigen“); der
Aufklapper ist ein `button.sek.todos-mehr` mit `.todos-mehr`-Regel (volle Breite, Abstand,
Touch-Höhe 44 px). Kein DOM-Test-Setup — Sichtprüfung Sören am Add-on.
"""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_kachel_label_bestaetigen_statt_zu_bestaetigen():
    app = lies("app.js")
    # beide Kachel-Reihen (Dashboard + Buchungs-Jahresansicht) tragen das kurze Label
    assert app.count('zahlenZelle("Bestätigen"') == 2
    assert 'zahlenZelle("Zu bestätigen"' not in app
    # der Status-Filter heißt weiter „Zu bestätigen“
    assert '["zu_bestaetigen", "Zu bestätigen"]' in app
    # Kachel-Link bleibt das Offen-Filterziel
    assert app.count('"zu_bestaetigen"') >= 3


def test_aufklapper_gestylt():
    app = lies("app.js")
    assert 'class: "sek todos-mehr"' in app
    css = lies("style.css")
    assert ".todos-mehr { width:100%; margin-top:10px; min-height:44px; }" in css


def test_aufklapper_kein_link_und_aria():
    app = lies("app.js")
    assert 'aria-expanded' in app
    assert 'alle anzeigen (${todos.length})' in app
    assert "weniger anzeigen" in app
    assert "alle anzeigen →" not in app
