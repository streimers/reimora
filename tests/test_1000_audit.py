"""1.0.0 WP11: Seiten-Audit außerhalb der Daten-Detailseiten — Restprüfungen über alle Skripte."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"
JS = {f.name: f.read_text(encoding="utf-8") for f in sorted(STATIC.glob("*.js"))}


def test_handwerker_ueberall_entfernt():
    for name, text in JS.items():
        assert "istHandwerker" not in text, name
        assert "?von=handwerker" not in text, name
        assert '"handwerker"' not in text and "'handwerker'" not in text, name
    # Der Hinweis-Kommentar zum Redirect ist erlaubt; aktiver Code nicht
    assert "seite === \"handwerker\"" not in JS["p4.js"]
    assert "Handwerker" not in JS["app.js"]
    # „handwerker" darf in p4.js nur im Kommentar vorkommen, nie im Code
    for zeile in JS["p4.js"].split("\n"):
        assert "handwerker" not in zeile.split("//")[0].lower(), zeile


def test_daten_uebersicht_vier_kacheln():
    app = JS["app.js"]
    zeile = [z for z in app.split("\n") if z.startswith("const DATEN_SEITEN = ")][0]
    assert zeile.count('["') == 4
    for name in ("mietverhaeltnisse", "objekte", "kontakte", "wege"):
        assert f'["{name}"' in zeile
    assert "handwerker" not in zeile


def test_ticket_detail_kontaktlink_ohne_von():
    p2 = JS["p2.js"]
    assert 'h("a", { href: "#/kontakt/" + v.kontakt_id }, v.kontakt)' in p2
    assert "?von=" not in p2 and "handwerker" not in p2


def test_tickets_klappzeile_statt_textlink():
    assert 'class: "text-action"' not in JS["p4.js"] and 'class: "text-action"' not in JS["p5.js"]
    assert 'bearbeitenKlapp("Ticket erfassen", form)' in JS["p5.js"]
    assert 'class: "text-action" }, "Ticket erfassen")' not in JS["p4.js"]


def test_title_action_gleiche_breite():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    regel = [z for z in css.split("\n") if z.startswith(".title-action {")][0]
    assert "min-width:230px;" in regel and "white-space:nowrap;" in regel
    assert ".title-action { display:none; }" in css           # mobil übernimmt der FAB


def test_suche_platzhalter_und_leertext():
    app = JS["app.js"]
    assert "Suchbegriff eingeben — die Treffer erscheinen beim Tippen." in app
    assert 'h("p", { class: "muted pad" }, "Keine.")' in app
    assert "Nichts gefunden." not in app


def test_keine_inline_styles_in_neuen_laufenden_seiten():
    """CSP: style-src 'self' — style-Attribute sind in den Skripten verboten (Muster aus 0.9.3)."""
    for name, text in JS.items():
        assert not re.search(r"""style\s*:\s*["']""", text), name     # style: "…" / style: '…'
        assert not re.search(r"""style\s*=\s*["']""", text), name     # style="…" (HTML-String)
