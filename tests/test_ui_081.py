"""Fixpaket 0.8.1 (UI): statische Prüfungen gegen CSP-Fallen und Auslieferungsfehler. Kein Browser nötig."""
import re
from pathlib import Path

from app import config

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_index_hat_kein_inline_skript_und_laedt_theme_synchron():
    html = lies("index.html")
    # CSP: script-src 'self' blockiert Inline-Skripte -> Theme-Boot muss eine Datei sein, synchron im <head>
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), "Inline-<script> wird von der CSP geblockt"
    kopf = html.split("</head>")[0]
    m = re.search(r'<script src="/theme\.js"></script>', kopf)
    assert m and "defer" not in m.group(0) and "async" not in m.group(0)
    assert kopf.index("/theme.js") < kopf.index("/style.css")
    assert "reimora-theme" in lies("theme.js") and "prefers-color-scheme" in lies("theme.js")


def test_keine_inline_styles_in_den_skripten():
    # style-src 'self' blockiert style-Attribute; Optik gehoert in style.css
    for name in ("app.js", "p2.js", "p3.js", "p4.js", "p5.js"):
        assert not re.search(r"\bstyle\s*:\s*[\"']", lies(name)), f"Inline-Style in {name}"
        assert ".style." not in lies(name) and "cssText" not in lies(name)
    assert "style=" not in lies("index.html")


def test_kein_plus_in_knoepfen():
    for name in ("app.js", "p2.js", "p3.js", "p4.js", "p5.js"):
        t = lies(name)
        n = t.count('icon("plus")')
        assert n == (1 if name == "app.js" else 0), f"{name}: Plus-Icon nur im FAB erlaubt"
        assert not re.search(r'(?:,|\()\s*"\+\s*[A-ZÄÖÜ]', t), f"{name}: Plus im Buttontext"


def test_service_worker_cache_hochgezaehlt_und_theme_im_shell():
    sw = lies("sw.js")
    assert 'reimora-shell-v47' in sw and '"/theme.js"' in sw and '"/wasserzeichen.svg"' in sw


def test_version_konsistent():
    cfg = (STATIC.parent / "config.yaml").read_text(encoding="utf-8")
    assert f'version: "{config.VERSION}"' in cfg
    assert config.VERSION == "0.14.12"
    assert f"## {config.VERSION}" in (STATIC.parent / "CHANGELOG.md").read_text(encoding="utf-8")


def test_selects_mit_eigenem_pfeil_nur_in_css():
    css = lies("style.css")
    assert re.search(r"select\s*\{[^}]*appearance:none", css)
    assert "data:image/svg+xml" in css
    # Georgia nur fuer h1 (Seitentitel/Login), nie fuer h2 oder Zahlen
    for zeile in css.splitlines():
        if "Georgia" in zeile:
            assert zeile.lstrip().startswith((".page-title", ".login h1")), zeile


def test_statusfilter_und_navigation_im_code():
    app = lies("app.js")
    for wert in ("offen", "bezahlt", "storno"):
        assert f"{wert}:" in app
    assert "status=offen" in app
    assert 'aria-current": aktuell(id) ? "page" : null' in app          # Tabbar mobil auch auf Daten-Unterseiten
    assert "initiale(NUTZER)" in app


def test_nachbesserung_race_storage_datei_knopf_wasserzeichen():
    # Live-Suche: nr++ schon beim Input, sonst zeigt eine laufende Anfrage veraltete Treffer
    assert "clearTimeout(timer); nr++;" in lies("app.js") and "clearTimeout(timer); nr++;" in lies("p2.js")
    # sessionStorage nie ungeschuetzt (gesperrter Speicher darf das Schliessen nicht verhindern)
    app = lies("app.js")
    for m in re.finditer(r"sessionStorage\.", app):
        assert "try {" in app[max(0, m.start() - 160):m.start()], "sessionStorage ohne try"
    # Datei-Knopf ist ein echter Button (Tastatur)
    assert 'h("button", { type: "button", class: "datei-knopf"' in lies("p2.js")
    css = lies("style.css")
    assert "body::before" in css and "pointer-events:none" in css and "wasserzeichen.svg" in css
    assert (STATIC / "wasserzeichen.svg").is_file()
