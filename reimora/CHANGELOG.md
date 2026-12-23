# Changelog

## 0.6.1 — MCP-Versionsverhandlung
- `initialize` lehnt eine angebotene Protokollversion nicht mehr mit `-32602` ab, sondern antwortet wie die MCP-Spezifikation verlangt mit der eigenen (`2025-06-18`); der Client entscheidet weiter. Damit verbinden sich auch Clients, die neuere Versionen anbieten (Hermes/MCP-SDK 2.3.0 bietet `2025-11-25` an). Kein anderes Verhalten geändert.

## 0.6.0 — P5: Ereignisse, Zähler, Verträge
- Neu: **Ereignisse** (Chronik) am Mietverhältnis (Einzug, Jahresabrechnung, Auszug, Sonstiges) und am Objekt (Jahresversammlung); Eckdaten + Drive-Link, Änderungsverlauf, Löschen mit Grund. Keine Fristen.
- **Jahresabrechnung** zeigt die aktuelle Miete; „Miete ab Monat anpassen“ legt in derselben Transaktion die Mietanpassung an und verknüpft sie, danach werden die Sollstellungen nachgezogen.
- Einzug/Auszug mit Kaution (Datum + Betrag), optional verknüpfte Buchung.
- Neu: **Zähler** am Objekt, **Zählerstände** am Mietverhältnis (Verbrauch = Differenz zum Vorstand, nur Anzeige), **Verträge** je Objekt (Info-Liste).
- Mietverhältnis- und Objekt-Detail: Chronik (Ereignisse + Tickets nach Datum, Tickets des Mieters ohne Doppel), Zählerstände, Zähler, Verträge. `GET /api/mietverhaeltnisse/{id}` und `/api/objekte/{id}` liefern die Listen mit; neue Routen `/api/ereignisse`, `/api/zaehler`, `/api/zaehlerstaende`, `/api/vertraege`.
- Suche: neue Treffertypen `ereignis` und `vertrag`. Vollexport: Blätter `Ereignisse`, `Zaehler`, `Zaehlerstaende`, `Vertraege`; Finanz-Export unverändert.
- MCP: 53 statt 39 Werkzeuge (`ereignis_*`, `zaehler_*`, `zaehlerstand_*`, `vertrag_*`, `mietverhaeltnis_detail`, `objekt_detail`).
- Migration 006 (nur neue Tabellen, Suchindex wird neu aufgebaut). Keine neue Option.

## 0.5.0 — Umbau 2
- Neue Navigation: linke Liste (iPhone: Schublade über ☰), Logo → Dashboard, Unterseiten-Leiste unten bei „Daten“. Bereiche: Dashboard, Tickets, Buchungen, Auswertungen, Daten, Suche, Admin. Tab-Leiste und „Mehr“-Seite entfallen; alte Hash-Links werden umgeleitet.
- „Vorgänge“ heißen in der Oberfläche **Tickets** (API, Tabellen und MCP-Namen unverändert).
- Tickets: Anlegen mit Foto/Datei in einem Schritt (`POST /api/vorgaenge` auch als Formular mit `datei`), Anhänge am Eintrag löschbar (Grund-Abfrage), Upload-Felder mit ✕ je Datei.
- Daten: Listen mit Filter und Detailseiten für Mietverhältnisse, Objekte, Kontakte, Handwerker (Kontakte mit Rolle Handwerker); anlegen und pflegen; Mietverhältnis: Vertragsdaten ändern, Mieterhöhung ab Monat. Neu: `GET /api/kontakte/{id}`, `GET /api/objekte/{id}`.
- Buchungen: „Neue Buchung“ nur noch an einer Stelle (Ausgabe, Mieteingang, andere Einnahme); Vorschläge aus bestehenden Buchungen (`GET /api/zahlungen/vorschlaege`) und Vorbelegung aus der letzten Ausgabe.
- Dashboard (Lage, aktueller Mieter, fällige Tickets) und Auswertungen (Jahr, Karten) als eigene Seiten; `GET /api/uebersicht` liefert zusätzlich `heute` und je Mietverhältnis `aktiv`, `beginn`, `ende`, `faellig_tag`.
- Suche über Buchungen, Tickets/Einträge, **Kontakte, Objekte, Mietverhältnisse**; der Index wird beim Start nachgezogen, falls Treffertypen fehlen. Umbenennen eines Kontakts zieht den Mieter-Namen im Mietverhältnis nach.
- MCP: 39 statt 18 Werkzeuge (jede Schreibfunktion der Oberfläche); `suche` liefert die neuen Treffertypen.
- Keine Migration, keine neue Option.

## 0.4.0 — Umbau 1
- Entfernt: Dokumentenverwaltung, Eingang, Drive-Spiegel, Faktenauslesen, Hermes-/Google-Anbindung, Excel-Import, Optionen `google_aktiv`/`spiegel_aktiv`.
- Bleibt: Ticket-Anhänge und Buchungs-Belege (Ordner `Anhaenge/`, Abruf über `/api/anhaenge/{id}`).
- Neu: Finanz-Export und Vollexport (Admin, MCP `finanz_export`/`vollexport`, am 1. des Monats 03:00, Option `export_aktiv`).
- Neu: Dump jetzt / herunterladen / einspielen im Admin; Dump-Dateinamen `reimora-JJJJMMTT-HHMMSS.sqlite`.
- Migration 005: Testdaten (Dokumente, Eingang, Fakten) werden gelöscht, Suchindex neu aufgebaut. Altdateien in `Dokumente/`, `Eingang/` und Google-/Hermes-Reste in `.geheim/` räumt der Start auf.
- MCP: 18 statt 21 Werkzeuge.

## 0.3.1 und früher
Siehe `docs/NOTES-*.md` im Repository.
