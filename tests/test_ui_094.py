"""0.9.4 (A9/D-23): Georgia überall raus — Seitentitel (.page-title, .login h1) auf der
System-Sans des body, 700, 34 px, letter-spacing -.02em, keine Webfont. Statisch, kein Browser."""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_kein_georgia_und_keine_webfont():
    css = lies("style.css")
    for wort in ("Georgia", "Times", "@font-face", "font-family"):
        assert wort not in css, wort          # nirgends eine Serif-Familie/Webfont; body-Stack ist sans-serif
    for name in ("app.js", "p2.js", "p3.js", "p4.js", "p5.js", "sw.js", "index.html"):
        assert "Georgia" not in lies(name), name


def test_titel_auf_system_sans():
    css = lies("style.css")
    titel = [z for z in css.splitlines() if z.startswith(".page-title {")][0]
    assert "font-size:34px" in titel and "font-weight:700" in titel and "letter-spacing:-.02em" in titel
    assert "font:" not in titel                    # Familie kommt vom body (System-Sans), kein eigener Stack
    login = [z for z in css.splitlines() if z.startswith(".login h1 {")][0]
    assert "font-size:34px" in login and "font-weight:700" in login and "letter-spacing:-.02em" in login
    assert "font:" not in login
    assert "Serif nur hier" not in css             # Kommentar entfällt
    # body ist die System-Sans, die die Titel erben
    body = [z for z in css.splitlines() if z.startswith("body {")][0]
    assert "-apple-system,BlinkMacSystemFont,\"Segoe UI\",Roboto,sans-serif" in body


def test_version_und_sw_cache():
    from reimora.app import config
    assert config.VERSION == "0.14.13"
    assert 'reimora-shell-v48' in lies("sw.js")
    changelog = (STATIC.parent / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.13.2" in changelog