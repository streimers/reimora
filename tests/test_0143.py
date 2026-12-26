"""0.14.3 (Sören 26.12.2026): Buchungsfilter von/bis sind mit 1.1.–31.12. des gefilterten Jahres
vorbelegt (Anzeige), ohne den Filter zu ändern; erst eine Datumseingabe setzt den Zeitraum.

Statische Prüfung (Frontend, wie die übrigen UI-Tests)."""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_datumsfelder_mit_jahresbereich_vorbelegt():
    app = lies("app.js")
    b = app.split("async function viewBuchungen(")[1]
    # echte URL-Parameter getrennt von der Vorbelegung
    assert 'const fVonRoh = q.get("von") || "", fBisRoh = q.get("bis") || "";' in b
    assert 'const zeitraum = !!(fVonRoh || fBisRoh);' in b
    # Vorbelegung: 1.1. des ersten bis 31.12. des letzten gefilterten Jahres; „alle Jahre“ = leer
    assert "const jahreSort = [...jahrSet].sort();" in b
    assert "const fVon = fVonRoh || (jahreSort.length ? `${jahreSort[0]}-01-01` : \"\");" in b
    assert "const fBis = fBisRoh || (jahreSort.length ? `${jahreSort[jahreSort.length - 1]}-12-31` : \"\");" in b
    # Filter-URL und API nur mit echten Parametern — die Vorbelegung ändert die Liste nicht
    assert 'const v = "von" in p ? p.von : fVonRoh, b = "bis" in p ? p.bis : fBisRoh;' in b
    assert 'if (fVonRoh) zq.set("von", fVonRoh);' in b and 'if (fBisRoh) zq.set("bis", fBisRoh);' in b
    # Eingabefelder tragen die Vorbelegung; onchange schreibt sie weiter mit
    assert 'value: fVon' in b and 'value: fBis' in b
    assert 'go({ von: e.target.value, bis: fBis, jahr: "alle" })' in b
    assert 'go({ von: fVon, bis: e.target.value, jahr: "alle" })' in b


def test_theme_pill_icons_nicht_gestaucht():
    css = lies("style.css")
    # 0.14.3 (Sören 26.12.): 14px-Gap der Label-Span nicht auf die Pill anwenden, Pill/Kreise/SVG feste Größe
    assert ".themeSwitch>span:not(.themePill) { display:flex; align-items:center; gap:14px; }" in css
    assert ".themeSwitch>span { display:flex; align-items:center; gap:14px; }" not in css
    assert ".themePill { width:58px; height:30px; flex:0 0 58px;" in css
    assert ".themePill i { width:22px; height:22px; flex:0 0 22px;" in css
    assert ".themePill i svg { width:15px; height:15px; flex:0 0 15px; }" in css
