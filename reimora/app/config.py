"""Pfade, Konstanten, Passwort-Quelle. Alles per Env überschreibbar (Tests)."""
import json
import os
from pathlib import Path

VERSION = "0.2.1"

SESSION_DAYS = 90            # gleitend (KONZEPT: Zugangsschutz, Sören 20.12.)
LOGIN_MAX_FAILS = 5          # je IP und Minute
LOGIN_WINDOW_S = 60
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MIN_PASSWORD_LEN = 8
KREDIT_SUMME_CENT = 45_500_000   # Darlehenssumme (Cent); per Einstellung änderbar
OPTIONS_JSON = Path(os.environ.get("REIMORA_OPTIONS_JSON", "/data/options.json"))


def data_dir() -> Path:
    return Path(os.environ.get("REIMORA_DATA_DIR", "/share/reimora"))


def db_path() -> Path:
    return data_dir() / "Datenbank" / "reimora.sqlite"


def dokumente_dir() -> Path:
    return data_dir() / "Dokumente"


def eingang_dir() -> Path:
    return data_dir() / "Eingang"


def fotos_dir() -> Path:
    return data_dir() / "Fotos"


def exporte_dir() -> Path:
    return data_dir() / "Exporte"


def ensure_dirs() -> None:
    for p in (db_path().parent, dokumente_dir(), eingang_dir(), fotos_dir(), exporte_dir()):
        p.mkdir(parents=True, exist_ok=True)


def access_password() -> str:
    """Env-Override (Tests) vor /data/options.json (Add-on)."""
    pw = os.environ.get("REIMORA_ACCESS_PASSWORD")
    if pw is not None:
        return pw
    try:
        return str(json.loads(OPTIONS_JSON.read_text()).get("access_password", "") or "")
    except (OSError, ValueError):
        return ""


# Datumslogik immer in Europe/Berlin (Red Team 21.12.: „heute“ darf nicht an der Container-Zeitzone hängen)
from datetime import date as _date, datetime as _dt
from zoneinfo import ZoneInfo
TZ = ZoneInfo("Europe/Berlin")


def jetzt():
    return _dt.now(TZ)


def heute():
    return jetzt().date()
