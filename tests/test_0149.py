"""0.14.9 (Sören 26.12.2026): Mini-Paket — Beleg-Puffer (A-137), Export-Vorbelegung (A-126),
Dashboard-Kachel „Saldo“ (A-206); „Monatsvorgang“ statt „Turnus“ (A-207) — 1.0.7 (A-224) wieder auf „Turnus“ umgestellt, der Test prüft jetzt die Turnus-Seite.

Statisch geprüft (Frontend, wie die übrigen UI-Tests)."""
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_beleg_puffer_wird_geleert():
    p2 = lies("p2.js")
    assert 'el.dateiLeeren = () => { puffer = []; el.value = ""; sync(); };' in p2
    # beide Formulare rufen dateiLeeren auf, nicht mehr value="" + change
    assert "wegTopf.checked = false; beleg.dateiLeeren();" in p2
    assert 'evorlagenSelect.value = ""; ebeleg.dateiLeeren();' in p2
    assert 'beleg.dispatchEvent(new Event("change"))' not in p2
    assert 'ebeleg.dispatchEvent(new Event("change"))' not in p2


def test_export_von_bis_vorbelegt():
    p3 = lies("p3.js")
    assert "const jahrJetzt = new Date().getFullYear();" in p3
    assert 'value: `${jahrJetzt}-01-01`' in p3 and 'value: `${jahrJetzt}-12-31`' in p3
    # mobiles Logo ist ein Link aufs Dashboard (seit 0.13.1 L-17)
    app = lies("app.js")
    assert 'h("a", { class: "mKopf-brand", href: "#/dashboard", "aria-label": "Reimora Startseite" }' in app


def test_dashboard_saldo_kachel():
    app = lies("app.js")
    dash = app.split("async function viewDashboard()")[1].split("async function ")[0]
    assert 'const saldoJahr = u.werte.einnahmen_alle_cent - u.werte.gesamt_cent;' in dash
    assert 'zahlenZelle("Saldo", euro(saldoJahr), "in diesem Jahr", saldoJahr < 0 ? "open" : "bezahlt", saldoJahr < 0, "#/auswertungen?jahr=" + u.jahr)' in dash
    # „Beglichen über alle Jahre“ ist als Kachel weg (Buchungs-Kachel bleibt)
    assert '"über alle Jahre bezahlt"' not in dash
    # untere Jahres-Karte unverändert
    assert '`Im Jahr ${u.jahr}`' in dash
    # Kacheln 2+3 bleiben
    assert 'zahlenZelle("Unbezahlt", euro(alle.offen_cent)' in dash
    assert 'zahlenZelle("Bestätigen", String(monate.length), "Turnus"' in dash


def test_monatsvorgang_statt_turnus():
    app = lies("app.js")
    assert app.count('zaehlText(monate.length') == 0
    # Kacheln Dashboard + Buchungen: feste Detailzeile ohne Zähler
    assert app.count('zahlenZelle("Bestätigen", String(monate.length), "Turnus", "warn", monate.length > 0, ') == 2
    # Listen-Tag: 1.0.7 (A-224) zurück auf „Turnus“, „Monatsvorgang“ ist raus
    assert 'h("span", { class: "tag blau" }, "Turnus")' in app
    assert '"Monatsvorgang"' not in app
    # Hinweistext im Buchungsdetail: 1.0.5 (A-220/A-222) kurz und allgemein
    assert "Einige Felder gesperrt — für Änderungen den Eintrag stornieren und neu bestätigen." in app
