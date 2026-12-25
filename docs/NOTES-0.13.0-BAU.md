# NOTES — Bau 0.13.0 „UI- & Funktions-Challenge" (25.12.2026)

Bau-Chat: Hermes (GLM 5.3), Basis `ba1870d` (0.12.0), ein Commit auf `main`, kein Push, kein Deploy.
Maßgeblich: HANDOVER-20261225-GLM-Paket-0.13.0.md, PAKET-UI-CHALLENGE-20261225.md (Fassung 2),
NOTES-0.13.0.md (Konzeptbestätigung + Auflagen 1–6), KONZEPT.md (0.13.0-Abschnitte).

## Umgesetzt

### Migration 014 (v13 → v14)
- `kostenwirksam` aus `zahlung` entfernt (Tabellen-Neubau `_nach_014`, Fremdschlüsselprüfung nach
  der Migration durchgeführt: `PRAGMA foreign_key_check` leer).
- `steuerrelevant` an `werteliste` (Liste `zahlung_kategorie`): Miete/Stellplatz/Nebenkosten/
  Betriebskosten_alt/Küche/Rücklage = 1; Darlehensrückfluss/Vorschuss WEG/Sonstiges = 0; Admin/MCP pflegbar.
- `gilt_fuer` umgestellt: Erhaltungsrücklage → `ausgabe`, Vorschuss WEG → `beide`.
- Tabelle `ruecklage_bewegung` (leer) und Werteliste `ruecklage_art` gestrichen.

### Backend
- **Auswertung** (`auswertung.py`): Kosten = `richtung='Ausgabe'`; `gesamt_cent` alle Ausgaben;
  `bezahlt`/`offen` je Zahlungsstatus der Ausgaben; neu `ohne_status_cent` (n/a-Zeilen beider
  Richtungen), `hausgeld_cent`, `einnahmen_cent` (steuerrelevant, Zuflussjahr) und
  `einnahmen_alle_cent`/`einnahmen_alle_je_kategorie`; Einkünfte/AfA-Kacheln entfallen;
  `ruecklage_cent` = Zuführung betragsrichtig (immer positiv).
- **Ein WEG-Topf** (`weg_topf_werte`): Topf = |Σ Erhaltungsrücklage (Ausgaben)| + |Σ Vorschuss WEG
  (Ausgaben)| − Σ Häkchen-Zeilen (`weg_topf=1`, betragsrichtig: Ausgaben +, Einnahmen −; Storno-Paare
  heben sich auf). Häkchen für Ausgaben und Einnahmen. Turnus-/Vorschuss-Zuflüsse tragen kein
  Häkchen (Auflage 1); Vorschuss-Rückzahlung = Einnahme Kategorie „Vorschuss WEG“ mit Häkchen.
  „Erhaltungsrücklage verbraucht“ mindert nur über das Häkchen.
- **WEG-Turnus zweizeilig** (`weg.py`): „Hausgeld {Einheit} {Monat}“ (Hausgeld ohne Rücklagenanteil,
  Sofort) + „Erhaltungsrücklage {Einheit} {Monat}“ (positiv, steuerart „keine“); Grund optional.
- **Buchungsliste** (`main.py`): `/api/ruecklage*` entfernt (`app/ruecklage.py` gelöscht);
  `/zahlungen` mit `topf=1` (Topf-Menge), `von`/`bis` (COALESCE(datum_zahlung, datum_rechnung,
  faellig), Zeilen ohne Datum fallen heraus), Jahr leer = alle Jahre; „Selbst filtern“/`filter`-Parameter
  aus `/auswertung/{jahr}` entfernt.
- **MCP** (82 → 78 Werkzeuge): `ruecklage_bewegung*` gestrichen; `weg_zahlung_bestaetigen` zweizeilig;
  `werteliste_neu`/`werteliste_umbenennen` reichen `steuerrelevant` durch.
- **Export** (`exporter.py`): Jahresblätter nur Ausgaben; Blatt „Einnahmen“ nur steuerrelevante
  Kategorien; Steuerblock „Einnahmen (steuerrelevant) · Finanzierung · Sofort · AfA Gebäude ·
  AfA Küche“; Blatt „Ruecklage“ und `kostenwirksam`-Spalte weg.

### UI (Querschnittsregeln)
- Statusbegriffe Beglichen (schlichtes Grün) · Unbezahlt · Zu bestätigen (Monatsvorgänge, gelb).
- Untertitel statt Datumszeile auf allen Seiten; Detailseiten: Titel = Eintragsname, Untertitel =
  Kontext (Buchung: Kategorie · Jahr; Mieteingang: Mieter/Monat + Objekt; WEG: Name + Anschrift …).
