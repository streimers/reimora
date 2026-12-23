"""Pfade, Konstanten, Passwort-Quelle. Alles per Env überschreibbar (Tests)."""
import json
import os
from pathlib import Path

VERSION = "0.4.0"

SESSION_DAYS = 90            # gleitend (KONZEPT: Zugangsschutz, Sören 20.12.)
LOGIN_MAX_FAILS = 5          # je IP und Minute
LOGIN_WINDOW_S = 60
MAX_UPLOAD_BYTES = 25 * 1024 * 1024      # Anhänge (Ticket-Einträge, Beleg); Limit noch offen, Vorschlag 20 MB
MAX_DUMP_BYTES = 200 * 1024 * 1024        # hochgeladener Dump zum Einspielen
MIN_PASSWORD_LEN = 8
KREDIT_SUMME_CENT = 45_500_000   # Darlehenssumme (Cent); per Einstellung änderbar
OPTIONS_JSON = Path(os.environ.get("REIMORA_OPTIONS_JSON", "/data/options.json"))


def data_dir() -> Path:
    return Path(os.environ.get("REIMORA_DATA_DIR", "/share/reimora"))


def db_path() -> Path:
    return data_dir() / "Datenbank" / "reimora.sqlite"


def anhaenge_dir() -> Path:
    """Kopien der Ticket-Anhänge und Belege (Drive bleibt das Dokumentenhirn, KONZEPT 22.12.)."""
    return data_dir() / "Anhaenge"


def exporte_dir() -> Path:
    return data_dir() / "Exporte"


def backup_dir() -> Path:
    return data_dir() / "Backup"


def geheim_dir() -> Path:
    """Lauf-Status (kein Geheimnis im Repo/DB/Dump); Verzeichnis nur für den Eigentümer."""
    return data_dir() / ".geheim"


def ensure_dirs() -> None:
    for p in (db_path().parent, anhaenge_dir(), exporte_dir(), backup_dir()):
        p.mkdir(parents=True, exist_ok=True)
    g = geheim_dir()
    g.mkdir(parents=True, exist_ok=True)
    os.chmod(g, 0o700)


def access_password() -> str:
    """Env-Override (Tests) vor /data/options.json (Add-on)."""
    pw = os.environ.get("REIMORA_ACCESS_PASSWORD")
    if pw is not None:
        return pw
    try:
        return str(json.loads(OPTIONS_JSON.read_text()).get("access_password", "") or "")
    except (OSError, ValueError):
        return ""


def _option(name: str, default):
    """Env-Override (Tests: REIMORA_OPT_<NAME>) vor /data/options.json."""
    env = os.environ.get("REIMORA_OPT_" + name.upper())
    if env is not None:
        return env
    try:
        v = json.loads(OPTIONS_JSON.read_text()).get(name, default)
    except (OSError, ValueError):
        return default
    return default if v is None else v


def _bool_option(name: str, default: bool) -> bool:
    v = _option(name, default)
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "ja", "yes", "on")
    return bool(v)


def mcp_token() -> str:
    return str(_option("mcp_token", "") or "")


def dump_aktiv() -> bool:
    return _bool_option("dump_aktiv", True)


def export_aktiv() -> bool:
    return _bool_option("export_aktiv", True)


def ha_webhook_url() -> str:
    return str(_option("ha_webhook_url", "") or "").strip()


# Datumslogik immer in Europe/Berlin (Red Team 21.12.: „heute“ darf nicht an der Container-Zeitzone hängen)
from datetime import date as _date, datetime as _dt
from zoneinfo import ZoneInfo
TZ = ZoneInfo("Europe/Berlin")


def jetzt():
    return _dt.now(TZ)


def heute():
    return jetzt().date()
