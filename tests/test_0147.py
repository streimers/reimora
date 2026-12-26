"""0.14.7 (Sören 26.12.2026): Farben für Safari (color-scheme) + PWA-Kopf unter der Statusleiste.

Statisch geprüft wie test_0146 (kein DOM-Test-Setup, Sichtprüfung Sören am iPhone):
- `index.html` deklariert `color-scheme: light dark`, `style.css` setzt es je Theme. Ohne die
  Deklaration dunkelt Safari (Adaptive Dark Mode) die helle Variante im Tab automatisch ab,
  das PWA bleibt hell.
- `.mHead` hat oben `env(safe-area-inset-top)`: im PWA (black-translucent + viewport-fit=cover)
  beginnt die Seite hinter der Statusleiste, der Kopf deckt sie jetzt mit ab.
"""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reimora"
STATIC = APP / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_color_scheme_meta_und_css():
    html = lies("index.html")
    assert '<meta name="color-scheme" content="light dark">' in html
    css = lies("style.css")
    assert ":root {\n  color-scheme:light;" in css
    assert 'html[data-theme="dark"] {\n  color-scheme:dark;' in css


def test_mhead_safe_area_top():
    css = lies("style.css")
    assert "padding:calc(14px + env(safe-area-inset-top)) 16px 14px;" in css
    assert "margin:-18px -16px 20px;" in css
