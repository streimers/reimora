# Reimora

Mietwohnungsverwaltung als lokales Home-Assistant-OS-Add-on (PWA, nur LAN/Tailscale).
Privates Projekt — Konzept und Bauauftrag siehe `docs/BUILD-P1.md`.

## Struktur

- `repository.yaml` — Add-on-Repository für Home Assistant
- `reimora/` — das Add-on (Dockerfile, config.yaml, run.sh, app/, static/)

## Stand

**0.9.2:** „Buchung erfassen“ klappt als Panel auf (wie „Ticket erfassen“, kein Dialog/Fenster mehr); Unterseiten unter „Daten“ in der Seitenleiste leicht eingerückt und kleiner (Icon 19 px, Schrift 14 px).

**0.9.1:** Inline-Bestätigung (`bestaetigen`) ersetzt alle nativen confirm()/prompt()-Abfragen; Oberfläche sonst unverändert.

**0.9.0:** WEG-Topf (Markierung „mindert WEG-Topf“ an Ausgaben, Zufluss aus Hausgeld und Vorschuss), Kategorie Vorschuss WEG (nie kostenwirksam), Erhaltungsrücklage als geführter Bestand mit manuellen Bewegungen, MCP mit 65 Werkzeugen. Migration 009. Details: `CHANGELOG.md`.

**0.6.1:** MCP `initialize` beantwortet eine andere angebotene Protokollversion mit der eigenen (`2025-06-18`) statt abzulehnen — Hermes kann den Reimora-MCP-Server damit als regulären MCP-Server einbinden.

**0.6.0 (P5):** Ereignisse (Chronik am Mietverhältnis/Objekt, Jahresabrechnung mit direkter Mietanpassung), Zähler/Zählerstände, Verträge als Info-Liste, Chronik in den Detailseiten, Suche und Vollexport erweitert, MCP mit 53 Werkzeugen. Migration 006. Details: `docs/NOTES-P5.md`.

**0.5.0 (Umbau 2):** Neue Navigation (Seitenliste/Schublade, Logo → Dashboard, Unterseiten-Leiste), Tickets (statt „Vorgänge“, Anlegen mit Anhang in einem Schritt,
Anhänge löschbar), Daten-Bereich (Mietverhältnisse, Objekte, Kontakte, Handwerker mit Listen, Filter und Detailseiten), Buchungsvorschläge, Dashboard und Auswertungen
als eigene Seiten, Suche über alle App-Daten, MCP mit 39 Werkzeugen. Keine Migration. Details: `docs/NOTES-UMBAU-2.md`.

**0.4.0 (Umbau 1):** Bereinigung und Datensicherung. Dokumentenverwaltung, Eingang, Drive-Spiegel, Faktenauslesen, Hermes-/Google-Anbindung
und Excel-Import sind entfernt (Drive ist das Dokumentenhirn, die App führt nur Buchungen, Mietverhältnisse und Tickets).
Ticket-Anhänge und Buchungs-Belege bleiben als Kopie im Ordner `Anhaenge/`. Neu: Finanz-Export („Bücher“) und Vollexport
(alle Tabellen lesbar) per Admin-Knopf und MCP, automatisch am 1. des Monats um 03:00 (im Januar zusätzlich der Jahresabschluss);
Dump jetzt/herunterladen/einspielen im Admin (Ist-Stand wird vorher als `vor-restore-*` gesichert). MCP: 18 Werkzeuge.
Migration 005 löscht die Testdaten. Offsite-Kopie nach Drive macht ein Hermes-Cronjob, nicht die App.
Details und Abweichungen: `docs/NOTES-UMBAU-1.md`. Optionen: `access_password`, `mcp_token`, `dump_aktiv`, `export_aktiv`, `ha_webhook_url`.

**0.3.1 und früher:** P1 (Kern: Login, Objekt/Kontakte/Mietverhältnis, Buchungen mit Sollstellungen, Abgleich, Storno/Ausblenden, Suche, PWA),
P2 (Vorgänge/Tickets, Erfassen, Steuerjahr), P3a (Dump, Betriebsstatus, MCP). Details: `docs/NOTES-P1.md`, `NOTES-P2.md`, `NOTES-P3a-*.md`.

## Entwicklung

`scripts/test.sh` (pytest; im Hermes-Add-on liegen die Dev-Libs unter `/config/.hermes/cache/devlibs`).
Golden-Tests brauchen die Excel-Kopie (`REIMORA_FIXTURE_XLSX`, nicht im Repo); `app/importer.py` bleibt nur dafür (kein Weg in App oder API).

## Installation (Sören, einmalig)

1. Home Assistant → Einstellungen → Add-ons → Add-on-Store → ⋮ → Repositories →
   `https://github.com/streimers/reimora` hinzufügen.
2. Add-on „Reimora" installieren, in der Konfiguration `access_password` setzen (Login-Passwort).
3. Starten (Passwort mind. 8 Zeichen, sonst bricht der Start mit Hinweis im Log ab); erreichbar unter `http://<Pi-IP>:9130/`.
   Daten liegen in `/share/reimora/` (Datenbank, Anhaenge, Exporte, Backup).
4. NPM: Reverse Proxy (z. B. NPM) auf `<Pi-IP>:9130` (HTTP).
