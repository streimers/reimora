#!/bin/sh
# Startet Reimora. Das Passwort liest die App selbst aus /data/options.json (nicht über die Umgebung).
set -eu
cd /opt/reimora

if ! python - <<'PY'
import json, sys
try:
    pw = json.load(open("/data/options.json")).get("access_password", "") or ""
except Exception:
    pw = ""
sys.exit(0 if len(pw) >= 8 else 1)
PY
then
  echo "FEHLER: Add-on-Option 'access_password' fehlt oder ist kürzer als 8 Zeichen." >&2
  echo "Bitte unter Einstellungen → Add-ons → Reimora → Konfiguration setzen und neu starten." >&2
  exit 1
fi

mkdir -p /share/reimora/Datenbank /share/reimora/Dokumente /share/reimora/Eingang /share/reimora/Fotos /share/reimora/Exporte /share/reimora/Backup
mkdir -p /share/reimora/.geheim && chmod 700 /share/reimora/.geheim
echo "Reimora startet auf Port 9130 …"
exec python -m uvicorn app.main:app --host 0.0.0.0 --port 9130 --no-proxy-headers --no-server-header --log-level info
