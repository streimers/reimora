"""1.0.1 (Sören 28.12.2026): Monatsvorgang-Zeilen im Dashboard gleiches Layout wie Buchungszeilen.

Der Betrag (+ „offen“) muss wie in `buchungZeile` in der Hauptzeile (`a.booking-row-main`)
stehen — dort ist er die dritte Rasterspalte (`auto`), also mittig und mit Zeilenabstand zum
Trenner. Außerhalb der Hauptzeile war er ein eigener Flex-Kind der Zeile: am Trenner klebend
und oben ausgerichtet (Sichtbefund mobil, Kreditraten).
"""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def _monatsvorgang():
    p6 = (STATIC / "p6.js").read_text(encoding="utf-8")
    start = p6.index("function monatsvorgangZeile(x)")
    return p6[start:p6.index("\n}", start) + 2]


def _aufruf(text, anfang):
    """Text des Aufrufs ab `anfang` bis zur passenden schließenden Klammer."""
    i = text.index(anfang)
    tiefe = 0
    for pos in range(i, len(text)):
        if text[pos] == "(":
            tiefe += 1
        elif text[pos] == ")":
            tiefe -= 1
            if tiefe == 0:
                return text[i:pos + 1]
    raise AssertionError("Klammer nicht geschlossen: " + anfang)


def test_betrag_in_der_hauptzeile():
    fn = _monatsvorgang()
    assert 'h("span", { class: "booking-amount" }, h("strong", {}, x.betrag), h("small", {}, "offen"))),' in fn
    assert fn.index("booking-amount") < fn.index('class: "again"')


def test_hauptzeile_hat_drei_spalten_wie_buchung():
    haupt = _aufruf(_monatsvorgang(), 'h("a", { class: "booking-row-main"')
    for cls in ('class: "ic"', 'class: "booking-copy"', 'class: "booking-amount"'):
        assert cls in haupt, cls
    # Reihenfolge wie in buchungZeile: Betrag ist die dritte Rasterspalte (nicht vor Copy)
    assert haupt.index('class: "ic"') < haupt.index('class: "booking-copy"') < haupt.index('class: "booking-amount"')
    # die Zeile hat nur diese eine Hauptzeile und danach die Aktionsspalte
    assert "booking-row-main" in haupt and "again" not in haupt


def test_mieteingang_und_weg_nutzen_dieselbe_zeile():
    p6 = (STATIC / "p6.js").read_text(encoding="utf-8")
    assert 'art: "mieteingang"' in p6 and 'art: "weg"' in p6 and 'art: "darlehen"' in p6
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "monatsvorgangZeile(x)" in app


def test_admin_zeitraum_und_knoepfe_buendig():
    """Admin · Betrieb mobil: von/bis in der Filter-Zeile (zwei gleiche Felder), Knopfzeilen ohne
    den 8-px-Zusatzeinzug der .row-Regel — gleiche Kante wie „DB-Abzug wählen“."""
    p3 = (STATIC / "p3.js").read_text(encoding="utf-8")
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert 'class: "booking-filters admin-zeitraum"' in p3
    assert p3.count('class: "row admin-row"') == 3
    assert ".admin-zeitraum .filter-zeile > label.filter-von { margin-left:0; }" in css
    assert ".admin-row { padding-left:0; padding-right:0; }" in css
    assert ":not(.booking-form-row):not(.admin-row)" in css
