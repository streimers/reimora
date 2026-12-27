"""0.14.10 (Sören 26.12.2026, A-209): Kachel-Optik mobil (A-208 b–d), Fälligkeitstag zieht
offene Soll-Zeilen nach (A-138), WEG-Stammdaten + Soll-Erzeugung in einer Transaktion (A-114).
Frontend statisch, Backend auf der Temp-DB der Fixtures (echte Daten bleiben unberührt)."""
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "reimora" / "static"
HEUTE = date(2026, 12, 21)


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


# ------------------------------------------------------------------ A-208 b/c/d (Frontend)
def test_kachelzahlen_nowrap_und_stufe_13px():
    css = lies("style.css")
    # 0.14.10 (A-208 b): mobil 15 px, Zahl bricht nie
    assert ".number-cell>strong { font-size:15px; white-space:nowrap; }" in css
    assert "overflow-wrap:anywhere; }\n  .number-cell { align-self:stretch; }" not in css
    # Stufe 13 px nur, wenn die Leiste die Klasse .zahlen-klein bekommt — und nur mobil
    assert '@media (max-width:880px) {\n  .open-numbers.zahlen-klein .number-cell>strong { font-size:13px; }\n}' in css


def test_zahlenklein_misst_nach_render_und_resize():
    app = lies("app.js")
    assert "function zahlenKlein()" in app
    assert 'const mobil = window.matchMedia("(max-width:880px)").matches;' in app
    assert 'leiste.classList.remove("zahlen-klein");' in app
    assert 'el.scrollWidth > el.clientWidth + 1' in app
    assert 'leiste.classList.add("zahlen-klein");' in app
    # Dashboard, Auswertungen, Buchungen — je einmal nach dem Rendern
    assert app.count("requestAnimationFrame(zahlenKlein);") >= 3
    assert 'window.addEventListener("resize", () => requestAnimationFrame(zahlenKlein));' in app


def test_jahreswerte_ohne_fab_versatz():
    css = lies("style.css")
    assert "padding-right:72px" not in css          # 0.14.10 (A-208 c): 72-px-Versatz mobil gestrichen


def test_link_pfeil_in_der_auswertung():
    app = lies("app.js")
    css = lies("style.css")
    # Icon und Markup
    assert 'pfeil: [["path", { d: "m9 6 6 6-6 6" }]]' in app
    assert 'h("a", { href: link, class: "zahl-link" }, betrag + " €", icon("pfeil"))' in app
    # Link-Zahl in Textfarbe, Pfeil gold, kein Unterstrich (0.14.11: Pfeil im festen Gutter, s. test_01411)
    assert ".year-values dd a.zahl-link { color: inherit; }" in css
    assert ".zahl-link svg { position: absolute; right: 16px; top: 50%; transform: translateY(-50%); width: 14px; height: 14px; color: var(--accent); }" in css
    # nur die Auswertungstabelle (viewAuswertungen), nicht die Dashboard-Kacheln
    ausw = app.split("async function viewAuswertungen()")[1].split("async function ")[0]
    assert ausw.count('class: "zahl-link"') == 1
    assert app.count('class: "zahl-link"') == 1


# ------------------------------------------------------------------ A-138 (Backend)
def _mv(conn, beginn="2026-11-01", ende=None, **kw):
    conn.execute("INSERT INTO objekt(bezeichnung) VALUES ('Whg 20')")
    conn.execute("INSERT INTO kontakt(name,rolle_id) VALUES ('Mieter Test',"
                 "(SELECT id FROM werteliste WHERE liste='kontakt_rolle' AND schluessel='mieter'))")
    w = dict(objekt_id=1, mieter_kontakt_id=1, beginn=beginn, ende=ende, grundmiete_cent=120000,
             stellplatz_cent=5000, kueche_cent=7500, nebenkosten_vz_cent=18000, faellig_tag=3)
    w.update(kw)
    cur = conn.execute(f"INSERT INTO mietverhaeltnis({','.join(w)}) VALUES ({','.join('?' * len(w))})", tuple(w.values()))
    return cur.lastrowid


def test_faellig_tag_zieht_offene_sollzeilen_nach(conn):
    from app import core
    mv = _mv(conn)
    core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)          # Nov 2026 … Jan 2027, je 4 Arten
    faellig = lambda: {r[0] for r in conn.execute("SELECT DISTINCT faellig FROM sollstellung").fetchall()}
    assert faellig() == {"2026-11-03", "2026-12-03", "2027-01-03"}
    conn.execute("UPDATE mietverhaeltnis SET faellig_tag=1 WHERE id=?", (mv,))
    r = core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    assert r["angepasst"] == 12                                   # 3 Monate × 4 Arten, nur der Tag ändert sich
    assert faellig() == {"2026-11-01", "2026-12-01", "2027-01-01"}
    # Beträge unverändert
    s = conn.execute("SELECT SUM(soll_cent) FROM sollstellung WHERE periode='2026-12'").fetchone()[0]
    assert s == 150500


