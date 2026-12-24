"""0.9.2 (UI): Buchung erfassen klappt als Panel auf (kein Dialog), Unterseiten in der Seitenleiste eingerückt. Statisch, kein Browser."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_buchung_panel_statt_dialog():
    app = lies("app.js")
    assert "dialog-backdrop" not in app
    assert "dialog-backdrop" not in lies("style.css")
    assert "aria-modal" not in app
    assert "inert" not in app.split("function viewBuchungen")[1].split("function buchungZeile")[0]
    # Einstiege auf ?neu=1
    assert app.count('href: "#/buchungen?neu=1"') >= 2          # FAB + Titel-Aktion (Dashboard/Buchungen)
    assert "#/buchungen/neu" not in app
    assert "#/buchungen?neu=1&wiederholen=" in app
    # Panel und Kopf
    assert 'const panel = panelOffen ? h("section", { class: "neu-panel" }) : null;' in app
    p2 = lies("p2.js")
    kopf = p2.split("async function viewBuchungNeu")[1].split("const inhalt")[0]
    assert 'class: "listHead"' in kopf and "Abbrechen" in kopf and "close-panel" not in kopf
    assert "Neue Buchung" in kopf


def test_unterseiten_eingerueckt_und_kleiner():
    css = lies("style.css")
    sub = css.split(".sub {")[1].split(".sideFoot")[0]
    assert "padding-left" in sub and ".sub a" in sub and "font-size:14px" in sub
    assert "width:19px" in sub
