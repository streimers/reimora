import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "reimora"))
for extra in ("/config/.hermes/cache/devlibs", "/config/.hermes/mietwohnung/pylibs"):
    if Path(extra).is_dir() and extra not in sys.path:
        sys.path.append(extra)

FIXTURE = Path(os.environ.get(
    "REIMORA_FIXTURE_XLSX",
    "/config/.hermes/mietwohnung/cache/Ausgaben-Wohnung-Uebersicht.20261220.xlsx"))

os.environ.setdefault("REIMORA_ACCESS_PASSWORD", "test-passwort-123")
os.environ.setdefault("REIMORA_SCHEDULER", "0")          # kein Scheduler in Tests
os.environ.setdefault("REIMORA_OPT_GOOGLE_AKTIV", "false")


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("REIMORA_DATA_DIR", str(tmp_path / "reimora"))
    monkeypatch.setenv("REIMORA_ACCESS_PASSWORD", "test-passwort-123")
    from app import config
    config.ensure_dirs()
    return tmp_path / "reimora"


@pytest.fixture
def conn(data_dir):
    from app import db
    c = db.connect()
    db.migrate(c)
    yield c
    c.close()


@pytest.fixture
def fixture_xlsx(tmp_path):
    if not FIXTURE.exists():
        pytest.skip(f"Excel-Fixture fehlt: {FIXTURE}")
    p = tmp_path / "kopie.xlsx"
    p.write_bytes(FIXTURE.read_bytes())      # Original bleibt unberührt (read-only Kopie)
    return p
