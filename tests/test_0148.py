"""0.14.8 (A-203 a–h, Sören 26.12.2026): Kleinkram mobil — Touch-Höhen, Kachel 0, AfA-Scroll,
Kontrast, FAB-Landmark, harmonische Filterzeilen, einheitliche Dropdown-Schrift.

Statisch geprüft (Frontend/CSS/Werkzeug, wie die übrigen UI-Tests)."""
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_summary_touch_hoehe():
    css = lies("style.css")
    # a+f: Historie (26 px) und „Erster Zählerstand“ (38 px) in einer Regel
    assert "details>summary { display:flex; align-items:center; gap:8px; list-style:none; min-height:40px; }" in css
    # details.aktion behält seine 44 px
    assert "details.aktion>summary { display:inline-flex; min-height:44px;" in css


def test_bestaetigen_kachel_bei_null_ohne_doppelte_null():
    app = lies("app.js")
    # 0.14.9 (A-207): Detailzeile der Kachel ist fest „Monatsvorgänge“ (kein Zähler, auch bei 0)
    stelle = 'zahlenZelle("Bestätigen", String(monate.length), "Monatsvorgänge", "warn", monate.length > 0, '
    assert app.count(stelle) == 2                     # Dashboard und Buchungen
    assert 'zaehlText(monate.length' not in app
    # Beglichen/Unbezahlt unverändert (eigener Zähltext, keine doppelte Null)
    assert 'zaehlText(offen.length, "offener Posten", "offene Posten")' in app


def test_afa_tabelle_tastaturzugang_und_quickcheck_ausnahme():
    p4 = lies("p4.js")
    assert 'class: "afa-tabelle", tabindex: "0", "aria-label": "AfA-Tabelle, seitlich scrollbar"' in p4
    mc = (REPO / "scripts" / "mobil_check.py").read_text(encoding="utf-8")
    assert 'el.matches("table.afa-tabelle")' in mc
    assert "A-203 b" in mc


def test_kontrast_mut_hell_dunkel():
    css = lies("style.css")
    assert "--mut:#64716d;" in css                    # hell: 4,80:1 auf --paper
    assert "--mut:#687672" not in css
    assert "--mut:#93a29d;" in css                    # dunkel unverändert


def test_fab_im_landmark():
    app = lies("app.js")
    assert 'h("nav", { class: "fab-nav", "aria-label": "Schnellaktion" }, fabEl)' in app
    css = lies("style.css")
    assert ".fab, .fab-nav { display:none; }" in css  # Desktop: kein leeres Landmark
    assert ".fab-nav { display:block; }" in css        # mobil sichtbarer Wrapper (sonst FAB unsichtbar)


def test_filter_flexregeln_festgenagelt():
    css = lies("style.css")
    # mobil: alle acht Felder halbe Breite (calc(50% - 4px)), Desktop: Gewichte + schmale Innenabstände
    assert ".filter-zeile > .filter-kat, .filter-zeile > .filter-steuer, .filter-zeile > .filter-status," in css
    assert "{ flex:1 1 calc(50% - 4px); max-width:none; margin-left:0; }" in css
    for regel in (".filter-zeile > .filter-richtung { flex:1.2 1 0; }",
                  ".filter-zeile > .filter-kat { flex:1.2 1 0; }",
                  ".filter-zeile > .filter-steuer { flex:1.25 1 0; }",
                  ".filter-zeile > .filter-status { flex:0.95 1 0; }",
                  ".filter-zeile > .filter-topf { flex:1.4 1 0; }",
                  ".booking-filters .mselect { padding:0 6px; gap:4px; }"):
        assert regel in css
    assert "body.panel-offen .fab, body.panel-offen .fab-nav { display:none; }" in css


def test_jahr_regler_auswertungen_120px():
    css = lies("style.css")
    assert ".year-picker select { width:120px; }" in css
    assert "* { box-sizing:border-box;" in css
