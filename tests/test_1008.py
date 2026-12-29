"""1.0.8 (Sören 29.12.2026): Dashboard zeigt nur kritische Tickets (A-227) und konkrete
Leertexte (A-228); ungefilterte Seiten bleiben bei „Keine.“.

Statisch geprüft wie test_1002/test_1002 (kein DOM-Test-Setup).
"""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _ticketblock(app):
    return app.split("function ticketBlock(f) {")[1].split("// ---------------------------------------------------------------- Dashboard")[0]


def test_dashboard_tickets_nur_kritische():
    block = _ticketblock(lies("app.js"))
    # Filter: überfällig, bald fällig oder Status „wartet auf Antwort“
    assert 't.frist_status === "überfällig"' in block
    assert 't.frist_status === "bald fällig"' in block
    assert 't.status === "wartet auf Antwort"' in block
    assert ".filter(" in block
    # Quelle bleiben die vier Frist-Eimer; Aufklapper-Logik unverändert
    for token in ("f.ueberfaellig", "f.bald", "f.spaeter", "f.ohne_frist"):
        assert token in block, token
    assert "SICHTBAR = 3" in block and "offen.length <= SICHTBAR" in block
    assert "alle anzeigen (${offen.length})" in block


def test_dashboard_leertexte_konkret():
    app = lies("app.js")
    assert '"Keine kritischen Tickets."' in _ticketblock(app)
    dash = app.split("async function viewDashboard()")[1].split("// ---------------------------------------------------------------- Auswertungen")[0]
    assert '"Nichts zu erledigen."' in dash
    assert 'h("h2", {}, "Zu erledigen")' in dash
    # „Zu erledigen“ wird nicht mehr komplett ausgeblendet, wenn leer
    assert "todos.length ? [todosMsg, todosListe, todosAufklapp]" in dash


def test_ungefilterte_seiten_bleiben_bei_keine():
    p4 = lies("p4.js")
    assert 'const leerText = () => h("p", { class: "muted" }, "Keine.");' in p4


def test_design_guide_regel():
    guide = (Path(__file__).resolve().parent.parent.parent / "DESIGN-GUIDE-1.0.0.md").read_text(encoding="utf-8")
    assert "Keine kritischen Tickets." in guide and "Nichts zu erledigen." in guide
