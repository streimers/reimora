"""0.14.11 (Sören 27.12.2026, A-211): Bezahldatum vorn in der Kleinzeile der Buchungsliste,
mobil umgebrochen statt abgeschnitten, Euro-Beträge bündig mit Pfeil-Spalte.
Frontend statisch (keine DB, keine Fixtures nötig)."""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def mobiler_block(css, stelle):
    """Gibt den Inhalt des @media(max-width:880px)-Blocks zurück, in dem `stelle` steht."""
    start = css.rfind("@media(max-width:880px) {", 0, stelle)
    assert start != -1, "keine Mobil-Regel gefunden"
    tiefe, pos = 0, start + len("@media(max-width:880px) {") - 1
    for i in range(pos, len(css)):
        if css[i] == "{":
            tiefe += 1
        elif css[i] == "}":
            tiefe -= 1
            if tiefe == 0:
                return css[pos + 1:i]
    raise AssertionError("Block nicht geschlossen")


# ------------------------------------------------------------------ A-211 a (Buchungsliste)
def test_kleinzeile_datum_zuerst():
    app = lies("app.js")
    zeile = [z for z in app.splitlines() if "const metadata = [" in z]
    assert len(zeile) == 1
    z = zeile[0]
    assert "[fmtD(z.datum_zahlung || z.datum_rechnung), z.kategorie, z.empfaenger]" in z
    # Bezahldatum vor Rechnungsdatum (Ersatzwert), Datum vor Kategorie und Empfänger
    assert z.index("datum_zahlung") < z.index("datum_rechnung") < z.index("z.kategorie") < z.index("z.empfaenger")
    assert ".filter(Boolean).join(\" · \")" in z


def test_kleinzeile_bricht_mobil_um():
    css = lies("style.css")
    # Desktop bleibt einzeilig mit Ellipse
    assert ".booking-copy>small { max-width:100%; overflow:hidden; color:var(--mut); font-size:12px; text-overflow:ellipsis; white-space:nowrap; }" in css
    # Mobil: Umbruch, keine Ellipse (Sören 27.12.2026: Datum und Empfänger beide vollständig)
    regel = ".booking-copy>small { font-size:12px; white-space:normal; overflow-wrap:anywhere; line-height:1.35; text-overflow:clip; }"
    assert regel in css
    block = mobiler_block(css, css.index(regel))
    assert regel in block
    assert ".booking-copy>small { font-size:12px; }" not in css


# ------------------------------------------------------------------ A-211 b (Euro bündig)
def test_euro_buendig_mit_pfeil_gutter():
    css = lies("style.css")
    dd = [z for z in css.splitlines() if z.startswith(".year-values dd {")][0]
    assert "position:relative" in dd
    assert "padding-right:36px" in dd
    # dt bleibt ohne den Gutter
    dt = [z for z in css.splitlines() if z.startswith(".year-values dt,")][0]
    assert "padding:11px 16px" in dt and "36px" not in dt
    assert ".year-values dt { color:var(--mut); overflow-wrap:anywhere; }" in css
    # Pfeil absolut, 16 px Rand + 14 px Pfeil + 6 px Abstand = 36 px Gutter
    m = re.search(r"\.zahl-link svg \{ position: absolute; right: (\d+)px; top: 50%; transform: translateY\(-50%\); width: (\d+)px; height: (\d+)px; color: var\(--accent\); \}", css)
    assert m, "Pfeil-Regel fehlt"
    right, width, height = map(int, m.groups())
    assert right == 16 and width == 14 and height == 14
    assert right + width < 36 and 36 - (right + width) == 6
    # Link ist kein inline-flex mehr, kein gap
    assert ".year-values dd a.zahl-link { color: inherit; }" in css
    assert "display: inline-flex" not in [z for z in css.splitlines() if "zahl-link" in z][0]
