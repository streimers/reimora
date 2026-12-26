"""U-41 (Sören 26.12.2026): Dashboard-„Zu erledigen“ nutzt die Buchungszeilen statt schlichter Links.

Monatsvorgänge: monatsvorgangZeile (Tag „Zu bestätigen“, Betrag, Knopf „Bestätigen“) — wie in der
Buchungsliste. Offene Buchungen: buchungZeile mit Aktionsknopf „Als bezahlt“; der Ablauf ist
derselbe wie im Buchungsdetail (alsBezahltMarkieren: Dialog mit Zahlungsdatum, PUT bezahlt=ja).
Statisch geprüft (Frontend/CSS, wie die übrigen UI-Tests)."""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_dashboard_todos_sind_buchungszeilen():
    app = lies("app.js")
    d = app.split("async function viewDashboard()")[1].split("// ---------------------------------------------------------------- Auswertungen")[0]
    # Monatsvorgang und offene Buchung als echte Zeilen, nicht mehr als was/unter-Link
    assert "zeile: () => monatsvorgangZeile(x)" in d
    assert 'zeile: () => buchungZeile(x, "bezahlen", todosMsg, () => viewDashboard())' in d
    assert 'h("div", { class: "liste" }, todos.map((t) => t.zeile()))' in d
    assert "t.was" not in d
    # 0.14.6: alle offenen Buchungen, Sortierschlüssel Fälligkeit/Periode, max. 3 sichtbar, Aufklapper
    assert 'const todoDatum = (x) => String(x.faellig || x.periode || "9999-12-31");' in d
    assert ".sort((a, b) => String(todoDatum(a)).localeCompare(String(todoDatum(b))));" in d
    assert "const TODOS_SICHTBAR = 3;" in d and "let todosOffen = false;" in d
    assert 'offen.filter((x) => x.faellig).map' not in d          # alle offenen Buchungen, auch ohne Fälligkeit
    assert "aria-expanded" in d and "weniger anzeigen" in d and "alle anzeigen (" in d
    assert "hatOffeneBuchungen" not in d and "alle Auswertungen" not in d   # 0.14.6: Links entfallen


def test_als_bezahlt_gemeinsam_fuer_detail_und_dashboard():
    app = lies("app.js")
    assert "async function alsBezahltMarkieren(z, msg, danach) {" in app
    assert 'eingabe: { label: "Zahlungsdatum", type: "date", value: lokalHeute() }, grund: true, ok: "Als bezahlt markieren" });' in app
    assert 'json: { bezahlt: "ja", datum_zahlung: b.wert, grund: b.grund } });' in app
    # Detail nutzt dieselbe Funktion (kein zweiter Inline-Dialog mehr)
    assert 'onclick: () => alsBezahltMarkieren(z, msg, () => viewBuchung(id))' in app
    assert app.count('bestaetigen("Als bezahlt markieren?"') == 1
    # Zeile: Standard bleibt „neu aus Buchung“, bei aktion=„bezahlen“ der Knopf „Als bezahlt“
    assert 'function buchungZeile(z, aktion = "neu", msg = null, danach = null) {' in app
    assert 'aktion === "bezahlen"' in app
    assert 'h("span", {}, "Als bezahlt")' in app
    css = lies("style.css")
    assert "button.again { background:transparent; color:var(--accent-ink); border:0; border-left:1px solid var(--line-2); border-radius:0; }" in css


def test_monatsvorgang_traegt_periode_fuer_die_sortierung():
    p6 = lies("p6.js")
    assert "betrag: euro(m.offen_cent), ueberfaellig: m.ueberfaellig, periode: m.periode });" in p6
    assert "betrag: euro(w.offen_cent), ueberfaellig: w.periode < lokalHeute().slice(0, 7), periode: w.periode });" in p6
