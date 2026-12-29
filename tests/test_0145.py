"""0.14.5 (Sören 26.12.2026): Anzeige — Einnahmen positiv, Farben, Dashboard-Liste.

Backend: `betrag` in `_zahlung_dict` ist der absolute Wert (Anzeige ohne Minus, Richtung steht
in `richtung`; auch Storno-Gegenbuchungen); `betrag_cent` (Kostensicht) und Export/Import
unverändert — dafür bleiben Export-/Golden-Tests unangetastet. Frontend statisch geprüft (wie
test_ui_093): replace-Krücken weg, Farb-Klassen je Richtung, Dashboard-Quelle (Kacheln
`jahr=alle`, Aufklapper-Tokens), CSS-Tokens hell/dunkel. Kein DOM-Test-Setup — das Auf-/Zuklappen
und die Farben prüft Sören manuell am Add-on."""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


# ------------------------------------------------------------------ 1: betrag immer positiv
def test_zahlung_dict_betrag_immer_positiv():
    from app import core
    # Einnahme: Kostensicht negativ, Anzeige positiv — betrag_cent bleibt unverändert
    d = core._zahlung_dict({"betrag_cent": -1000, "richtung": "Einnahme"})
    assert d["betrag"] == "10,00" and d["betrag_cent"] == -1000
    # Ausgabe: Kostensicht positiv
    d = core._zahlung_dict({"betrag_cent": 1000, "richtung": "Ausgabe"})
    assert d["betrag"] == "10,00" and d["betrag_cent"] == 1000
    # Storno-Gegenbuchung einer Ausgabe: betrag_cent negativ, Anzeige trotzdem positiv
    d = core._zahlung_dict({"betrag_cent": -1000, "richtung": "Ausgabe"})
    assert d["betrag"] == "10,00" and d["betrag_cent"] == -1000


# ------------------------------------------------------------------ 2: replace-Krücken entfallen
def test_keine_replace_kruecken_mehr():
    for name in ("app.js", "p2.js", "p6.js"):
        src = lies(name)
        assert 'replace("-", "")' not in src, name
        assert 'replace(/^-/, "")' not in src, name


# ------------------------------------------------------------------ 3+6: Farben und Pfeile
def test_buchungsliste_farb_klassen_und_ohne_pfeile():
    app = lies("app.js")
    assert '"booking-amount " + (stornoZeile(z) ? "storno" : z.richtung === "Einnahme" ? "einnahme" : "ausgabe")' in app
    assert "alle offenen Tickets (" not in app    # 1.0.3: Link ersetzt durch Aufklapper „alle anzeigen (N)“
    assert "alle anzeigen (${offen.length})" in app
    css = lies("style.css")
    assert "--einnahme:#1e6b3a; --ausgabe:#a3261a;" in css           # :root (hell)
    assert "--einnahme:#7fc59a; --ausgabe:#f0a08a;" in css           # dark
    assert ".booking-amount.einnahme strong { color:var(--einnahme); }" in css
    assert ".booking-amount.ausgabe strong { color:var(--ausgabe); }" in css
    assert ".booking-amount.storno strong { color:var(--ink); }" in css   # 1.0.7 (A-224): Storno-Zeilen neutral


# ------------------------------------------------------------------ 4+5: Dashboard-Quelle
def test_dashboard_quelle_alle_offenen_und_kacheln():
    app = lies("app.js")
    d = app.split("async function viewDashboard()")[1].split("// ---------------------------------------------------------------- Auswertungen")[0]
    # 0.14.9 (A-206): Kachel 1 = Saldo des Jahres (Auswertungen), Unbezahlt alle Jahre, Bestätigen ohne Jahr
    assert '#/auswertungen?jahr=" + u.jahr' in d
    assert '#/buchungen?status=bezahlt&jahr=alle' not in d
    assert '#/buchungen?status=offen&jahr=alle' in d
    assert '#/buchungen?status=zu_bestaetigen' in d and 'status=zu_bestaetigen&jahr' not in d
    # Aufklapper-Tokens vorhanden, alte Links weg
    for token in ("TODOS_SICHTBAR", "alle anzeigen (", "weniger anzeigen", "aria-expanded", "let todosOffen = false;"):
        assert token in d, token
    assert "alle anzeigen →" not in d and "alle Auswertungen" not in d