- Dashboard: Untertitel, Kacheln Beglichen/Unbezahlt/Zu bestätigen, Todo-Liste „Zu erledigen“
  (Monatsvorgänge + unbezahlte Buchungen nach Fälligkeit, max. 5, „alle anzeigen →“).
- Buchungen: Steuerrelevanz-Zeile im Detail („nicht steuerrelevant“), Bearbeiten mit optionaler
  Begründung, Häkchen „mindert WEG-Topf (Ausgaben und Einnahmen gleich)“ für beide Richtungen,
  Zeitraumfilter von/bis, Topf-Filter, „Zu bestätigen“ im Statusfilter, Suche ohne Knopf.
- Neuanlegen: Mieteingang als Monatsmaske (Soll-Positionen mit Häkchen/„gezahlt“, bucht über
  `/mieteingang/bestaetigen`), Ausgabe mit Pflicht-Datum Rechnung und Kategorie „– bitte wählen –“,
  Vorlagen belegen alle Details vor (Betrag, Rechnungsnr., WEG-Topf, Notiz), „Vorlage leeren“ leert
  alles; Einnahme ohne Darlehensrückfluss/Miete, Hinweis „nicht steuerrelevant“ bei der Kategorie.
- Tickets: Untertitel, Kontakt-Mehrfachfilter (inkl. „ohne Kontakt“), Bearbeiten mit
  Titel/Kategorie/Status/Kontakt/Frist/Tags/Beschreibung und Anhängen (hinzufügen und löschen) im
  Aktionsbereich; große Kontakt-Karte und separater Frist-Tag entfallen; Live-Suche ohne Knopf.
- Admin: Wertelisten 6 Listen (ohne Rücklagenart) mit `gilt für` + `steuerrelevant`; Auswertungs-
  Anzeigeauswahl beschreibt neue Jahreswert-Gruppen; Export-Block nur im Admin.
- SW-Cache v30, Version 0.13.0 (config.py, config.yaml, CHANGELOG).

### Auflagen 1–6 (NOTES-0.13.0.md)
1. Häkchen-Verbot auf Turnus-/Vorschuss-Buchungen: erzwungen (`_vorschuss_pruefen` für Ausgaben);
   Rückzahlung mit Häkchen erlaubt und im Test fixiert.
2. Kredit-100K zieht die Restauszahlung weiterhin über `richtung` ab (live: Kredit-Rest 0,00 ✓).
3. `einnahmen_cent` (steuerrelevant) und „alle Einnahmen“ als getrennte Felder (`einnahmen_alle_cent`).
4. Untertitel statt Datumszeile umgesetzt („Datumszeile“-Regel durch A6 ersetzt).
5. Kernstück-Satz über dem Topf-Abschnitt: Kachel „WEG-Rücklagen“ zeigt den einen Topf (Bestand),
   Zufluss/Minderung je Jahr darunter — keine getrennten Töpfe mehr.
6. „Nebenkosten-Anteil“: Prüfung siehe BEFUNDE — im Code nicht verwendet.

## Golden 2026 gegen Live-Kopie (Migration 014, finale Code-Version)

| Wert | Ergebnis | Handover-SOLL | Status |
|---|---|---|---|
| Ausgaben gesamt | 361.035,02 | 361.035,02 | ✓ |
| offen | 26.062,50 | — | live-Datenstand |
| ohne Zahlungsstatus | −5.334,00 | — | ✓ (Restauszahlung Einnahme n/a) |
| Finanzierung | 6.617,15 | 6.617,15 | ✓ |
| Sofort | 411,87 | 411,87 | ✓ |
| AfA kumuliert | 501.817,30 / inkl. offen 518.879,80 | 434.063,80 / 518.879,80 | s. u. |
| Kredit 355K/100K/Rest | 355.000,00 / 100.000,00 / 0,00 | dito | ✓ |
| WEG-Topf | 881,08 (41,08 + 840,00) | 881,08 | ✓ |
| Eigenkapital | 11.535,02 (2026) / 82.623,50 (kumuliert) | dito | ✓ |
| Einnahmen steuerrelevant / alle | 0,00 / 5.334,00 | dito | ✓ |
| 2025 bezahlt | 176.588,48 | 176.588,48 | ✓ |
| bezahlt 2026 | **334.972,52** | 267.219,02 | s. u. |

