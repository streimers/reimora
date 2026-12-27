"""0.14.13 (Sören 27.12.2026, A-213): Favicon im Tab, PWA aktualisiert sich (skipWaiting/
clients.claim + controllerchange + visibilitychange), Herunterziehen zum Neuladen.
Frontend statisch (keine DB, keine Fixtures nötig)."""
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_favicon_png_vor_svg():
    html = lies("index.html")
    assert '<link rel="icon" href="/icon-k2-180.png" type="image/png" sizes="180x180">' in html
    assert '<link rel="icon" href="/icon-k2.svg" type="image/svg+xml" sizes="any">' in html
    assert html.index("icon-k2-180.png") < html.index('type="image/svg+xml"')
    assert '<link rel="apple-touch-icon" href="/icon-k2-180.png">' in html


def test_sw_uebernimmt_sofort():
    sw = lies("sw.js")
    assert 'const SHELL = "reimora-shell-v48";' in sw
    assert ".then(() => self.skipWaiting())" in sw
    assert ".then(() => self.clients.claim())" in sw
    # alter Cache wird weiterhin gelöscht
    assert "ks.filter((k) => k !== SHELL)" in sw


def test_app_laedt_bei_controllerchange_neu():
    app = lies("app.js")
    # erster controllerchange (clients.claim beim ersten Install) wird übersprungen, jeder spätere lädt neu
    assert 'let ersterWechsel = !navigator.serviceWorker.controller;' in app
    assert 'if (ersterWechsel) { ersterWechsel = false; return; }' in app
    assert "    location.reload();\n  });" in app
    assert 'if (document.visibilityState !== "visible") return;' in app
    assert 'navigator.serviceWorker.getRegistration().then((r) => r && r.update())' in app


def test_herunterziehen_geste():
    app = lies("app.js")
    assert "function herunterziehen()" in app
    assert 'window.matchMedia("(display-mode: standalone)")' in app
    assert "navigator.standalone === true" in app
    assert "const SCHWELLE = 80, MAX = 110;" in app
    assert "if (e.cancelable) e.preventDefault();" in app
    assert "if (dy <= 0 || window.scrollY > 0) { zurueck(); return; }" in app
    assert 'text.textContent = zug >= SCHWELLE ? "Loslassen zum Aktualisieren" : "Ziehen zum Aktualisieren";' in app
    assert 'text.textContent = "Aktualisiere …";' in app
    assert "herunterziehen();\nstart();" in app
    # CSP: keine Inline-Styles in der Geste
    assert "zeiger.style" not in app and ".style.transform" not in app
    # im Browser-Tab kein eigener Handler
    css = lies("style.css")
    assert "html.pwa, html.pwa body { overscroll-behavior-y: contain; }" in css
    assert ".ptr { position:fixed;" in css
    assert ".ptr.bereit span { color:var(--accent-ink); border-color:var(--accent); }" in css


def test_cache_control_fuer_statische_dateien():
    main = (REPO / "reimora" / "app" / "main.py").read_text(encoding="utf-8")
    assert 'resp.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"' in main
    assert 'request.url.path in ("/sw.js", "/")' not in main


def test_version_und_cache():
    from reimora.app import config
    assert config.VERSION == "0.14.13"
    assert 'reimora-shell-v48' in lies("sw.js")
