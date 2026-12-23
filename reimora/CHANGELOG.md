# Changelog

## 0.4.0 — Umbau 1
- Entfernt: Dokumentenverwaltung, Eingang, Drive-Spiegel, Faktenauslesen, Hermes-/Google-Anbindung, Excel-Import, Optionen `google_aktiv`/`spiegel_aktiv`.
- Bleibt: Ticket-Anhänge und Buchungs-Belege (Ordner `Anhaenge/`, Abruf über `/api/anhaenge/{id}`).
- Neu: Finanz-Export und Vollexport (Admin, MCP `finanz_export`/`vollexport`, am 1. des Monats 03:00, Option `export_aktiv`).
- Neu: Dump jetzt / herunterladen / einspielen im Admin; Dump-Dateinamen `reimora-JJJJMMTT-HHMMSS.sqlite`.
- Migration 005: Testdaten (Dokumente, Eingang, Fakten) werden gelöscht, Suchindex neu aufgebaut. Altdateien in `Dokumente/`, `Eingang/` und Google-/Hermes-Reste in `.geheim/` räumt der Start auf.
- MCP: 18 statt 21 Werkzeuge.

## 0.3.1 und früher
Siehe `docs/NOTES-*.md` im Repository.