- **bezahlt-Abweichung +67.753,50 €:** zwei Rate-6-Zahlungen (ids 50: 2.086,25 €, 51: 46.891,00 €,
  beide 24.12.2026, Herkunft Import) wurden nach der Excel-Kopie vom 20.12.2026 gebucht. Live-DB ist
  führend → 334.972,52 € ist der korrekte Stand; die Handover-Zahl basiert auf dem Excel-Stand.
  Dieselbe Differenz steckt in AfA kumuliert (501.817,30 statt 434.063,80); inkl. offener Raten
  stimmt der Leitwert 518.879,80 exakt.
- Gegenprobe: Alter Code (Worktree ba1870d) liefert auf derselben Kopie exakt die „Golden vorher“-
  Werte (bezahlt 334.132,52, Topf 1.161,00, EK 81.783,50) → Formeländerungen wirken wie spezifiziert
  (+840 Vorschuss-Ausgabe, +5.334 Einnahme statt negative Ausgabe).
- Migration 014 auf Kopie der Live-DB zweimal fehlerfrei durchlaufen; `PRAGMA foreign_key_check` leer.
  Live-DB selbst nicht angetastet; alle Tests auf Kopien/Test-DBs.

## Tests
- 398 Tests grün (`sh scripts/test.sh`), `node --check` über alle JS-Dateien, CSP unverändert
  (`main.py`-Header unangetastet, kein Inline-JS).
- Neue Tests: test_0130.py (Querschnitt/CSP/Version), test_weg_topf.py für das neue Topf-Modell
  umgeschrieben (Vorschuss als Ausgabe, Rückzahlung mit Häkchen, Storno-Paare, Topf-Filter, von/bis,
  steuerrelevant, Migration 014), test_0120/test_block_b/test_export/test_import_golden an die neue
  Realität angepasst (Golden-Fixture: Ausgaben 360.195,02 = 354.861,02 + 5.334,00).

## Fix-Runde nach Review (Luna Pro + Koordination, AENDERUNGEN-FUER-GLM-0.13.0.md)

Sechs belegte Fehler behoben (ein Commit auf `2454fdd`, kein Push). Nicht geändert: `kredit_100_cent`/
Vorzeichen, `eigenkapital_cent`, Topf-Formel, Test-Golden (geprüft und verworfen).

1. **„alle Jahre“ (hoch):** `jahr=alle` erzeugte `/zahlungen?jahr=alle` und `/auswertung/alle` → 422.
   Jetzt lädt die Liste ohne `jahr`-Parameter, die drei Kacheln zeigen das Fokus-Jahr
   (`jahrZahlen`), Labels/Links der Kacheln folgen dem Wertejahr.
2. **Zeitrafilter von/bis (hoch):** `filterUrl` nahm `fVon`/`fBis` aus der Closure und überschrieb
   neue Werte — Ändern/Leeren war unmöglich. Jetzt nimmt `filterUrl` die Werte aus den Parametern,
   und `von`/`bis` gehen an die `/zahlungen`-API (filtert dort seit 0.13.0).
3. **`wertelisten.neu` (hoch):** `steuerrelevant=NULL` gegen NOT NULL schlug für alle Listen außer
   `zahlung_kategorie` fehl und wurde falsch als „gibt es schon“ gemeldet. Jetzt `st = 1` als
   Spalten-Default vor dem INSERT (0 nur für Buchungskategorie).
4. **HTTP-Routen (mittel):** POST/PUT `/api/wertelisten` reichen `steuerrelevant` durch (Admin-
   Checkbox wirksam; MCP hatte es schon).
5. **Ticket-Kontaktfilter (mittel):** `kontakt_id=0` nur noch serverseitig, wenn „ohne Kontakt“
   allein gewählt ist; bei Mischungen läuft der Filter clientseitig. Zusätzlich neue Ursache
   gefunden und behoben: `filterWerte(q, [])` warf auch „ohne“ selbst weg — der Kontaktfilter
   griff nie. Jetzt werden IDs + „ohne“ direkt geparsed.
6. **Vorlagen-Notiz (mittel):** Ausgabe-Formular hat ein eigenes Notizfeld (`an`), Vorlage und
   „Vorlage leeren“ nutzen es; Body sendet `notiz`.

## Zweite Fix-Runde: Paketabgleich/Validierung (Punkte 7–9 + Nachträge 8a–c, 4; 25.12.2026)

7. **WEG-Rücklagen-Kachel (niedrig):** Unterzeile jetzt „X Buchungen im Jahr YYYY — Bestand bis Ende
   YYYY"; neuer Jahreswert `topf_zeilen` zählt die Topf-Menge (Kategorie Erhaltungsrücklage/
   Vorschuss WEG oder Häkchen — dieselbe Menge wie `/zahlungen?topf=1`).
