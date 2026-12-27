"""0.14.12 (Sören 27.12.2026, A-212): Submarke „einfach. vermieten." statt „Meine Immobilien"
— Kleinbuchstaben, beide Punkte in Logo-Gold, eine Quelle (Helfer submarke()).
Frontend statisch (keine DB, keine Fixtures nötig)."""
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_submarke_helfer_und_goldpunkte():
    app = lies("app.js")
    assert 'const SUBMARKE = ["einfach", "vermieten"];' in app
    assert 'function submarke(tag = "small", attrs = {})' in app
    # Der Helfer setzt zwischen die Wörter ein Leerzeichen und hinter jedes einen Goldpunkt
    assert 'SUBMARKE.flatMap((wort, i) => [i ? " " : null, wort, h("span", { class: "punkt" }, ".")])' in app
    assert '"Meine Immobilien"' not in app
    assert 'h("small", {}, "einfach' not in app   # Text steht nicht als Literal im Markup


def test_submarke_an_allen_drei_stellen():
    app = lies("app.js")
    # Login-Kopf
    assert 'h("strong", {}, "Reimora", h("span", { class: "punkt" }, ".")), submarke())' in app
    # Desktop-Sidebar (.obj)
    assert 'const objekt = submarke("div", { class: "obj" });' in app
    # mobiler Kopf
    assert 'h("b", {}, "Reimora", h("span", { class: "punkt" }, ".")), submarke())' in app
    assert app.count("submarke(") == 4   # Definition + drei Aufrufe


def test_submarke_kleinschreibung_und_groesse():
    css = lies("style.css")
    # keine Versalien/Sperrung mehr an den drei Submarken-Regeln
    assert ".login-brand small { color:var(--sidebar-muted); font-size:12px; font-weight:600; letter-spacing:0; white-space:nowrap; }" in css
    assert ".brand small,.obj { color:var(--sidebar-muted); font-size:12px; letter-spacing:0; font-weight:600; white-space:nowrap; }" in css
    assert ".mKopf-brand small { color: var(--sidebar-muted); font-size: 10px; font-weight: 600; letter-spacing: 0; white-space: nowrap; }" in css
    for regel in (".login-brand small", ".brand small,.obj", ".mKopf-brand small"):
        zeile = next(z for z in css.splitlines() if z.startswith(regel))
        assert "text-transform" not in zeile
    # Goldpunkt wie im Schriftzug „Reimora."
    assert ".punkt { color: var(--accent); }" in css


def test_version_und_cache():
    from reimora.app import config
    assert config.VERSION == "0.14.12"
    assert 'reimora-shell-v47' in lies("sw.js")