def test_faellig_tag_laesst_bezahlte_und_manuelle_zeilen(conn):
    from app import core
    mv = _mv(conn)
    core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    # eine Zeile manuell, Dezember bezahlt (Zuordnung über den normalen Weg)
    conn.execute("UPDATE sollstellung SET manuell=1 WHERE periode='2027-01' AND art='Miete'")
    core.zahlung_anlegen(conn, dict(verwendung="Miete", betrag="1505,00", richtung="Einnahme",
                                    datum_zahlung="2026-12-03", mietverhaeltnis_id=mv), heute=HEUTE)
    conn.execute("UPDATE mietverhaeltnis SET faellig_tag=1 WHERE id=?", (mv,))
    r = core.sollstellungen_erzeugen(conn, mv, heute=HEUTE)
    # 12 Zeilen: 4 Dez (Zuordnung), 1 Jan manuell → 7 angepasst (Nov 4 + Jan 3)
    assert r["angepasst"] == 7
    # ein reiner Fälligkeitswechsel ist keine Betragsabweichung (Luna-Befund 1 zur Diff-Prüfung)
    assert r["abweichung"] == []
    tag = lambda per: {x[0] for x in conn.execute("SELECT DISTINCT faellig FROM sollstellung WHERE periode=?", (per,)).fetchall()}
    assert tag("2026-11") == {"2026-11-01"}
    assert tag("2026-12") == {"2026-12-03"}                       # bezahlt bleibt
    assert "2027-01-03" in tag("2027-01")                         # manuelle Zeile bleibt


# ------------------------------------------------------------------ A-114 (WEG eine Transaktion)
def _weg_body():
    return {"bezeichnung": "WEG Test", "beginn": date.today().replace(day=1).isoformat(),
            "einheiten": [{"bezeichnung": "Whg 20", "hausgeld": "299,00", "ruecklage": "37,18"}]}


def test_weg_neu_legt_soll_zeilen_an_und_aendern_ohne_felder(conn):
    from app import weg
    w = weg.neu(conn, _weg_body())
    assert conn.execute("SELECT COUNT(*) FROM weg_sollstellung").fetchone()[0] >= 1
    # leeres aendern zieht die Soll-Zeilen trotzdem nach (jetzt in derselben Transaktion)
    weg.aendern(conn, w["id"], {})


def test_weg_rollt_stammdaten_zurueck_wenn_soll_erzeugen_scheitert(conn, monkeypatch):
    from app import weg

    def kaputt(*a, **kw):
        raise RuntimeError("soll_erzeugen kaputt")

    monkeypatch.setattr(weg, "soll_erzeugen", kaputt)
    with pytest.raises(RuntimeError):
        weg.neu(conn, _weg_body())
    assert conn.execute("SELECT COUNT(*) FROM weg").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM weg_einheit").fetchone()[0] == 0


def test_weg_aendern_einheit_rollen_gemeinsam_zurueck(conn, monkeypatch):
    from app import weg
    w = weg.neu(conn, _weg_body())
    eid = conn.execute("SELECT id FROM weg_einheit WHERE weg_id=?", (w["id"],)).fetchone()[0]

    def kaputt(*a, **kw):
        raise RuntimeError("soll_erzeugen kaputt")

    monkeypatch.setattr(weg, "soll_erzeugen", kaputt)
    # WEG ändern: Bezeichnung bleibt nach dem Fehler alt
    with pytest.raises(RuntimeError):
        weg.aendern(conn, w["id"], {"bezeichnung": "WEG kaputt"})
    assert conn.execute("SELECT bezeichnung FROM weg WHERE id=?", (w["id"],)).fetchone()[0] == "WEG Test"
    # Einheit neu: keine neue Einheit
    n_vorher = conn.execute("SELECT COUNT(*) FROM weg_einheit").fetchone()[0]
    with pytest.raises(RuntimeError):
        weg.einheit_neu(conn, w["id"], {"bezeichnung": "Whg 99", "hausgeld": "10,00"})
    assert conn.execute("SELECT COUNT(*) FROM weg_einheit").fetchone()[0] == n_vorher
    # Einheit ändern: Hausgeld bleibt alt
    with pytest.raises(RuntimeError):
        weg.einheit_aendern(conn, eid, {"hausgeld": "399,00"})
    assert conn.execute("SELECT hausgeld_cent FROM weg_einheit WHERE id=?", (eid,)).fetchone()[0] == 29900