8. **Mieteingang-Maske in „Buchung erfassen“ (mittel, Entscheidung Sören 25.12. — reine UI):**
   Backend bleibt beim 422 „Keine Soll-Zeilen“ (API-Vertrag unverändert). (a) Laden nicht mehr
   unbedingt beim Öffnen, sondern in `zeige()` — nur wenn `typ.value === "mieteingang"` und noch
   keine Positionen geladen; beim Öffnen (Standard „Ausgabe“) geht keine Anfrage an
   `/api/mieteingang/{id}/{periode}`. (b) Startmonat = max(Vertragsbeginn, heute); bei mv-Wechsel
   Startmonat neu setzen und dann laden. (c) Im catch: `mpositionen = []` und bei
   /^Keine Soll-Zeilen/ graue Hinweiszeile in `mposBox`, sonst Meldung wie bisher.
9. **Einnahme-Formular (niedrig):** `ekat`-Select mit `required: true` wie das Ausgabe-Select —
   „Buchungskategorie: Wert fehlt“ aus dem Backend tritt nicht mehr auf.
4. **Nachtrag 4 (Positionszeilen):** je Position „Differenz akzeptieren (Soll = gezahlt)“ und
   Grundfeld wie auf „Mieteingang bestätigen“ (p6); `akzeptiert` und `grund` gehen an
   `/mieteingang/bestaetigen` (vom Backend bereits unterstützt).

Neu: `tests/test_0130_fixes.py` (Punkte 1–9 + Nachtrag 4, 12 Tests). Browser-Verifikation gegen Kopie
der Live-DB: `jahr=alle` 59 Zeilen ohne Fehler, von/bis setzen/ändern/leeren über die Datumsfelder,
Vorlage „davon Erhaltungsrücklage“ belegt das Ausgabe-Notizfeld, Kontaktfilter (nur ohne → leer,
gemischt → Clientfilter), Mieteingang-Maske: beim Öffnen keine `/api/mieteingang/{id}/{periode}`-
Anfrage, nach Tab-Wechsel Startmonat 2027-01 (Vertragsbeginn) mit 4 Positionen je „Differenz
akzeptieren“ + Grund, Monat 2026-12 grauer Hinweis „Keine Soll-Zeilen“ statt Fehler; Sichten
1280/390 Tag/Nacht ohne Overflow (Screenshots unter
`/config/.hermes/cache/scratch/reimora-fixcheck/shots/`). Suite: 409 grün, `node --check` ok,
Golden unverändert. „Miete“ bleibt wie entschieden.

## Dritte Fix-Runde (Reste aus Prüfung von `2e9e748`/`bf3e67c`; 25.12.2026)

1. **WEG-Topf-Auswahl (mittel):** `filterUrl` nimmt `weg_topf`/`topf` aus den Parametern statt aus
   der Closure — „WEG-Topf: alle“ funktioniert, kein UND der beiden Parameter mehr; der
   `topfSelect`-Handler gibt beide Parameter immer mit (`go({ richtung, weg_topf …, topf … })`).
   Zus entfernt `filterUrl` leere Parameter aus der URL (kein `von=`, `bis=`, `weg_topf=` mehr).
2. **`ladeMonat`-catch (niedrig):** bei jedem Fehler `mposBox.replaceChildren()` — keine alten
   Positionszeilen neben der Fehlermeldung.
3. **Kosmetik:** Testkommentar präzisiert — durch die Parameter-Bereinigung verschwindet das
   geleerte Datum jetzt tatsächlich aus der URL (vorher blieb `von=` leer stehen).

Suite: 411 grün (13 in test_0130_fixes.py), `node --check` ok, Golden unverändert.

## Offene Punkte / Wartungsfenster (nicht Teil dieses Baus)
- Deploy: Add-on-Update auf Live-DB (läuft dann auf v14) im vereinbarten Wartungsfenster — Koordination.
- Danach MCP: id 47/49 stornieren, Turnus neu buchen (279,92 € Hausgeld Sofort + 41,08 €
  Erhaltungsrücklage „keine“); id 57/58 bleiben Ausgabe (Vorschuss), id 54 bleibt Einnahme.
- Diff-Review Luna Pro und `scripts/validierung.py` (Endkunden-Validierung) laut Handover.
- `scripts/validierung.py` und `.gitignore` (out/) liegen weiter uncommittet im Working Tree
  (nicht Teil dieses Baus).
