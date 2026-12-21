# Reimora

Mietwohnungsverwaltung als lokales Home-Assistant-OS-Add-on (PWA, nur LAN/Tailscale).
Privates Projekt — Konzept und Bauauftrag siehe `docs/BUILD-P1.md`.

## Struktur

- `repository.yaml` — Add-on-Repository für Home Assistant
- `reimora/` — das Add-on (Dockerfile, config.yaml, run.sh, app/, static/)

## Stand

**0.3.1 (P3a-2):** MCP-Server über `POST /mcp` mit eigenem Token und 21 Lese-/Schreibwerkzeugen,
Migration 004, Dokumente wieder einblenden/echt löschen, OAuth-Redirect-Fix und Ergebnisanzeigen
für Betriebsjobs. Kein P3b-Chat-Fenster. Details und Prüfergebnis: `docs/NOTES-P3a-2.md`.

**0.3.0 (P3a-1):** Fakten aus PDF-Textebene (nur per Knopf, über die Hermes-API, Belegstelle Pflicht, Bestätigung durch den Nutzer),
nächtlicher SQLite-Dump (03:00), Einweg-Spiegel nach Google Drive, Drive-Eingang (03:20), roter Betriebshinweis + optionaler
HA-Webhook. Details/Abweichungen: `docs/NOTES-P3a-1.md`. Geheimnisse (Google-Token, Hermes-Zugang) liegen nur in
`/share/reimora/.geheim/` (nicht in DB/Repo/Spiegel/Dump). Optionen: `access_password`, `mcp_token`, `google_aktiv`,
`spiegel_aktiv`, `dump_aktiv`, `ha_webhook_url`.

P1 (Kern) gebaut: Login, Objekt/Kontakte/Mietverhältnis (API), Buchungen mit Sollstellungen, Abgleich, Storno/Ausblenden,
Dokumente, Suche, Excel-Import/-Export, PWA. Details und Abweichungen: `docs/NOTES-P1.md`.

## Entwicklung

`scripts/test.sh` (pytest; im Hermes-Add-on liegen die Dev-Libs unter `/config/.hermes/cache/devlibs`).
Golden-Tests brauchen die Excel-Kopie (`REIMORA_FIXTURE_XLSX`, nicht im Repo).

## Installation (Sören, einmalig)

1. Home Assistant → Einstellungen → Add-ons → Add-on-Store → ⋮ → Repositories →
   `https://github.com/streimers/reimora` hinzufügen.
2. Add-on „Reimora" installieren, in der Konfiguration `access_password` setzen (Login-Passwort).
3. Starten (Passwort mind. 8 Zeichen, sonst bricht der Start mit Hinweis im Log ab); erreichbar unter `http://<Pi-IP>:9130/`.
   Daten liegen in `/share/reimora/` (Datenbank, Dokumente, Exporte).
4. NPM: Reverse Proxy (z. B. NPM) auf `<Pi-IP>:9130` (HTTP).
