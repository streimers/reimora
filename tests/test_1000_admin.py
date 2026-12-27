"""1.0.0 WP9 (Sören 27.12.2026): Admin · Betrieb/Einstellungen im Guide-Stil —
keine Karten-Optik (.admin-section entfällt), Exporte/DB-Abzüge klappbar in h3-Größe
(details.historie), weiße Sek-Knöpfe (nur „DB-Abzug einspielen“ bleibt rot),
Hinweise-Block (WP9.4) nur in Admin · Betrieb.

Statisch geprüft (Frontend, wie die übrigen UI-Tests)."""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"

HINWEIS = "Passwort und MCP-Token stehen in den Add-on-Optionen (Home Assistant), nicht in der App."


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _betrieb(p3):
    return p3.split("async function adminBetrieb")[1].split("async function adminEinstellungen")[0]


def test_keine_admin_section_mehr():
    for name in ("p3.js", "style.css"):
        assert "admin-section" not in lies(name), name


def test_hinweise_nur_in_admin_betrieb():
    p3 = lies("p3.js")
    assert 'h("h2", {}, "Hinweise")' in p3
    assert HINWEIS in p3
    # die Zeile aus viewAdmin ist ersatzlos weg
    view = p3.split("async function viewAdmin")[1].split("async function ")[0]
    assert HINWEIS not in view
    assert "Passwort und MCP-Token" not in view
    assert HINWEIS in _betrieb(p3)


def test_betrieb_flaeche():
    p3 = lies("p3.js")
    betrieb = _betrieb(p3)
    assert 'h("h2", {}, "Betrieb")' in betrieb
    assert "Automatisch durch Reimora (Scheduler im Add-on): DB-Abzug täglich 03:00, Export am 1. des Monats 03:00." in betrieb
    assert 'h("div", { class: "liste" }, ["dump", "export"].map(lauf))' in betrieb


def test_exporte_flaeche():
    p3 = lies("p3.js")
    betrieb = _betrieb(p3)
    assert 'h("h2", {}, "Exporte")' in betrieb
    # von/bis im Filter-Stil nebeneinander, Inputs mit filter-datum (width:auto als CSS-Klasse, CSP)
    assert 'fld("von", von, "filter-von")' in betrieb and 'fld("bis", bis, "filter-bis")' in betrieb
    assert 'class: "filter-datum"' in betrieb
    # weiße Sek-Knöpfe für die Exporte
    assert 'const exportKnopf = (pfad, text) => h("button", { class: "sek", onclick:' in betrieb
    # Erklärsatz plus eigene Zeile „Ohne Datum: alles."
    assert 'Vollexport = alle Tabellen lesbar inkl. Verweisliste der Anhänge.")' in betrieb
    assert 'h("p", { class: "muted" }, "Ohne Datum: alles.")' in betrieb
    # vorhandene Exporte klappbar in h3-Größe, sonst leerText()
    assert '`Exporte (${exporte.length})`' in betrieb
    assert 'h("summary", { class: "h3" }, `Exporte (${exporte.length})`)' in betrieb


def test_db_abzug_flaeche():
    p3 = lies("p3.js")
    betrieb = _betrieb(p3)
    assert 'h("h2", {}, "DB-Abzug (Datenbank-Sicherung)")' in betrieb
    # weißer „jetzt"-Knopf, Abzüge klappbar in h3-Größe
    assert 'h("button", { class: "sek", onclick: async () => {\n      try { const r = await api("/admin/dump", { method: "POST" });' in betrieb
    assert 'h("summary", { class: "h3" }, `DB-Abzüge (${dumps.length})`)' in betrieb
    # Einspielen bleibt rot, h3 und Warnung davor
    assert 'h("h3", {}, "DB-Abzug einspielen")' in betrieb
    assert 'h("p", { class: "warnbox" }, "Ersetzt die gesamte Datenbank' in betrieb
    assert 'h("button", { class: "gefahr", onclick:' in betrieb
    assert '}, "DB-Abzug einspielen"))' in betrieb


def test_leertext_an_beiden_klappstellen():
    betrieb = _betrieb(lies("p3.js"))
    assert betrieb.count("leerText()") == 2
    # keine alten Leertexte/zaehlText-Summarys mehr
    p3 = lies("p3.js")
    assert "Noch keine Exporte." not in p3
    assert "Noch keine DB-Abzüge." not in p3
    assert "zaehlText" not in p3
    assert "vorhandender Export" not in p3


def test_einstellungen_flaeche():
    p3 = lies("p3.js")
    assert 'box.append(h("h2", {}, "Auswertungen: angezeigte Werte"), anzeigeBlock,' in p3
    assert 'h("h2", {}, "Wertelisten"), wertelistenBlock(wl, msg, neu));' in p3
    # Anzeige-Gruppen in einer admin-gruppen-Hülle (Entwurf)
    assert 'h("div", { class: "admin-gruppen" }, anzeigeGruppen)' in p3


def test_admin_gruppen_regel():
    css = lies("style.css")
    assert ".admin-gruppen { display:grid; grid-template-columns:repeat(auto-fit,minmax(230px,1fr)); gap:12px 20px; }" in css


def test_wertelisten_h3_ohne_zaehler():
    p3 = lies("p3.js")
    assert 'h("h3", {}, label), hinweis,' in p3          # WP9: nur der Listenname
    assert '"Keine Historie."' not in p3
    assert '"Keine."' in p3