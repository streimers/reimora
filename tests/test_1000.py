"""1.0.0 — Version, Changelog-Kopf, SW-Cache v50 (1.0.3: auf 1.0.3 / v52 fortgeschrieben)."""
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reimora"


def test_version_1000():
    from app import config
    assert config.VERSION == "1.0.10"
    assert 'version: "1.0.10"' in (APP / "config.yaml").read_text(encoding="utf-8")


def test_sw_cache_v50():
    sw = (APP / "static" / "sw.js").read_text(encoding="utf-8")
    assert 'const SHELL = "reimora-shell-v60";' in sw


def test_changelog_kopf():
    text = (APP / "CHANGELOG.md").read_text(encoding="utf-8")
    assert text.startswith("# Changelog\n\n## 1.0.10")
    assert "## 1.0.0" in text and "## 0.15.0" in text
