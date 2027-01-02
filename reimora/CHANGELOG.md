# Changelog

## 1.0.10 — Turnusformulare: Positionsblöcke für Miete, WEG und Kredit (02.01.2027)

- **Version 1.0.10**, SW-Cache v60. Keine Geld-/DB-/Schema-Änderung, Buchungslogik unverändert.
- **Ein Block je Position (A-231):** Mieteingang bestätigen, WEG-Zahlung, Kreditrate und die
  Mieteingang-Maske („Neue Buchung“) nutzen denselben Baustein `turnusPosition()` in `p6.js`:
  Haken + Titel mit Soll, Infozeile, Betragsfelder (`.turnus-felder`, mobil volle Breite),
  Haken „Differenz akzeptieren (Soll = gezahlt)“, ein Grund-Feld. Vorher lagen die Felder in
  `.item`-Zeilen (2 Spalten `1fr auto`) und liefen mobil rechts aus dem Rand, Labels lagen
  übereinander („gezahlt € (gesamt)“ über „Soll €“, „Soll setzen“ über dem Grund-Feld) — auch auf
  dem Desktop.
- **Mieteingang: „Soll setzen“ und zweites Grund-Feld entfallen (A-231):** Solländerungen laufen
  über die Mietanpassung am Mietverhältnis (U-32 abgelöst, im Formular nicht mehr); bestätigt wird
  mit dem Soll oder einem niedrigeren Betrag, Haken = Minderung anerkannt, sonst Rest offen.
  „zum Mietverhältnis“ ist entfernt („Abbrechen“ führt zu den Buchungen).
- **Kreditrate im gleichen Block (A-231):** eine Position, kein Positions-Haken; bei bereits
  bezahltem Monat wird das Formular durch einen Hinweis ersetzt (kein Doppelbuchungsversuch).
- **Kreditrate-Vorbelegung (A-232):** Aufteilung der letzten Zahlung bleibt die Vorbelegung; ist
  der Monat schon teilweise gezahlt, wird nur der offene Rest vorbelegt (Zinsanteil = letzte Zinsen
  minus bereits gebuchte Zinsen, Rest in die Tilgung).
- **Platzhalter im Grund-Feld** nennen ein Beispiel („z. B. Mietminderung, Teilzahlung“) statt das
  Label zu wiederholen.

## 1.0.9 — Tag-Reihen umbrechend, Ticket-Kontakt eigene Zeile (29.12.2026)

- **Version 1.0.9**, SW-Cache v59. Keine Geld-/DB-/Schema-Änderung.
- **Buchungen: Tags in einer Reihe (A-229):** Status, „Turnus", „WEG-Topf", „nicht steuerrelevant"
  stehen nebeneinander, solange Platz ist, und brechen erst dann um — statt jedes Tag in eigener
  Zeile (`.booking-copy` ist eine Flex-Spalte). Eigener Wrapper `.tag-reihe` (`flex-wrap`).
- **Tickets: Kontakt eigene Zeile (A-230):** Der Kontakt steht über der Tag-Reihe in einer
  eigenen Zeile; ohne Kontakt entfällt die Zeile ganz (kein „ohne Kontakt" in der Liste).

## 1.0.8 — Dashboard: nur kritische Tickets, konkrete Leertexte (29.12.2026)

- **Version 1.0.8**, SW-Cache v58. Keine Geld-/DB-/Schema-Änderung.
- **Dashboard-Tickets nur die kritischen (A-227):** überfällig, bald fällig (≤ 7 Tage) oder Status
  „wartet auf Antwort" — nicht mehr alle offenen Tickets (Kopie der Ticketliste). Max. 3 sichtbar,
  Rest über „alle anzeigen (N)"; bei ≤ 3 kein Aufklapp-Balken.
- **Dashboard-Leertexte konkreter (A-228):** Tickets „Keine kritischen Tickets.", „Zu erledigen"
  erscheint auch bei 0 mit „Nichts zu erledigen." (mit Punkt wie „Keine."). Ungefilterte Seiten
  bleiben bei „Keine.".

## 1.0.7 — Kleinkram: Stornobuchung, Titelumbruch, Abstand unter Anlege-Knöpfen (29.12.2026)

- **Version 1.0.7**, SW-Cache v57. Keine Geld-/DB-/Schema-Änderung.
- **Stornobuchung (A-224, Variante C):** Gegenbuchung heißt „Stornobuchung" (Original „Storniert"),
  Betrag mit Minus (`-1.006,40 €`), Kleinzeile „Rückbuchung", Betrag beider Storno-Zeilen neutral
  (`--ink`). `_zahlung_dict.betrag` bleibt positiv (0.14.5); Minus setzt die Oberfläche
  (`betragAnzeige`). Buchungsdetail zeigt denselben Betrag.
- **„Turnus" statt „Monatsvorgang" (A-224):** Listen-Tag, Kachel-Untertitel (Dashboard + Buchungen),
  Fehlermeldung `core.py`. A-207 (26.12.) abgelöst; Code-Bezeichner/MCP-Texte unverändert.
- **Titelzeile (A-225, Variante B):** `.booking-copy>strong` bricht max. 2 Zeilen um
  (`-webkit-line-clamp:2`) statt „…"; Betragsspalte bleibt vertikal mittig (Grid `align-items:center`).
- **Abstand (A-226):** `details.aktion { margin-bottom:10px }` — Knopf und Liste darunter berührten
  sich (0 px).
- **DESIGN-GUIDE §9** neu (Storno-Zeilen, Titelzeile, Abstand); Tests: `test_0145/0148/0149`
  angepasst, `test_1007.py` neu; Versions-/Cache-Asserts auf 1.0.7 / v57.

## 1.0.6 — Nachbesserung: gesperrte Felder mit leichtem gestrichelten Rand, Buchungsjahr bei Turnusbuchungen gesperrt (29.12.2026)

- **Version 1.0.6**, SW-Cache v56. Keine Geld-/DB-Änderung (Schema unverändert).
- **Gesperrte Felder** (`input/select/textarea:disabled`): zusätzlich `border-style:dashed` — live
  war die Blässe allein kaum zu erkennen, besonders bei blassem Platzhaltertext (A-222 Nachtrag).
- **Buchungsjahr** ist bei Turnusbuchungen gesperrt: Feld im Bearbeiten gesperrt (blass + Rand),
  Backend lehnt `jahr` bei Vorgangsbuchungen ab (A-223). Normale Buchungen bleiben frei.
- Tests: `test_1005.py` angepasst, `test_1006.py` neu; Versions-/Cache-Asserts auf 1.0.6 / v56.

## 1.0.5 — „Zu bestätigen“ am Kredit entfernt, gesperrte Felder sichtbar (29.12.2026)

- **Version 1.0.5**, SW-Cache v55. Keine Backend-/Geld-/DB-Änderung.
- **Finanzierungsbereich am Objekt:** Das Status-Label „Zu bestätigen“ (Link zum Kreditraten-Eintrag)
  ist entfernt (A-221) — der Eintrag steht in Buchungen und Dashboard; Status-Tags sind nie Links.
- **Gesperrte Formularfelder sichtbar** (A-222): `input:disabled/select:disabled/textarea:disabled`
  → 55 % Deckkraft, unveränderter Rand (Design-Guide §8). Gilt im Buchungs-Bearbeiten bei
  Turnusbuchungen (bezahlt, Datum Zahlung, Kategorie), bei Ereignis „Art“ (Ändern) und beim
  Mietanpassung-Betrag mit „entfällt“.
- **Hinweistext im Buchungs-Bearbeiten** kurz und allgemein (A-220): Turnusbuchung „Einige Felder
  gesperrt — für Änderungen den Eintrag stornieren und neu bestätigen.“; Storno-Buchung „Betrag
  gesperrt — Storno-Buchungen bleiben unverändert.“; sonst kein Hinweis.
- Tests: `test_1005.py` neu; Versions-/Cache-Asserts auf 1.0.5 / v55 fortgeschrieben.

## 1.0.4 — Optik: Monatsvorgang-Betrag einmal, Bearbeiten zu, Einträge in Objekt-Bereichen einheitlich (29.12.2026)

- **Version 1.0.4**, SW-Cache v54. Keine Backend-/Geld-/DB-Änderung.
- **Monatsvorgang-Zeilen (Buchungen, Dashboard):** Betrag steht nur noch in der Betragsspalte,
  die Kleinzeile zeigt nur den Monat („Dezember 2026“). Vorher stand „· offen 1.363,79 €“ auch
  in der Kleinzeile und das „€“ brach mobil allein in die nächste Zeile um.
- **Mietverhältnis-Detail:** „Bearbeiten“ ist standardmäßig zugeklappt wie bei Objekt und Kontakt
  (der Link „Fällig am“ öffnet es weiterhin gezielt).
- **Objekt-Bereiche harmonisiert** (Finanzierung/Darlehen, Verträge, Zähler, Zählerstände,
  Chronik-Ereignisse, Personen im Mietverhältnis, WEG-Einheiten/-Ereignisse, Ticket-Verlauf,
  Admin-Wertelisten): neue gemeinsame Hilfe `eintragZeile()` in `app.js` — Titel zuerst, Label
  (Tag, z. B. Bank/Art/Rolle) direkt darunter, dann Details. „ändern“/„löschen“ stehen jetzt
  untereinander und gleich breit (auch Desktop), mobil 44 px hoch.
- Tests: `test_1000_mv_ui.py` an das zugeklappte Bearbeiten angepasst; Versions-/Cache-Tests auf
  1.0.4 / v54 fortgeschrieben.

## 1.0.3 — Tickets: Filterbreite/Zähler wie die Daten-Listen, Seitenabgleich in den Validierungen (28.12.2026)

- **Version 1.0.3**, SW-Cache v53. Keine Backend-/Geld-/DB-Änderung.
- **Tickets-Seite:** `.ticket-search` ist keine Zwei-Spalten-Grid mehr (das leere `auto`-Feld
  erzeugte eine 8-px-Lücke → Suchfeld 8 px schmaler als Kopf/Liste). Suchfeld, Dropdown-Leiste,
  „Suche“-Kopf mit Zähler und Ticketliste teilen jetzt mobil wie Desktop exakt dieselben Kanten;
  Zähler trägt `class="muted"` wie in `filterListe`.
- **Validierung:** neuer `seitenabgleich()` in `scripts/validierung.py` (mobil + Desktop): misst
  auf Tickets, Buchungen, Mietverhältnisse, Objekte, Kontakte Feld-/Filterzeilen-/Dropdown-/
  Kopf-/Listenkanten, Zähler rechts + Basis, h2-/Zähler-Größe, Farbe, Kopf→Feld-Abstand und
  Feldhöhe gegen die Referenzseite (Toleranz 1 px). `scripts/mobil_check.py` prüft je Seite
  zusätzlich Suchfeld-/Kopf-/Zählerkanten gegen die Liste (FAIL).
- Tests `test_1003.py`.

## 1.0.2 — Kleinigkeiten: „Keine.“-Regel, Dashboard-Tickets, Filterbreite (28.12.2026)

- **Version 1.0.2**, SW-Cache v52. Keine Änderung an Geld-/Summenlogik, keine DB-Migration.
- **Dashboard „Tickets“:** Überschrift ohne Zahl („Tickets“); alle offenen Tickets werden
  gelistet (vorher fehlten die Einträge in `spaeter`/`ohne_frist`, daher stand dort fälschlich
  „Keine.“). Max. 3 sichtbar, Rest über „alle anzeigen (N)“ wie bei „Zu erledigen“.
- **„Keine.“** nur, wenn ein Bereich/Dashboard-Abschnitt keinen passenden Eintrag hat —
  nicht zusätzlich über einer Liste (Dashboard „Aktuelle Mieter“ mit nur künftigen Mietern).
  Regel im Design-Guide präzisiert.
- **Filterbreite:** Suchfeld der Daten-Listen (`filterListe`) und Rollenfilter bei Kontakte
  sind mobil so breit wie die Liste darunter (volle Breite, kein 8-px-Einzug mehr bei ≤ 420 px).
- Tests `test_1002.py`.

## 1.0.1 — Fix: Monatsvorgang-Zeilen mobil wie Buchungszeilen (28.12.2026)

- **Version 1.0.1**, SW-Cache v51. Keine Änderung an Geld-/Summenlogik, keine DB-Migration.
- **„Zu erledigen“ (Dashboard):** Monatsvorgänge (Kreditrate, Mieteingang, WEG-Zahlung) haben
  mobil und am Desktop dasselbe Zeilenlayout wie offene Buchungen — Betrag und „offen“ stehen
  in der Betragsspalte innerhalb der Hauptzeile, mittig in der Zeile und mit Abstand zum
  Trenner (vorher außerhalb: am Trenner klebend und oben ausgerichtet).

## 1.0.0 — Design-Guide: Oberflächen-Einheit (27.12.2026)

- **Version 1.0.0**, SW-Cache v50. Funktional keine Änderung an Geld-/Summenlogik (Golden-Zahlen
  unverändert), keine DB-Migration (Schema 19).
- **Listen-Regel:** alle Daten-Listen und Tickets haben denselben Kopf (Filter → „Suche“ + Zähler
  rechts → Suchfeld → Liste); Erfassen-Knopf `.title-action` einheitlich 230 px.
- **Detailseiten** (Mietverhältnis, Objekt, Kontakt, WEG) nach `DESIGN-GUIDE-1.0.0.md`:
  Eckdaten, Bearbeiten direkt darunter, Chronik nur Ereignisse, Tickets eigener `h2`-Bereich
  (Klappzeile „Ticket erfassen“), leere Listen überall „Keine.“, leere Historie sichtbar „Keine.“.
- **Mietverhältnis:** Eckdaten mit aktuell gültiger Miete; Bearbeiten mit Personen
  (Select + „+ Neuer Kontakt …“); Bereich „Mietanpassungen“ alleiniger Ort für Mietänderungen
  (rückwirkende Soll-Änderung im Backend gesperrt); Monatszeilen nur lesend; „Bisherige
  Anpassungen“ ohne Löschen; fehlende Beträge erben von der letzten Anpassung.
- **Objekt:** Steuerangaben in Eckdaten, Wechseljahr Pflicht bei degressiver AfA.
- **WEG:** Anlegen mit Verwaltung-Auswahl + IBAN/BIC, kein Kontoinhaber-Feld, Empfänger =
  WEG-Bezeichnung, kein Block „Offene WEG-Zahlungen“, Einheiten/Ereignisse mit ändern/löschen.
- **Handwerker-Seite** entfernt (Rolle „Handwerker“ bleibt in der Werteliste).
- **Admin:** Betrieb/Einstellungen im Guide-Stil, DB-Abzüge und Exporte klappbar in h3-Größe.
- Tests `test_1000*.py`.

## 0.15.0 — Steueranteil je Buchung (A-215) (27.12.2026)

- **Neu:** je Buchung `steueranteil_prozent` (Ganzzahl 1–100, Default 100) — Migration 019
  (Bestandsbuchungen bleiben 100 %, Golden-Zahlen 2026 unverändert).
- **Rechenkern:** kaufmännische Cent-Rundung je Buchung (`steuer_cent`); nur die
  Steuersummen der Auswertung rechnen anteilig (AfA, Finanzierung, Sofort, Zinsen,
  Einnahmen je Kategorie) — alle Voll-Summen (bezahlt, WEG-Topf, alle Jahre) bleiben unverändert.
  **AfA-Buchungen haben immer 100 %** (mitgeschickter Wert ≠ 100 wird abgewiesen, Wechsel
  auf AfA setzt den Anteil still auf 100 zurück).
- **Export:** Blatt Jahr bekommt Spalten O „Steueranteil %" und P „steuerrelevant €" (nur bei
  Anteil ≠ 100 gefüllt); Einnahmen-Blatt Spalten I/J plus Zeile „Summe steuerrelevant:";
  Vollexport-Blatt „Zahlungen" die Spalte „Steueranteil %". Reimport liest Spalte O mit
  (Anteil ist Teil des Import-Schlüssels — geänderter Anteil erzeugt eine neue Fassung).
- **Storno/Vorlagen:** Storno übernimmt den Anteil der Ursprungsbuchung; Vorlagen, „letzte
  Buchung", „letzte Einnahme" und „Neu aus Buchung" übernehmen ihn ins Formular.
- **Oberfläche:** Feld „Steueranteil %" im Ausgabeformular (sichtbar bei Sofort/Finanzierung),
  Einnahmeformular (sichtbar bei steuerrelevanter Kategorie) und im Bearbeiten; Liste zeigt
  bei Anteil ≠ 100 eine dezente „98 %"-Markierung, Detail eine Zeile „Steueranteil".
- Version 0.15.0, SW-Cache v49; Tests `test_0150.py` (Runde 1 + UI/String-Checks).

## 0.14.13 — Favicon, PWA aktualisiert sich, Herunterziehen zum Neuladen (A-213)

- **Favicon:** `index.html` hat jetzt das PNG-Icon (180 px) als `rel="icon"` vor dem SVG —
  Safari zeigt das SVG-Favicon nicht, daher blieb der Tab leer.
- **PWA übernimmt Updates sofort (A-213):** `sw.js` mit `self.skipWaiting()` im `install`
  und `self.clients.claim()` im `activate`, Cache v48. `app.js` lädt neu, sobald ein neuer
  Service Worker die Kontrolle übernimmt (`controllerchange`; erster Wechsel nach
  Erstinstallation übersprungen, spätere laden neu),
  und fragt beim Sichtbarwerden der App (`visibilitychange`) nach einem SW-Update —
  die iOS-PWA bleibt sonst im alten DOM stehen.
- **Herunterziehen zum Aktualisieren:** eigene Pull-to-Refresh-Geste in der installierten
  PWA (`display-mode: standalone`), Schwelle 80 px, Hinweis-Pille oben; kein Button.
  Im Browser-Tab bleibt die native Geste (`overscroll-behavior-y: contain` nur unter `html.pwa`).
- **Cache-Header:** alle Nicht-API-Antworten `Cache-Control: no-cache` (vorher nur `/` und `/sw.js`).
- Tests: `test_01413.py` neu, Versions-/Cache-Asserts, Version 0.14.13, SW-Cache v48.

## 0.14.12 — Submarke „einfach. vermieten."

- **Submarke neu (A-212):** „Meine Immobilien" ist überall „einfach. vermieten." —
  Login-Kopf, Desktop-Sidebar (`.obj`) und mobiler Kopf. Beide Punkte stehen in
  Logo-Gold (`span.punkt`), die Submarke bleibt kleingeschrieben (kein
  `text-transform:uppercase`, keine Sperrung), mobil 10 px statt 9 px.
- Text kommt aus einer Stelle: Helfer `submarke()` + `SUBMARKE = ["einfach", "vermieten"]`
  in `app.js` (statt dreier Literale).
- Tests: `test_01412.py` neu, `test_0131.py` (Punkt-Zähler 3 → 4, Submarken-Assert),
  Versions-/Cache-Asserts, Version 0.14.12, SW-Cache v47.

## 0.14.11 — Bezahldatum in der Buchungsliste vorn, Euro-Beträge bündig

- **Bezahldatum mobil sichtbar (A-211 a):** die Kleinzeile der Buchungsliste beginnt mit dem
  Datum (`30.11.2026 · Kategorie · Empfänger`) — Bezahldatum (`datum_zahlung`, ersatzweise
  Rechnungsdatum), bisher stand es hinten und wurde mobil abgeschnitten. Mobil bricht die
  Kleinzeile jetzt um (zwei Zeilen, keine Ellipse) statt weitere Angaben abzuschneiden.
- **Euro-Beträge bündig (A-211 b):** in allen `.year-values`-Tabellen enden alle Beträge an
  derselben Kante; der Pfeil der Link-Zahlen steht in einem festen Gutter (`.year-values dd`
  `padding-right:36px`, `position:relative`; `.zahl-link svg` absolut, `right:16px`, 14 px).
- Tests: `test_01411.py` neu, `test_01410.py`-CSS-Asserts angepasst, Versions-/Cache-Asserts,
  Version 0.14.11, SW-Cache v46.

## 0.14.10 — Kachel-Optik mobil, Fälligkeitstag zieht nach, WEG in einer Transaktion

- **Kachelzahlen mobil (A-208 b):** 15 px, `white-space:nowrap` — die Zahl bricht nie um. Nach
  dem Rendern und bei Größenänderung misst `zahlenKlein()` je Kachel-Leiste: passt eine Zahl
  nicht (`scrollWidth > clientWidth`), gehen alle Zahlen der Leiste auf 13 px (`.zahlen-klein`);
  gilt für Dashboard, Auswertungen und Buchungen.
- **Jahreswerte mobil (A-208 c):** der 72-px-Innenabstand rechts an `.year-values dd` entfällt,
  die Beträge sitzen mit normalem Kartenabstand (16 px) am rechten Rand.
- **Link-Zahlen (A-208 d):** in der Auswertungstabelle stehen Link-Zahlen in Textfarbe, dahinter
  ein goldener Rechtspfeil (Icon `pfeil`, 14 px) als „antippbar“-Zeichen; kein Unterstrich.
- **Fälligkeitstag (A-138):** ändert sich `faellig_tag`, schreibt `sollstellungen_erzeugen`
  (und `weg.soll_erzeugen`) das Fälligkeitsdatum auch in bestehende unbezahlte Zeilen nach.
- **WEG-Transaktion (A-114):** WEG anlegen/ändern, Einheit neu/ändern und `soll_erzeugen`
  laufen in einer Transaktion — bei Fehler keine Stammdaten ohne Soll-Zeilen.
- Tests: `test_01410.py` neu, Versions-/Cache-Asserts angepasst, Version 0.14.10, SW-Cache v45.

## 0.14.9 — Mini-Paket: Beleg-Puffer, Export-Vorbelegung, Saldo-Kachel, Monatsvorgang

- **Beleg-Puffer geleert (A-137):** `dateiFeld` in `p2.js` hat `el.dateiLeeren()` (Puffer leeren,
  Input leeren, neu zeichnen); Ausgabe- und Einnahme-Formular rufen es nach erfolgreichem Buchen
  auf — derselbe Beleg hängt nicht mehr an der nächsten Buchung.
- **Export-Felder vorbelegt (A-126):** Admin → Exporte zeigt von/bis mit dem laufenden Jahr
  (01.01./31.12.); das mobile Logo war bereits seit 0.13.1 ein Link.
- **Dashboard-Kachel „Saldo“ (A-206):** Kachel 1 zeigt den Saldo des laufenden Jahres
  (Einnahmen − Ausgaben), Detail „in diesem Jahr“, Link auf `#/auswertungen?jahr=<jahr>`,
  grün bei ≥ 0 / rot bei < 0. Die untere Jahres-Karte bleibt unverändert.
- **„Monatsvorgang“ statt „Turnus“ (A-207):** Kachel „Bestätigen“ zeigt fest „Monatsvorgänge“
  (kein Zähler, auch bei 0) — Dashboard und Buchungen; Listen-Tag „Turnus“ heißt jetzt
  „Monatsvorgang“.
- Tests: `test_0149.py` neu, `test_0131.py`/`test_0148.py` angepasst, Version 0.14.9, SW-Cache v44.

## 0.14.8 — Kleinkram mobil (A-203 a–h)

- **Touch-Höhe `summary`:** `details>summary { … min-height:40px }` — „Historie (N)“-Zeilen
  (26 px) und „Erster Zählerstand (optional)“ (38 px) sind jetzt ≥ 40 px hoch.
- **Kachel „Bestätigen“:** bei 0 nur die große „0“, der Kleintext entfällt (Dashboard und
  Buchungen).
- **AfA-Tabelle:** `tabindex="0"` + `aria-label` (Tastaturzugang zum Scrollbereich); der
  QuickCheck meldet `table.afa-tabelle` nicht mehr als Scroll-Container-Warnung.
- **Kontrast hell:** `--mut:#687672` → `#64716d` (4,80:1 auf `--paper`; axe `color-contrast`).
- **FAB in `<nav aria-label="Schnellaktion">`** (Landmark; Desktop blendet `.fab-nav` mit aus) —
  axe `region` sauber.
- **Buchungsfilter:** Desktop Zeile 1 = Jahr (fest 120 px) + von/bis rechts daneben, Zeile 2 =
  Richtung · Kategorien · Steuerarten · Status · WEG-Relevanz; mobil vier Paare (Jahr|Richtung ·
  Kategorien|Steuerarten · Status|WEG-Relevanz · von|bis) über `display:contents` + `order`.
  Jahr-Regler auf Auswertungen ebenfalls 120 px (`.year-picker select`).
- **Dropdown-Schrift mobil:** 13-px-Sonderregel im Buchungsfilter entfällt — überall 15 px wie
  auf Tickets.
- Tests: `test_0148.py` neu, `test_0130_filter_ui.py` auf die neuen Filterzeilen umgestellt.

## 0.14.7 — Safari-Farben (color-scheme), PWA-Kopf unter der Statusleiste

- **`color-scheme` deklariert:** `<meta name="color-scheme" content="light dark">` in
  `index.html`, `color-scheme:light` in `:root` und `color-scheme:dark` in
  `html[data-theme="dark"]` (`style.css`). Safari (Adaptive Dark Mode) dunkelt die helle
  Variante im Tab nicht mehr ab, weil die Seite ihr eigenes dunkles Theme nennt.
- **PWA-Kopf:** `.mHead` hat oben `padding:calc(14px + env(safe-area-inset-top))` — im
  Standalone-PWA (`black-translucent` + `viewport-fit=cover`) liegt die Statusleiste nicht
  mehr über Logo und Kopfknöpfen; die Kopfzeile deckt sie mit ab. Im Tab-Browser (Wert 0)
  unverändert.
- Tests: `test_0147.py` prüft Meta/CSS-Farben und das Kopf-Padding.

## 0.14.6 — Kachel „Bestätigen“, Aufklapper gestylt (Desktop + mobil)

- **Kachel-Label „Bestätigen“** statt „Zu bestätigen“ (Dashboard und Buchungs-Jahresansicht) —
  bricht mobil nicht mehr um. Der Status-Filter heißt weiter „Zu bestätigen“.
- **Aufklapper „alle anzeigen (N)“** bekommt `class="sek todos-mehr"` und die Regel
  `.todos-mehr { width:100%; margin-top:10px; min-height:44px; }` — volle Breite, Abstand zur
  Liste, Touch-Höhe 44 px (mobil und Desktop gleich betrachtet, Sören 26.12.2026).
- Tests: `test_0146.py` prüft Kachel-Label und Aufklapper-Klasse/-Regel.
## 0.14.5 — Anzeige: Einnahmen positiv, Farben, Dashboard-Liste

- **Betrag immer positiv:** der API-Anzeigebetrag (`betrag`) ist der absolute Wert — Einnahmen
  stehen ohne Minus da, die Richtung steht in `richtung` (auch bei Storno-Gegenbuchungen);
  `betrag_cent` (Kostensicht) und Export/Import bleiben unverändert. Die
  `replace("-","")`-Krücken im Frontend entfallen.
- **Farben in der Buchungsliste:** Einnahmen dunkelgrün, Ausgaben dunkelrot (eigene Tokens je
  Theme, hell `#1e6b3a`/`#a3261a`, dunkel `#7fc59a`/`#f0a08a`); Detail und Auswertung bleiben
  unverändert.
- **„Zu erledigen" zeigt alle offenen Posten:** Monatsvorgänge und alle unbezahlten Buchungen
  (auch ohne Fälligkeit), Sortierung nach Fälligkeit/Periode, ohne Datum ans Ende; max. 3
  Zeilen sichtbar, darunter ein Aufklapper „alle anzeigen (N)"/„weniger anzeigen" (bei ≤ 3
  kein Knopf). Der Link „alle anzeigen →" und die Zeile „alle Auswertungen" entfallen.
- **Kacheln jahr-übergreifend:** „Beglichen" und „Unbezahlt" verlinken auf alle Jahre
  (`jahr=alle`); „Zu bestätigen" bleibt unverändert.
- **Keine Pfeile:** die „→"-Pfeile an den Dashboard-Fußzeilen-Links entfallen.

## 0.14.4 — Status beim Ticket-Anlegen, Anhänge im Eintrag ändern

- **Neues Ticket:** Status ist im Formular wählbar und mit „neu“ vorbelegt (Sören 26.12.2026);
  die Auswahl geht beim Anlegen mit (`status` im multipart-Formular, Backend konnte das schon).
- **Eintrag ändern:** die vorhandenen Anhänge des Eintrags stehen im Formular mit „Endgültig
  löschen“ (gleicher Dialog wie im Ticket, Begründung Pflicht); die Liste wird nach dem Löschen
  lokal neu aufgebaut, offene Eingaben im Formular bleiben stehen.
- **Ticket bearbeiten:** zeigt nur noch die ticket-eigenen (losen) Anhänge — Eintrags-Anhänge
  werden am Eintrag gelöscht. Löschen läuft über `anhangEl` (Pflicht-Begründung, einheitlicher
  Dialog).
- **Dateifelder:** überall einheitlich „Dateien/Fotos hinzufügen“ (vorher „Dateien/Fotos wählen“
  bzw. „Anhang hinzufügen“).
- Shell-Cache v38 → v39.

## 0.14.3 — Datumsfilter vorbelegt mit dem Jahresbereich

- **Buchungsfilter von/bis:** ohne gesetzten Datumsfilter zeigen die Felder jetzt 1.1.–31.12. des
  gefilterten Jahres (bei mehreren Jahren den ganzen Bereich, bei „alle Jahre“ leer); Sören
  26.12.2026. Die Vorbelegung ist nur Anzeige — die Liste lädt weiterhin nach Jahr-Filter, erst
  eine geänderte Datumseingabe setzt den Zeitraumfilter (von/bis) und stellt das Jahr auf „alle“.
- **Theme-Umschalter im Menü (Darstellung):** Sonne/Mond im Pill waren gestaucht (Kreise 18×22 px
  statt rund). Ursache: `.themeSwitch>span { gap:14px }` (höhere Spezifität) überschrieb
  `gap:2px` der Pill, und die Kreise (`flex-shrink:1`) schrumpften; jetzt `:not(.themePill)`
  und feste Größen `flex:0 0 58px/22px/15px` — im Browser gemessen 22×22 rund, SVG 15×15
  (Sören 26.12., dritter Hinweis).
- Shell-Cache v37 → v38.

## 0.14.2 — Zahlungsstatus nur bezahlt oder unbezahlt

- **`n/a` entfällt:** `zahlung.bezahlt` kennt nur noch `ja` (Beglichen) und `nein` (Unbezahlt) —
  der Excel-Wert `n/a` („entfällt“) und die Auswertungs-Zeile „Ohne Zahlungsstatus“ gibt es nicht
  mehr (Sören 26.12.2026: „Es kann kein ‚ohne Zahlungsstatus‘ geben — bezahlt oder unbezahlt“).
  Migration 018 baut `zahlung` neu (CHECK ohne `n/a`, AUTOINCREMENT/Indizes bleiben) und setzt
  vorhandene `n/a`-Zeilen auf `nein` (Live: nur Einnahme #54 „(Restauszahlung Commerzbank)“,
  5.334,00 €, noch nicht geflossen); `schema.sql` trägt denselben CHECK (Neuanlage identisch).
  Der Excel-Import liest `n/a` als `nein`. Auswahl im Frontend nur noch Ja/Nein (Neue Buchung,
  Bearbeiten), „entfällt“-Labels raus. Shell-Cache v36 → v37.
- **Erhaltungsrücklage verbraucht** ist jetzt eine beglichene Ausgabe (`bezahlt='ja'`, zählt in
  „Ausgaben gesamt“, „Beglichen“ und `sofort_cent`); die Minderung des WEG-Topfes kommt allein vom
  Häkchen „mindert WEG-Topf“. Kein Zahlungsdatum (kein Geldabfluss), Steuerart Sofort bleibt zwingend.
- **Auswertung:** `sofort_cent` filtert nur `bezahlt='ja'`; der Darlehensrückfluss mindert den
  100K-Kredit unabhängig vom Zahlungsstatus (Auflage 2 bleibt — die Bank hat schon gemindert);
  `ohne_status_cent` entfällt aus Jahreswerten und Anzeige-Auswahl →
  „Ausgaben gesamt = Beglichen + Unbezahlt“. Gespeicherte Auswahlen mit `ohne_status` werden still ignoriert.

## 0.14.1 — Kosmetik Einnahmen-Aufschlüsselung

- **Einnahmen-Aufschlüsselung unter „Im Jahr“:** die Zeilen Küche, Stellplatz, Nebenkosten, Miete und
  Sonstiges zeigen nur noch den Betrag — der Zusatz „(N Zeilen)“ entfällt (irritierte bei 0 Zeilen und
  war inkonsequent, alle anderen Blöcke zeigen keine Zeilenzahl; Sören 26.12.2026). Die festen fünf Zeilen
  und `anzahl_zeilen` in der API `einnahmen_alle_aufschl` bleiben unverändert. Shell-Cache v35 → v36.
- **Buchungsfilter WEG:** der Text für „alles ausgewählt“ und der Knopf unten im Panel heißen wie das Feld
  „alle WEG-Relevanz“ (vorher „WEG keine Relevanz“); Sören 26.12.2026.

## 0.14.0 — Dritter Turnus: Kreditraten

- **Finanzierung am Objekt:** neuer Block „Finanzierung“ mit Darlehen-Datensatz je Kredit (Bezeichnung, Bank,
  Darlehensbetrag, Rate, Beginn, erste Rate, fällig am, Startwerte, Sollzins/Tilgungssatz, Zinsbindung, Laufzeit,
  Sondertilgung, Notiz); Anlegen, Bearbeiten (mit Grund) und Löschen mit Kaskadenvorschau direkt am Objekt.
- **Monatliche Kreditraten:** je Kredit und Monat entsteht eine Soll-Zeile (Soll = nur die Rate) und ein eigener
  Eintrag „Kreditrate …“ unter „Zu bestätigen“ (Dashboard-Kachel, Buchungsliste, Offen-Filter).
  `ueberfaellig` rechnet der Server (fällig < heute). Neue Monate erscheinen ohne Detail-Aufruf (Roll-forward beim Laden).
- **Bestätigen bucht zwei Ausgaben:** Zinsen (Kategorie Zinsen, Steuerart Finanzierung) und Tilgung (Kategorie Tilgung,
  Steuerart „keine“, nur wenn > 0), Namen „Zinsen/Tilgung {Kredit} {Monat}“, Empfänger = Bank, `quelle` bleibt leer
  (Kredit-Topf in der Auswertung zählt weiter korrekt). Teilzahlungen summieren sich; „Differenz akzeptieren“ mit
  Pflicht-Grund setzt das Soll auf gezahlt. Storno löst Zins- und Tilgungsanteil getrennt.
- **Fälligkeitstag nachziehen:** Änderungen an „fällig am“ ziehen unbezahlte, nicht manuelle Soll-Zeilen mit;
  ohne Änderung schreibt der Soll-Erzeuger keinen Verlaufseintrag mehr.
- **Suche:** neuer Treffertyp „Finanzierung“ (auch nach Bankumbenennung aktuell), Sprungmarke `?darlehen=`,
  Suchfeld erwähnt Finanzierungen.
- **MCP:** 8 neue Werkzeuge (`darlehen`, `darlehen_detail`, `darlehen_neu`, `darlehen_aendern`, `darlehen_loeschen`,
  `darlehen_offen`, `darlehen_soll_monat`, `darlehen_rate_bestaetigen`), Katalog 86; MCP-Löschen aktualisiert den Suchindex.
- **Vollexport:** Blätter „Darlehen“, „Darlehen-Sollstellungen“, „Darlehen-Zahlungen“.
- **Migration 017** (Tabellen `darlehen`, `darlehen_sollstellung`, `darlehen_zahlung`), läuft beim ersten Start automatisch.
- **Monatsprüfung:** `erste_rate`/`periode` auf gültigen Monat (01–12) geprüft.
- **SW-Cache** `reimora-shell-v35`.

## 0.13.3 — Ticketfilter korrigiert, Filtertests 26.12.2026

- **Ticketliste:** Ohne Statusauswahl („alle Status“) zeigt die Liste alle Tickets einschließlich erledigter und
  geschlossener, Kopf „Alle Tickets“ (vorher lud sie ohne Auswahl nur offene, `offen=true`). Der Link „alle offenen
  Tickets“ im Dashboard setzt jetzt den Statusfilter `neu,in Arbeit,wartet auf Antwort`.
- **Tickets-API `?kategorie=`:** filtert über `werteliste.text` statt der mit 0.11 entfernten Spalte
  `vorgang.kategorie` (API- und MCP-Filter waren mit SQL-Fehler kaputt; die App filterte lokal).
- **Endkunden-Validierung** (`scripts/validierung.py`): Filtermatrix Tickets und Buchungen — leer = alle, jede
  Option, Mehrfachauswahl, Zurücksetzen — plus API-Check `?kategorie=`.
- **Buchungsfilter WEG:** Feld heißt „alle WEG-Relevanz“ (wie „alle Jahre/Kategorien“); alle drei Optionen oder „alle“ → „WEG keine Relevanz“.
- **SW-Cache** `reimora-shell-v34`.

## 0.13.2 — UI-Abnahme 26.12.2026 (Sören)

- **Buchungsliste, Filterleiste (U-40):** Alle sechs Filter sind Mehrfachauswahl wie Kategorie/Steuerart/
  Status („alle Jahre“, „alle Richtungen“, „alle WEG“, „alle …“ unten im Panel); URL-Parameter
  `jahr=2026,2027` (ohne Parameter = Standardjahr, `jahr=alle` = alle Jahre; bei mehreren Jahren wird ohne
  `jahr` geladen und oben gefiltert), `richtung=Einnahme,Ausgabe`, neu `weg=erhoeht,mindert,ohne` mit den
  disjunkten Bezügen „erhöht Topf“ (Erhaltungsrücklage/Vorschuss WEG ohne Häkchen), „mindert Topf“
  (Häkchen) und „kein WEG-Bezug“; alte Links `topf=1` bzw. `weg_topf=1` werden abgebildet (beide zusammen
  → nur „mindert“). Optik: von/bis einzeilig neben dem Feld, Zeile 2 so hoch wie Zeile 1; WEG-Feld max.
  220 px statt volle Breite; Jahr 120 px.
- **Auswertungen:** Kachel und Admin-Hinweis heißen „WEG-Topf“ statt „WEG-Rücklagen“.
- **Dashboard „Zu erledigen“ (U-41):** dieselben Zeilen wie in der Buchungsliste — Monatsvorgänge mit Tag
  „Zu bestätigen“, Betrag und Knopf „Bestätigen“ (`monatsvorgangZeile`), offene Buchungen mit Betragsspalte
  und Knopf „Als bezahlt“ (`buchungZeile(…, "bezahlen")`). Der Ablauf „Als bezahlt markieren“ (Dialog mit
  Zahlungsdatum, `PUT bezahlt=ja`) ist als `alsBezahltMarkieren` aus dem Buchungsdetail herausgezogen und
  wird von Detail und Dashboard gemeinsam genutzt; `offeneMonatsvorgaenge` liefert `periode` für die
  Sortierung. Max. 5 Einträge und Sortierung nach Fälligkeit bleiben.
- **SW-Cache** `reimora-shell-v33`.

## 0.13.1 — Korrekturrunde: Lücken aus dem 0.13.0-Audit (25.12.2026)

- **Backend:** Verläufe neueste zuerst (L-08); Begründung überall optional — Storno, als bezahlt markieren,
  Person entfernen, Soll ändern, Löschen, Wertelisten (Q-4; MCP-Schemata verlangen sie weiter); Betrag im
  Bearbeiten über Feld `betrag` (Q-11: Euro-Text, Vorzeichen aus der Richtung; `betrag_cent` als Eingabe
  gesperrt; Storno-Paare und Vorgangsbuchungen ausgenommen); Häkchen „mindert WEG-Topf" verboten bei
  Ausgaben der Kategorie Erhaltungsrücklage (L-75 — würde doppelt zählen); Suche indexiert Soll-Zeilen
  (Link aufs Mietverhältnis) und Begründungen aus Verläufen (L-46/U-28); `/uebersicht` liefert
  `alle={bezahlt_cent, offen_cent}` über alle Jahre (Q-1); neue Auswertungs-API `einnahmen_alle_aufschl`
  mit festen Schlüsseln kueche/stellplatz/nebenkosten/miete/sonstiges auf Buchungsjahr-Basis (Q-6);
  AfA-Basis/„davon bezahlt" raus aus Auswertung, API und Export — stattdessen WEG-Topf-Zeilen
  (Bestand / Topf-Zufluss (Rücklage + Vorschuss) / Topf-Minderung (Häkchen), Q-7); Wertelisten-Änderungen
  (neu/umbenennen/löschen) mit Begründung im Verlauf, `/verlauf` kennt `werteliste` und `sollstellung`
  (L-12/L-46); MCP: `zahlungen`-Werkzeug mit Filtern richtung/bezahlt/topf/von/bis (L-81), `vorgang_neu`
  mit Richtung `ein|aus` (Q-9).
- **Frontend:** Dashboard zeigt Gesamtsicht über alle Jahre — Kacheln „Beglichen"/„Unbezahlt" aus
  `/uebersicht.alle`, Links ohne Jahr-Parameter (Q-1); untere Karte nur aktuelles Jahr mit
  Einnahmen · Ausgaben · Saldo, keine Grafik (Q-2); Todo-Sortierung nach Fälligkeit/Periode (L-25);
  „alle anzeigen →" kontextabhängig (L-26). Buchungsliste: Kacheln folgen Jahr/Kategorie/Steuerart/
  Richtung/WEG-Topf/Zeitraum, Status ist die Kachelachse (L-30); Monatsvorgänge bleiben bei allen
  Filtern außer Status sichtbar (L-29); von/bis starten leer, Zeitraum verdrängt den Jahr-Filter (Q-12/
  L-88) mit sichtbarer Beschriftung; kurze Filter-Labels (L-87), Rohwerte im Dropdown übersetzt (L-86);
  Statusbegriffe Beglichen/Unbezahlt/Zu bestätigen/Storniert auch in Soll/Ist und WEG (Q-5/L-01).
  Tickets: Status-Mehrfachfeld (L-49), Kontakt-Filter alle/mit/ohne (L-50), Filterleiste über der
  „Suche" (L-48), Placeholder „Filtern …" (L-55), Shortcut „als erledigt markieren" (L-52), Richtung
  im Anlegen und Bearbeiten (Q-9/L-47), Abbrechen verwirft (L-54), Anhänge im Eintrag-Bearbeiten (L-53).
  Detailseiten: Stornieren/Löschen/Ticket löschen/WEG löschen/Objekt/Kontakt/MV löschen oben rechts in
  der Titelzeile (L-10); „Historie" einheitlich klappbar statt „Verlauf" (L-09); Info-Karten bei Objekt,
  Kontakt und WEG (L-11/L-69); WEG-Stammdaten (Bezeichnung/Anschrift/Beginn) bearbeitbar (L-70);
  AfA-Reihe als Tabelle Jahr · AfA Wohnung · AfA Küche · Restwert · Hinweis (Q-8/L-66); „Fällig am"
  in der Zeile änderbar (L-67); Rückstand nur bei Warnung (L-72); „Mieteingang bestätigen" unter der
  Monatswahl (L-71); Daten-Unterseiten mit eigenen Unterzeilen (L-02); Zähler Singular/Plural und
  rechts in der Kopfzeile (L-03/L-04). Einnahme-Formular: „von (wer gezahlt hat)" nach empfaenger
  statt quelle, Beleg- und Ticket-Feld, eigene Vorlagen und Vorbelegung aus der letzten Einnahme
  (L-06/Q-3/L-58/L-62); Ausgabe-Vorlagen gefiltert auf Ausgaben, `katPruefen()` nach jeder Übernahme,
  „Vorlage leeren" setzt den Select zurück, angefasst zählt Betrag/Rechnungsnr./WEG-Topf (L-59);
  Vorschuss-WEG-Hinweis auf 0.13.0-Optik (L-60); Hinweis „nicht steuerrelevant" auch im Mieteingang
  (L-61). Datei-Auswahl sammelt mehrere Auswahlen statt zu ersetzen (L-07); Monatsvorgang-Zeile im
  Buchungszeilen-Layout mit Betragsspalte und sichtbarem „Bestätigen" (L-33); Abbrechen in
  WEG-/Mieteingang-Bestätigung und Admin-Hinzufügen (L-14); „… erfassen" einheitlich (L-13); keine
  h2-Dopplung bei Mieteingang/WEG-Zahlung (L-68); Steuer-Block zeigt genau die fünf Werte (L-42);
  Einnahmen-Aufschlüsselung unter „Im Jahr" (Q-6/L-37); Theme-Label zeigt das Ziel-Theme (L-20),
  Marke „Reimora." mit Gold-Punkt und Submarke „Meine Immobilien" (L-17/L-18/L-19), Hauptlink „Daten"
  auf die Übersicht (L-21); SW-Cache `reimora-shell-v32`.

## 0.13.0 — UI- & Funktions-Challenge: kostenwirksam entfällt, ein WEG-Topf, Steuerrelevanz an der Kategorie, Querschnitts-UI (25.12.2026)
- **Migration 014 (`user_version` 14):** Spalte `kostenwirksam` entfernt (Tabellen-Neubau `zahlung`,
  `db._nach_014`, Fremdschlüsselprüfung danach) — Kosten = `richtung='Ausgabe'`, Einnahmen =
  `richtung='Einnahme'`. Tabelle `ruecklage_bewegung` (leer) und Werteliste `ruecklage_art` gestrichen;
  Flag `steuerrelevant` an der Werteliste `zahlung_kategorie` (Miete/Stellplatz/Nebenkosten/Küche = ja,
  Darlehensrückfluss/Vorschuss WEG/Sonstiges = nein, im Admin pflegbar); `gilt_fuer` umgestellt
  (Erhaltungsrücklage → ausgabe, Vorschuss WEG → beide).
- **Ein WEG-Topf:** Topf = Erhaltungsrücklage (betragsrichtig positiv, Altdaten negativ) + Vorschuss WEG
  − Ausgaben und Einnahmen mit Häkchen „mindert WEG-Topf“ (betragsrichtig; Storno-Paare heben sich auf);
  Hausgeld zählt nicht. Häkchen gilt für beide Richtungen; „Erhaltungsrücklage verbraucht“ mindert nur über
  das Häkchen. Neue Werte `weg_topf_cent` (Bestand = Topf), Zufluss/Minderung je Jahr; `ruecklage_bestand_*`
  und manuelle Bewegungen entfallen.
- **WEG-Turnus zweizeilig (A3):** „Hausgeld {Einheit} {Monat}“ (Hausgeld ohne Rücklagenanteil, Sofort) und
  „Erhaltungsrücklage {Einheit} {Monat}“ (positiv, steuerart `keine`); Turnus- und Vorschuss-Buchungen tragen
  kein Häkchen (Auflage 1); Vorschuss-Rückzahlung = Einnahme mit Häkchen.
- **Steuerrelevanz über das Kategorie-Flag:** `einnahmen_cent` zählt nur steuerrelevante Einnahmen
  (Zuflussjahr), neu `einnahmen_alle_cent`/`einnahmen_alle_je_kategorie` für Kachel und Aufschlüsselung;
  Dashboard/Kachel „Einnahmen“ zeigt alle. Einkünfte und berechnete AfA-Kacheln entfallen; AfA nur Tabelle
  am Objekt plus AfA Gebäude/AfA Küche im Steuer-Abschnitt. Kredit-100K zieht die Restauszahlung weiter
  über die alte D34-Logik ab (Auflage 2).
- **Jahreswerte neu:** `gesamt_cent` = alle Ausgaben, `bezahlt_cent`/`offen_cent` je Zahlungsstatus der
  Ausgaben, neue Zeile `ohne_status_cent` (n/a), `hausgeld_cent`, `einnahmen_alle_cent`; Anzeige-Gruppen
  „Im Jahr <Jahr>“ / „Kumuliert bis <Jahr>“ / „Steuer“ / „WEG-Topf“.
- **Buchungsliste:** Zeitraumfilter von/bis (wirkt auf COALESCE(datum_zahlung, datum_rechnung, faellig),
  Zeilen ohne Datum fallen raus), `topf=1` = Topf-Menge (Kategorie Erhaltungsrücklage/Vorschuss WEG oder
  Häkchen), Jahr „alle“; „Selbst filtern“/`filter_werte` und der `filter`-Parameter entfallen.
- **„Rücklagen pflegen“ entfernt:** UI, `/api/ruecklage*`, `app/ruecklage.py`, MCP-Werkzeuge
  `ruecklage_bewegung*` (MCP 82 → 78), Werteliste, Export-Blatt „Ruecklage“, Lösch-Kaskade.
- **Querschnitts-UI:** Statusbegriffe Beglichen/Unbezahlt/Zu bestätigen (`--paid` auf schlichtes Grün),
  inhaltliche Untertitel statt Datumszeile auf allen Seiten, Detailseiten mit Titel = Eintragsname und
  Untertitel = Kontext, Suche ohne Knopf (Live-Suche beim Tippen), einheitliche Dropdown-Filterleiste
  (Buchungen: Richtung, Jahr mit „alle“, Status inkl. „Zu bestätigen“, WEG-Topf als ein Dropdown, von/bis),
  Tickets mit Kontakt-Mehrfachfilter inkl. „ohne Kontakt“, Kacheln zählen Monatsvorgänge in „Zu bestätigen“,
  Dashboard-Todo-Liste (Monatsvorgänge und unbezahlte Buchungen nach Fälligkeit, max. 5), Monatsvorgänge als
  Shortcut mit „Bestätigen“ rechts, „neu aus Buchung“ statt „aus dieser Buchung neu anlegen“,
  „von“ statt „Quelle“ in Formularen, Hinweis „nicht steuerrelevant“ in Zeile/Detail/Einnahme-Formular,
  Bearbeiten mit optionaler Begründung, Ticket-Bearbeiten mit Titel/Kategorie/Beschreibung und
  Anhängen (hinzufügen und löschen), Mieteingang als Monatsmaske über „Mieteingang bestätigen“,
  Vorlagen belegen alle Details vor (Betrag, Rechnungsnr., WEG-Topf, Notiz), Mietverhältnis-Detail ohne
  laufenden „ändern“-Knopf. Export-Block nur im Admin; „Erhaltungsrücklage pflegen“ weg.
- **Exporte:** Jahresblätter = Ausgaben; Blatt „Einnahmen“ nur steuerrelevante Kategorien; Steuer-Block
  „Einnahmen (steuerrelevant) · Finanzierung · Sofort · AfA Gebäude · AfA Küche“; Vollexport ohne
  kostenwirksam-Spalte und ohne Blatt „Ruecklage“.
- **Golden 2026 (App ist führend):** Ausgaben 361.035,02 (alle Ausgaben; +840 Vorschuss, +5.334
  Restauszahlung), bezahlt 267.219,02, Finanzierung 6.617,15, Sofort 411,87, AfA 434.063,80/518.879,80,
  Kredit-Rest 0,00, WEG-Topf 881,08, Eigenkapital 11.535,02/82.623,50, 2025 bezahlt 176.588,48.
  SW-Cache v30, MCP 78 Werkzeuge.

## 0.12.0 — Steuer: Objekt-Steuerangaben, AfA, Einnahmen/Einkünfte, Rücklage-Verbrauch, Regel-Fixes (24.12.2026)
- **S1 Objekt-Steuerangaben (Migration 013, `user_version` 13):** optionale Felder `bodenwert_cent`
  (auch `bodenwert` als Euro-Text), `afa_beginn` (JJJJ-MM), `afa_methode` (linear|degressiv),
  `afa_wechsel_jahr` (nur degressiv, Startjahr bis Startjahr+32) am Objekt; AfA nur an einem Objekt
  (`zahlung` trägt keine Objektzuordnung). `steuerjahr_herkunft` bekommt den dritten Wert `regel`
  (Tabellen-Neubau `zahlung` über `_tabelle_neubau`, Fremdschlüsselprüfung nach dem Neubau).
  MCP-Schemas `objekt_neu`/`objekt_aendern` um die Felder erweitert, `objekt_detail` liefert den
  Block `steuer` mit (keine neuen Werkzeuge, MCP bleibt 82).
- **S2 AfA-Engine (`app/afa.py`, Rechengröße — keine Tabelle, keine Buchung):** Gebäude-Basis =
  Summe `AfA Wohnung` (status aktiv, inkl. offener Raten) − Bodenwert; linear 3 %, degressiv 5 %
  vom Restwert, 33 AfA-Jahre ab Startjahr (Startjahr anteilig 13 − Startmonat von 12), Wechsel
  degressiv → linear = Restwert ÷ Restnutzungsdauer, letztes Jahr nimmt den Rest; nachträgliche
  AK (`zahlung.jahr` > Startjahr) prospektiv mit Hinweis. Küche linear über 120 Monate ab der
  ersten bezahlten `AfA Küche`-Zahlung (Q4; Hinweis auf Berater-Abgleich im Objekt-Detail).
  Degressiv ohne Wechsel endet nach 33 Jahren mit Restwert + Hinweis und `empfohlenes_wechsel_jahr`.
  Neue Jahreswerte `einnahmen_cent` (Zuflussjahr, mit `einnahmen_je_kategorie`),
  `afa_wohnung_cent`, `afa_kueche_cent`, `afa_gesamt_cent`, `einkuenfte_cent` und Anzeige-Gruppe
  „Steuer“ (erscheint bei Bestandsinstallationen automatisch, keine Auswahl nötig).
- **S3 „Erhaltungsrücklage verbraucht“:** neue Buchungskategorie (Schlüssel
  `ruecklage_verbraucht`); Ausgabe, zwingend `steuerart='Sofort'`, `bezahlt='n/a'`, kein
  Zahlungsdatum, `steuerjahr` bleibt NULL — der Betrag (Sörens Anteil laut WEG-Mitteilung,
  `datum_rechnung` = Datum der Verausgabung) mindert `ruecklage_bestand_cent` und erscheint als
  `ruecklage_verbraucht_jahr_cent` in der Gruppe „WEG-Topf und Rücklage“; `sofort_cent` zählt
  `bezahlt IN ('ja','n/a')`. Prüfung beim Anlegen und Ändern (Kategorie/Steuerart/bezahlt).
- **S4 Regel-Fixes:** `zinsen_cent`/`tilgung_cent`/`ruecklage_cent` und der Darlehensrückfluss
  filtern auf `bezahlt='ja'` und vergleichen über `kategorie_schluessel` (A-124). 10-Tage-Regel
  (§ 11 Abs. 1 Satz 2 EStG): bei regelmäßig wiederkehrenden Zahlungen (miete, nebenkosten,
  hausgeld, zinsen, versicherung) mit Fälligkeit im Gegenfenster belegt die App `steuerjahr`
  automatisch vor (`steuerjahr_herkunft='regel'`, automatischer Grund), Antworttext erklärt
  Vorschlag; ohne Fälligkeit/Einmalzahlung nur Hinweis. Änderungen an Datum/Fälligkeit/Kategorie
  rechnen den Vorschlag neu (auto/regel), eine Handentscheidung (`manuell` mit Grund) bleibt
  stehen.
- **S5 UI:** Objektformular Abschnitt „Steuer (optional)“ (Bodenwert, AfA-Beginn, Methode,
  Wechseljahr); Objekt-Detail Block „Steuer“ (Basis, Reihe Jahr/AfA/Restwert, Hinweise);
  Auswertungsseite Gruppe „Steuer“ mit Einnahmen-Aufschlüsselung je Kategorie und
  Einkünfte-Erläuterung; Buchungsformular stellt bei „Erhaltungsrücklage verbraucht“ Sofort/n-a
  ein (Hinweiszeile); Steuerjahr-Wahl zeigt Backend-Texte (Vorschlag übernehmen / beim
  Zahlungsjahr bleiben).
- **S6 Export:** Blatt „Einnahmen“ filtert nach Zuflussjahr
  (`COALESCE(steuerjahr, Jahr(datum_zahlung))`), wie `einnahmen_cent`; unter dem bestehenden
  Block je Jahr neu „Steuer <jahr>“ (Einnahmen, AfA berechnet, AfA gesamt, Einkünfte; nur bei
  Wert ≠ 0). Excel-Spiegel (A–N, Summen, Import-Stoppzeile) unverändert.
- Migration 013 auf Kopie der echten DB geprüft (v12 → v13, Summen identisch,
  `foreign_key_check` 0); Golden-Zahlen 2025/2026 unverändert; SW-Cache `reimora-shell-v29`;
  Version 0.12.0.

## 0.11.1 — A-124: umbenannte Buchungskategorien brechen keine internen Pfade mehr (24.12.2026)
- **Schlüssel statt Text (Variante a):** Mieteingang-Formular (erfassung), „Mieteingang bestätigen“
  (core) und WEG-Zahlung (weg) legen ihre Buchungen mit `kategorie_schluessel` (miete, hausgeld)
  an — aufgelöst über `wertelisten.standard`, fehlt der Schlüsselwert gilt der erste Eintrag
  alphabetisch. Auch die negative Ausgabe-Prüfung („nur bei Erhaltungsrücklage“) vergleicht jetzt
  den Schlüssel statt des Texts.
- **Liste statt Fehler:** `?kategorie=` mit unbekanntem Text (umbenannt, alte Links/Bookmarks)
  liefert eine leere Buchungsliste statt 422.
- **API:** Buchungszeilen liefern `kategorie_schluessel` mit; das Frontend wählt das Icon und
  erkennt die Mieteingangs-Anzeige über den Schlüssel (kein festes „Miete“/„Reparatur“ im JS);
  „Reparatur“ bekommt dafür den Seed-Schlüssel `reparatur`.
- importer.py unangetastet (toter Code, kein Import-Weg).
- Service-Worker-Cache `reimora-shell-v28`; Version 0.11.1; Golden-Zahlen unverändert.

## 0.11.0 — Admin-Unterseiten, Wertelisten, Auswertungsfilter, Buchungsjahr (24.12.2026)
- **W0 Admin-Unterseiten:** `#/admin` = Betrieb (Läufe, Exporte, DB-Abzug), `#/admin/einstellungen`
  = Einstellungen (Auswertungen-Anzeige, Wertelisten); „Dump“ heißt in der Oberfläche überall
  „DB-Abzug“ (Dateinamen und API-Pfade bleiben). „Miete fällig am“ entfällt als Einstellung
  (`GET/PUT /api/einstellungen/faelligkeitstag` entfernt, MCP `faelligkeitstag_setzen` weg) —
  der Fälligkeitstag steht am Mietverhältnis, Vorbelegung neuer Mietverhältnisse ist fest 1.
- **W1 Wertelisten (Migration 012, `user_version` 12):** sieben pflegbare Listen in der Tabelle
  `werteliste` (Kontakt-Rolle, Ticket-Kategorie, Eintrag-Art, Vertragsart, Zähler-Einheit,
  Buchungskategorie, Rücklagenart); Speicherung als `*_id`, Anzeige/API/Export bleiben Text,
  alphabetisch, kein Schutz einzelner Werte, Umbenennen auch benutzte, Löschen nur unbenutzte,
  letzter Eintrag bleibt. Buchungskategorie mit „gilt für“ (ausgabe/einnahme/beide); die Logik
  (Miete, Vorschuss WEG, Hausgeld, Rücklage) prüft interne `schluessel`. Umbenennung
  „Nebenkosten-VZ“ → „Nebenkosten“ überall; Rücklagenarten ohne „Korrektur“, „Zuführung“ →
  „Einzahlung“. Pflege per Oberfläche und MCP (`wertelisten`, `werteliste_neu`,
  `werteliste_umbenennen`, `werteliste_loeschen`); MCP-Katalog 83.
- **W2 Auswertungen:** Anzeige der beiden Jahreswert-Blöcke konfigurierbar
  (`GET/PUT /api/einstellungen/auswertung`, fehlt/leer = alles); „Selbst filtern“ mit Kategorien
  (Mehrfachauswahl) und von/bis, Aufschlüsselung je Kategorie — Filterzustand nur in der URL.
- **W3 Abbrechen-Rückfrage:** überall dort, wo Formulare weggeklickt werden (Buchung, Ticket,
  Eintrag, Objekt, Kontakt, Mietverhältnis, Ereignis, Zähler, Zählerstand, Vertrag,
  Rücklagen-Bewegung) fragt „Abbrechen“ nur nach, wenn ein Feld geändert wurde.
- **W4 Buchungsjahr (A-109):** das Jahr folgt immer dem Zahlungsdatum; von Hand nur im
  Bearbeiten mit Pflicht-Grund (`jahr_manuell`), keine Markierung in Liste/Detail.
- **W5 Zahlen als Links:** Auswertung und Übersicht verlinken jede filterbare Zahl auf ihre
  gefilterte Buchungsliste (AfA, Finanzierung, Sofort, Zinsen/Tilgung, Rücklage, WEG-Topf,
  bezahlt/offen); neuer Filter „nur mindert WEG-Topf“ (`?weg_topf=1`, Checkbox in der
  Buchungsliste).
- **W6 Kennzeichen:** Buchungsliste/Detail markieren Turnus-Buchungen („Turnus“), offene
  Monatsvorgänge „zu bestätigen“.
- **W7 Mieteingang-Race-Fix:** „Mieteingang bestätigen“ liest die Ist-Summen innerhalb der
  Schreibtransaktion neu und wiederholt alle Prüfungen (gezahlt < ist, > Soll ohne akzeptiert,
  Haken weg bei gezahlten Zeilen).
- **W8 mobil:** die schwarzen „… erfassen“-Knöpfe im Titel entfallen (der FAB macht dasselbe);
  die drei Betrag-Kacheln schneiden bei ≤ 420 px nicht mehr ab.
- **W9 mobil:** im Kopf rechts neben dem Dark/Night-Knopf Lupe (→ Suche) und Zahnrad (→ Admin);
  die Knöpfe „Suche“/„Admin“ in der Daten-Übersicht entfallen.
- Service-Worker-Cache `reimora-shell-v27`; Version 0.11.0 in config.py/config.yaml/Tests;
  Golden-Zahlen unverändert.

## 0.10.4 — Fixes aus dem Diff-Review A-110 (24.12.2026)
- **N1:** Mieteingang lehnt „Haken weg“ auf Zeilen mit Zahlungen oder Soll 0 ab (wie WEG 0.10.2);
  unberührte Zeilen bleiben erlaubt.
- **N2:** „gezahlt €“ ist der insgesamt gezahlte Betrag des Monats; gebucht wird die Differenz zu den
  bereits zugeordneten Beträgen (Buchung = Zuordnung = `gezahlt − ist`), „gezahlt < ist“ und
  „gezahlt > Soll ohne akzeptiert“ sind Fehler; Maske: „gezahlt € (gesamt)“ + Hinweis.
- **N3:** Ereignis „Jahresabrechnung“ am WEG erlaubt (war in `ARTEN_WEG`, wurde aber abgewiesen);
  am Objekt weiter abgelehnt; `anpassung` nur am Mietverhältnis.
- **N4:** Buchungssuche in der Buchungsliste nutzt `x.zahlung.*` (Wrapper-Fehler seit 0.10.0 —
  normale Buchungen wurden nicht gefunden, U-05).
- **N5:** WEG-Detailseite: `zeigeEreignis` statt `zeigeEreign` (ReferenceError beim Rendern).
- **N6:** WEG-Ereignis: `ab` ist nur bei „Wirtschaftsplan“ required (verstecktes Pflichtfeld blockierte
  das Absenden).
- **N7:** „Mieteingang bestätigen“-Link am Mietverhältnis folgt dem gewählten Monat.
- Service-Worker-Cache `reimora-shell-v26`; `user_version` 11, MCP 79, Golden-Zahlen unverändert.

## 0.10.3 — Anzeige-Fix: doppeltes Eurozeichen in der Buchungsansicht (24.12.2026)
- **Anzeige-Fehler:** `euro()` (p4.js) liefert das „ €“ selbst; `app.js` hängte in vier Vorlagen
  noch eins an (B3-Positionen, „nicht zugeordnet: …“ und die WEG-Zeile „gezahlt X von Soll Y“) —
  angezeigt wurden z. B. „299,00 € €“. Die vier überzähligen Zeichen sind entfernt; neuer
  statischer Test verbietet „ €“ direkt nach einem `euro(...)`-Aufruf in allen JS-Dateien.
- Service-Worker-Cache `reimora-shell-v25`; Backend, API, Migration, Daten und Golden-Zahlen
  unverändert (`user_version` 11, MCP 79).

## 0.10.2 — Prüfung 0.10.1: bezahlte Einheit in der WEG-Zahlungsmaske, gezahlt-Zeile im Buchungsdetail (24.12.2026)
- **N1 (Blocker, Geldfehler):** Die WEG-Zahlungsmaske sendet bereits voll bezahlte Einheiten nicht mehr mit (`haken:false` löste sonst „Haken weg“ aus: ohne Notiz 422 für die ganze Buchung, mit Notiz Soll still auf 0 trotz gezahlter Beträge). Backend lehnt „Haken weg“ auf Zeilen mit vorhandenen Zahlungen oder Soll 0 grundsätzlich ab (Storno macht die Zeile wieder offen).
- **N2 (B5 nachgezogen):** Das Buchungsdetail einer WEG-Zahlungsbuchung zeigt „gezahlt X von Soll Y (davon Rücklage … von …)“ — `GET /api/zahlungen/{id}` liefert bei Verknüpfung ein `weg`-Objekt (Einheit, Periode, Soll- und gezahlt-Summen), die Ansicht nur dann die Zeile. Keine neue Route, kein neues Werkzeug.
- Service-Worker-Cache `reimora-shell-v24`; `user_version` bleibt 11, MCP-Katalog bleibt 79.

## 0.10.1 — Nachbesserung Block B: Buchungsansicht Miete, WEG-Teilzahlung, Soll-Feld (24.12.2026)
- **B3/U-34: Buchungsansicht für Mieteingänge:** Einnahme-Buchungen der Kategorie Miete zeigen die Positionen aus den Zuordnungen (Soll-Art mit gezahltem Betrag) und „Datum Zahlung“; Steuerart, Rechnungsnummer, Fälligkeit und die WEG-Topf-Zeile entfallen dort, die Textzeile „Zugeordnet: …“ wird durch den Positionen-Block ersetzt. Nicht zugeordneter Rest erscheint als Hinweiszeile „nicht zugeordnet: X €“ — kein Fehler. Alle anderen Buchungen bleiben unverändert.
- **B5: WEG-Teilzahlung:** Migration 011 ersetzt `bezahlt_hausgeld_id`/`bezahlt_ruecklage_id` auf der WEG-Sollstellung durch die Zuordnungstabelle `weg_zahlung` (Bestandszahlungen aus 0.10.0 werden übernommen). Ohne „Differenz akzeptiert“ bleibt der Monat bei gezahlt < Soll offen (Rest = Soll − Σ gezahlt, mehrere Teilzahlungen summieren sich); die Monatsansicht zeigt „gezahlt X von Soll Y“, Überzahlung je Komponente bleibt ein Fehler. Storno entfernt die `weg_zahlung`-Zeile (Monat anteilig oder ganz offen), A7-Sperre erkennt WEG-Buchungen (auch Teilzahlungen) über `weg_zahlung`; Vollexport-Blatt WEG-Sollstellungen zeigt gezahlt-Summen statt Buchungs-IDs.
- **B2/U-32: Soll-Feld in der Mieteingang-Monatsansicht:** je Position lässt sich das Soll mit Grund ändern (PUT `/sollstellungen/{id}`, manuell=1, Verlauf) — vorher nur „gezahlt“ und „Differenz akzeptiert“.
- Service-Worker-Cache `reimora-shell-v23`; `user_version` 11; MCP-Katalog unverändert (79).

## 0.10.0 — Monatsvorgänge: Mieteingang bestätigen, WEG-Zahlung, WEG-Eintrag (Block B, 24.12.2026)
- **Soll-Zeilen nur einen Monat im Voraus (B1/U-31):** Erzeugungshorizont ist laufender + Folgemonat (statt 11 Monate); überzählige künftige Zeilen ohne Zuordnung und ohne manuelle Änderung werden ausgeblendet.
- **Monatsvorgang „Mieteingang bestätigen“ (B2/U-29/U-32/U-33):** je Monat eine Ansicht der vier Soll-Positionen mit Haken, gezahlt-Betrag (Vorbelegung Soll), „Differenz akzeptieren“ (Soll = gezahlt, manuell=1, Grund) und Haken weg (Soll 0 mit Grund, „schuldet es nicht“). Bestätigen legt eine Einnahme-Buchung über die Summe an und ordnet die Positionen in derselben Transaktion zu; Teilzahlung ohne Haken in der Checkbox lässt den Rest offen. Steuerjahr folgt dem Zahlungsdatum.
- **Soll-Zeile nachträglich ändern (U-33):** „Differenz akzeptieren“ (nur bei schon gezahltem Teilbetrag) setzt Soll = gezahlt; „zurück“ stellt den Vertragswert wieder her (manuell=0).
- **Vorschlag Zuordnung in der Buchung (U-27):** zeigt alle offenen Soll-Zeilen des Zahlungsmonats — auch nach Teilzuordnungen, jede mit „bestätigen“ plus „alle bestätigen“ und Zähler „zugeordnet X von Y“.
- **WEG-Eintrag wie ein Mietverhältnis (B4/U-35):** Stammdaten (Bezeichnung, Anschrift, Verwaltung, IBAN/BIC, Zeitraum) mit Einheiten (Wohnung/Tiefgarage, Nummer, Anteil in Tausendsteln — nur speichern/anzeigen, Hausgeld und darin enthaltene Rücklage), eigener Seite unter Daten → WEG, Suche, Vollexport (Blätter WEG, WEG-Einheiten, WEG-Sollstellungen) und Lösch-Kaskade.
- **WEG-Ereignisse mit Wirkung (B4/U-36):** Jahresversammlung, Verwalterwechsel (schreibt Verwaltung/IBAN/BIC/Kontoinhaber mit alt→neu in den Verlauf), Wirtschaftsplan (neue Werte ab Monat; unbezahlte, nicht manuelle Soll-Zeilen werden angepasst, bezahlte bleiben — Abweichung wird gemeldet, Rückdatierung wirkt nur auf Unbezahltes), Jahresabrechnung, Sonderumlage, Sonstiges. Bestehende Objekt-Ereignisse bleiben unangetastet.
- **Monatsvorgang „WEG-Zahlung bestätigen“ (B5):** je Einheit eine Zeile mit Haken, Hausgeld und darin enthaltener Erhaltungsrücklage (Vorbelegung Soll, „Differenz akzeptieren“ wie beim Mieteingang, Haken weg = 0 mit Grund). Bestätigen legt zwei Buchungen an — Hausgeld (Ausgabe, Sofort) und negative Gegenzeile Erhaltungsrücklage (mindert Sofort, nicht den WEG-Topf) — und verknüpft beide auf der WEG-Sollstellung. Storno einer der Buchungen löst die Verknüpfung (beide IDs), der Monat gilt wieder als offen; Löschen kaskadiert die Zuordnungen und setzt die Verknüpfung auf NULL.
- **Vorgangsbuchungen gesperrt (A7/B5):** bezahlt, Zahlungsdatum und Kategorie lassen sich an Buchungen aus Mieteingang/WEG-Zahlung nicht mehr ändern (Backend und Formular) — Korrektur über den Monatsvorgang oder Storno.
- **Offen zeigt Monatsvorgänge (B2/B5):** der Offen-Filter der Buchungsliste listet offene Mieteingangs- und WEG-Monate als eigene Einträge; die Kachel „Offene Posten“ zählt sie mit, das Dashboard weist auf offene Monate aus vergangenen Monaten hin.
- **Verlauf in der App (B6):** Änderungshistorie über `GET /api/verlauf` an Mietverhältnis, Objekt, Kontakt, WEG (Buchung und Ticket hatten sie schon).
- **MCP (B7):** wege, weg_detail, weg_neu, weg_aendern, weg_einheit_neu, weg_einheit_aendern, weg_loeschen, weg_einheit_loeschen, mieteingang_offen, mieteingang_monat, mieteingang_bestaetigen, weg_monate_offen, weg_soll_monat, weg_zahlung_bestaetigen; ereignis_neu bekommt weg_id und die WEG-Arten/Wirkungen.
- Migration 010 (ereignis um weg_id und WEG-Arten erweitert, Neubau der Tabelle wie 008 mit ausgesetzten Fremdschlüsseln); Service-Worker-Cache `reimora-shell-v22` (neues `p6.js`).

## 0.9.4 — Georgia raus: Seitentitel auf der System-Sans (A9/D-23, 24.12.2026)
- **`.page-title` und `.login h1`** nutzen die System-Sans des body (`-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif`) statt Georgia — 700, 34 px, `letter-spacing:-.02em`, keine Webfont. Der Kommentar „Serif nur hier“ entfällt.
- Service-Worker-Cache `reimora-shell-v21`; Backend, MCP und Berechnungen unverändert.

## 0.9.3 — UI-Abnahme 2, Block A: Fehler und kleine Bedienung (24.12.2026)
- **Daten mobil erreichbar (U-19/A1, Blocker):** Tabbar-Punkt „Daten“ führt auf `#/daten` mit Bereichs-Übersicht (Mietverhältnisse, Objekte, Kontakte, Handwerker + Suche/Admin); Unterseiten wie gehabt, Tab „Daten“ bleibt auf Unterseiten aktiv. Desktop-Sidebar unverändert.
- **FAB kontextbezogen (U-20/A2):** Dashboard/Buchungen/Auswertung → Buchung erfassen, Tickets → Ticket erfassen, Daten-Unterseiten → passendes Anlegen (`?neu=1`); auf Detailseiten und der Daten-Übersicht ist der FAB aus.
- **„Vorlage leeren“ stellt das leere Formular wieder her (U-25/A3):** Verwendung/Empfänger leer, Kategorie Reparatur, Steuerart Sofort, `angefasst` geleert, Vorlage-Hinweis weg.
- **Häkchen „Steuerart stimmt“ entfällt (U-26/A4):** Label wieder „Steuerart“, der Dropdown-Wert gilt.
- **Wortlaut (U-30/A5):** Status-Zeile im Buchung-Detail entfällt; `n/a` heißt „entfällt“.
- **WEG-Topf-Zustand als Info-Zeile (U-21/A6):** „mindert den Topf — ja/nein“ bei Ausgaben im Detail; der separate Aktionsknopf entfällt (Ändern über Bearbeiten).
- **Bearbeiten (U-23/U-24/A7):** Buchung (alles außer Betrag/Richtung — die nur über Storno + neue Buchung) und Ticket-Eintrag mit Grund Pflicht im Verlauf; Schnellaktion „als bezahlt markieren“ (Datum, Vorbelegung heute) für offene Buchungen.
- **Mehrfachfilter (U-22/A8):** Status, Kategorie, Steuerart auf Buchungen (und Kategorie/Tag bei Tickets, Rolle bei Kontakten) als Dropdown mit Häkchen; URL mehrwertig (`status=offen,bezahlt`), „alle …“ setzt zurück, unbekannte/leere Werte werden ignoriert.
- **Nur noch Stornieren · Löschen (U-37/A10):** Ausblenden/Wiederherstellen und der Filter „Ausgeblendete“ sind aus der Oberfläche entfernt (Backend bleibt für Import/Tests); beide verbleibenden Aktionen rot, Löschen zuletzt, Dialoge erklären in Klartext was passiert, Grund Pflicht.
- Service-Worker-Cache `reimora-shell-v20`; Backend, MCP und Berechnungen unverändert.

## 0.9.2 — Buchung erfassen klappt auf; Unterseiten in der Navigation eingerückt (24.12.2026)
- **„Buchung erfassen" ist jetzt ein Aufklapp-Panel** wie „Ticket erfassen": `#/buchungen?neu=1`, `section.neu-panel` unter dem Titel, Kopf „Neue Buchung" mit „Abbrechen" (fragt nur bei getippten Eingaben nach). Der Dialog-Apparat (Backdrop, `inert`, `aria-modal`, Fokusfalle, `body.dialog-open`) ist für Buchungen entfernt; FAB, Titel-Aktion, „aus dieser Buchung neu anlegen" und alte Links `#/buchungen/neu` führen auf `?neu=1`.
- **Unterseiten der Seitenleiste** (Mietverhältnisse, Objekte, Kontakte, Handwerker unter „Daten") sind leicht eingerückt, Icon und Schrift eine Stufe kleiner (19 px/14 px/500) — sichtbar als Unterseiten, dezent.
- Service-Worker-Cache `reimora-shell-v19`; Backend, MCP und Berechnungen unverändert.

## 0.9.1 — Inline-Bestätigung statt confirm()/prompt() (PAKET-INTERAKTION-KLEIN 24.12.2026)
- **Neuer Baustein `bestaetigen(titel, { text, grund, eingabe, ok, gefahr })`** (`app.js`): klappt im Panel-Stil (`section.neu-panel.bestaetigung`) direkt unter dem Auslöser auf — kein Overlay, kein Fenster, keine Route. Optional Hinweis-/Kaskadentext, Pflicht-Grundfeld, zusätzliches Pflichtfeld; „Abbrechen“ und Escape schließen, Enter bestätigt, leerer Grund wird abgewiesen.
- **Alle neun nativen `confirm()`/`prompt()`-Stellen ersetzt:** Buchung Stornieren/Ausblenden, WEG-Topf-Markierung setzen/entfernen (Grund), Löschen mit Schranke samt Kaskadenliste (Objekt, Kontakt, Mietverhältnis, Soll-Zeile, Mietanpassung, Ereignis, Zähler, Zählerstand, Vertrag, Rücklagen-Bewegung, Ticket, Eintrag, Buchung), Anhang löschen, Vorlage ersetzt Werte, Dump einspielen, Person entfernen, Soll-Zeile ändern (Betrag + Grund in einem Panel), Rückfrage beim Schließen der Buchungserfassung mit ungesicherten Eingaben. `frageGrund` entfällt.
- Daten-Listen („… erfassen“ oben rechts, `?neu=1`, `section.neu-panel`, „Abbrechen“) und Detail-Aktionen als Aufklapper-Knopf ohne „+“ waren seit 0.8.1 umgesetzt; unverändert, durch Test abgesichert.
- Service-Worker-Cache `reimora-shell-v18`; Backend, MCP und Berechnungen unverändert.

## 0.9.0 — WEG-Topf, Vorschuss WEG, Erhaltungsrücklage (KONZEPT 24.12.2026)
- **Migration 009:** `zahlung.weg_topf` (0/1, Standard 0) und Tabelle `ruecklage_bewegung` (Jahr, Datum optional, Art Anfangsbestand|Zuführung|Entnahme|Zins|Korrektur, Betrag mit Vorzeichen, nie 0, Notiz; Ändern/Löschen mit Grund im Verlauf).
- **Kategorie `Vorschuss WEG`:** wird zwingend mit `kostenwirksam=0` und `steuerart='keine'` gespeichert (sonst Fehlermeldung), liegt damit in keiner Kosten-, AfA-, Finanzierungs- oder Sofortsumme. Rückzahlung = Einnahme derselben Kategorie, ohne Markierung. Bei Ausgaben lässt sich die Kategorie nicht nachträglich setzen/entfernen (Storno + neue Buchung). Die Excel-Infozelle „INFO - Vorschuss WEG“ wird nicht importiert.
- **WEG-Topf (live aus den Buchungen, keine gespeicherten Salden):** Zufluss = Summe `Hausgeld` + `Vorschuss WEG` (mit Vorzeichen), Minderung = Summe der Ausgaben mit Markierung `weg_topf=1`; kumuliert bis zum gewählten Jahr, dazu Zufluss/Minderung je Jahr. Storno führt die Markierung in die Gegenbuchung mit; Ausblenden nimmt die Buchung aus der Rechnung.
- **Erhaltungsrücklage:** Bestand = Zuführungen aus den Buchungen (Kategorie `Erhaltungsrücklage`, bleiben unverändert in `sofort_cent`) + manuelle Bewegungen, kumuliert.
- Neue Werte in `/api/auswertung`, `/api/uebersicht` und MCP `auswertung`: `weg_topf_cent`, `weg_topf_zufluss_jahr_cent`, `weg_topf_minderung_jahr_cent`, `vorschuss_weg_cent`, `vorschuss_weg_jahr_cent`, `ruecklage_zugefuehrt_jahr_cent`, `ruecklage_bewegung_jahr_cent`, `ruecklage_bestand_cent`. Bestehende Schlüssel und Golden-Zahlen unverändert.
- **Oberfläche:** Ausgabe-Formular mit Kontrollkästchen „mindert WEG-Topf“ (bei Vorschuss WEG ausgeblendet, Steuerart automatisch „keine“); Kennzeichen „WEG-Topf“ in der Buchungszeile und im Detail, Markierung dort nachträglich setzbar/entfernbar (mit Grund); Auswertungen: Abschnitt „WEG-Topf und Rücklage“ und „Erhaltungsrücklage pflegen“ (Bewegung erfassen/ändern/löschen).
- **MCP: 65 Werkzeuge** (4 neu: `ruecklage_bewegungen`, `ruecklage_bewegung_neu`, `ruecklage_bewegung_aendern`, `ruecklage_bewegung_loeschen`); `zahlung_neu`, `zahlung_aendern`, `ausgabe_neu` kennen `weg_topf`.
- Vollexport: Spalte „mindert WEG-Topf“ im Blatt Zahlungen, neues Blatt „Ruecklage“. REST: `GET/POST /api/ruecklage`, `PUT/DELETE /api/ruecklage/{id}`.
- Service-Worker-Cache `reimora-shell-v17`.

## 0.8.2 — Kleinigkeiten (D-21, D-22)
- Sidebar unten: „Darstellung“ an die Navigationszeilen angeglichen (15 px Schrift, 48 px hoch, Abstand 14 px, Icon 24 px) — „Darstellung“, „Suche“, „Admin“ stehen gleich hoch mit gleicher Icon-Spalte.
- Auswertungen: Jahresauswahl ohne kleines „Steuerjahr“-Label (Select mit `aria-label="Steuerjahr"` wie auf Buchungen); nicht mehr gebrauchte CSS-Regel entfernt.
- Service-Worker-Cache `reimora-shell-v16`; Backend, MCP und Berechnungen unverändert.

## 0.8.1 — UI-Fixpaket aus dem Funktionstest 0.8.0
- **Theme (hoch):** Das Boot-Skript stand inline in `index.html` und wurde von der CSP (`script-src 'self'`) blockiert — Theme blieb immer hell, `prefers-color-scheme` und die gespeicherte Wahl griffen nie. Jetzt `/theme.js`, synchron im `<head>` (kein Aufblitzen), CSP unverändert. Alle Inline-`style`-Attribute (von `style-src 'self'` ohnehin geblockt) sind Klassen in `style.css`.
- Version: `/api/health`, `config.yaml`, Changelog einheitlich 0.8.1; Service-Worker-Cache `reimora-shell-v14` (+ `/theme.js` in der Shell).
- Schrift: Serif (Georgia) nur noch für den Seitentitel (`h1`); `h2`, Dialogkopf und alle Zahlen in der Systemschrift mit `tabular-nums`. Keine Webfonts.
- Formulare (Safari): Selects mit `appearance:none` und eigenem Pfeil (nur in CSS, Tag/Nacht), 44 px; Datumsfelder auf gleiche Höhe; Grid richtet Controls unten aus (zweizeilige Labels schieben nichts mehr); „Art der Buchung“ als normales Feld mit Label-Stil. Datei-Felder mit eigenem Knopf und deutschen Texten („Beleg wählen“ / „kein Beleg gewählt“); Kamera-Feld nur auf Touch-Geräten (`@media (pointer: coarse)`, Beschriftung „nur Handy“).
- Knöpfe: „+“ aus allen Buttons, Klapp-Überschriften und Textlinks entfernt (Plus-Icon nur im FAB); `.title-action` zentriert (15 px); einheitlicher Titel-Knopf „… erfassen“ auf Buchungen, Tickets, Mietverhältnissen, Objekten, Kontakten, Handwerkern; Formulare der Listen öffnen über `?neu=1` (Abbrechen setzt zurück, leere Listen zeigen das Formular von selbst); Tickets haben nur noch einen Einstieg. Detailformulare (Ereignis, Zähler, Zählerstand, Vertrag, Bearbeiten) als Knopf-Klappe.
- Sidebar: „Daten“ als Akkordeon (nur Desktop; Standard zugeklappt, auf Daten-Unterseiten offen, Zustand in `localStorage`), Unterpunkte mit Icon und gleicher Größe; Avatar „SR“; mobil bekommt die Tabbar-Schaltfläche „Daten“ auf Daten-Unterseiten `aria-current`.
- Buchungen: Statusfilter (`?status=offen|bezahlt|storno`, Standard alle; im Frontend, keine API-Änderung), Status im Suchtext, Kacheln „Offen“/„Offene Posten“ führen zur gefilterten Liste. Dialog: Klick außerhalb fragt nur bei ungesicherten Eingaben („Dialog beenden?“), sonst direkt zu; Hintergrund abgedunkelt. „Vorlage: bestehende Buchung wählen“ als echtes `<select>` (übernimmt Verwendung, Empfänger, Kategorie, Steuerart — nie Betrag/Datum; getippte Werte nur nach Rückfrage), „gleich nochmal“ heißt „aus dieser Buchung neu anlegen“.
- Live-Suche (300 ms, alte Antworten verworfen, Ladezustand, Enter sofort) bei Tickets und der großen Suche.
- Mietverhältnis: „Fällig am“ im Anlege-Formular (vorbelegt mit Admin-Standard) und direkter Änderungsweg im Detail. Detailseiten: Datum als TT.MM.JJJJ, Verlauf-Zeitstempel lesbar, „nicht vorhanden“ → „–“, Perioden als MM.JJJJ.
- Backend, MCP und Berechnungen unverändert; Golden-Zahlen 2026 unverändert.

## 0.8.0 — UI-Umbau: Split-Board, Amber-Kupfer, Tag und Nacht
- Oberfläche nach Referenz K2 neu (KONZEPT „Oberfläche“, Sören 23.12.2026): dunkle Navigationsspalte (Logo + Wortmarke, dynamische Objektzeile, Hauptbereiche mit 24-px-Icons, Daten-Unterseiten, Suche/Admin, Nutzerzeile „Sören Reimers“), Papierfläche mit Serifentitel, Datumszeile, abschnittsnaher Primäraktion, offener Zahlenreihe, Dialog „Neue Buchung“ und Liste „Zuletzt erfasst“ mit Status-Tag und „gleich nochmal“; mobil dunkle Kopfzeile, Serifentitel, Vollbreiten-Primärbutton, Zahlenreihe, Tabbar „Start · Tickets · Buchungen · Auswertung · Daten“ und FAB.
- Tag/Nacht-Thema über `html[data-theme]` (Start `prefers-color-scheme`, Wahl in `localStorage["reimora-theme"]`, vor dem ersten Render gesetzt), Tokens wie Konzept, Nachtmodus für alle Flächen (inkl. `button.gefahr`).
- Icons nur als Inline-SVG (keine Unicode-Glyphen als Ersatz, kein „+“ in Buttontexten); Serifenschrift nur für Überschriften; `:focus-visible` 2 px, `aria-current` genau einmal, Panel als Dialog (`role=dialog`, `aria-modal`, Esc, Fokusfalle, `inert`, Scrollsperre), Labels ≥ 12 px, Tap-Ziele ≥ 44 px. Buchungs-Panel nutzt jetzt die gemeinsame Fehlerbehandlung für das Formular (`guard(inhalt)`) — Panel-Kopf bleibt bei Ladefehlern stehen.
- Buchungen: Filter (Jahr, Kategorie, Steuerart, ausgeblendete), Zahlenreihe Bezahlt/Offen/Offene Posten (Bezahlt als erstes mit Punkt wie Offen), „gleich nochmal“ direkt an der Zeile; Dashboard und Auswertungen auf die offene Zahlenreihe und eine Jahrestabelle umgestellt.
- Neue Icons `icon-k2*`, Manifest/`sw.js` v13, alte Icon-/Logo-Dateien entfernt; Version 0.8.0. Objektzeile cached nicht mehr veraltet (Reset nach Objekt-/Mietverhältnis-Änderungen und Löschungen). Backend und MCP unverändert; Golden-Zahlen 2026 unverändert; Tests 283 grün.

## 0.7.2 — IDs nicht mehr wiederverwendet (Migration 008)
- Nach hartem Löschen vergab SQLite die höchste ID neu; der neue Datensatz erbte dann den Änderungsverlauf des gelöschten (z. B. Ticket 2026-003). Migration 008 baut die 15 Tabellen mit Nutzer-Löschung auf `id INTEGER PRIMARY KEY AUTOINCREMENT` um (Daten, Indizes, Fremdschlüssel unverändert, IDs bleiben; Umbau mit ausgesetzten Fremdschlüsseln + `foreign_key_check`).

## 0.7.1 — Löschdialog: Mehrzahl und nur echte Posten
- Bestätigungstext nutzt Mehrzahl-Labels vom Backend (`label_plural` in der Vorschau) und blendet Posten mit 0 aus (vorher „22 Sollstellunge“, „0 Mietanpassunge“). `sw.js` v12.

## 0.7.0 — Fixpaket Usability: Löschen mit Schranke, Zählernummer, QA-Fixes
- **Löschen mit Schranke für alle Datensätze** (KONZEPT „Fixpaket Usability“, Sören 23.12.2026): Grund Pflicht im Backend, je gelöschter Zeile `aenderung` `gelöscht` mit `vorher_json` (kaskadierte Zeilen mit Grund „… (mit <Tabelle> <ID> gelöscht)“), FTS-Index neu aufgebaut. Kaskade: Kontakt → seine Mietverhältnisse (voller Umfang); Objekt → Mietverhältnisse, Zähler mit Zählerständen, Verträge, Objekt-Ereignisse; Mietverhältnis → Mietanpassungen, Sollstellungen mit Zuordnungen, Buchungen (mit Zuordnungen, Storno-Paare), Zählerstände, Ereignisse, Personen; Sollstellung → Zuordnungen; Ticket → Einträge, Tags, Anhangsverknüpfungen; Zähler → Zählerstände; Buchung → Zuordnungen (storniert: Paar). Verweise auf lebende Datensätze werden gelöst (NULL, `verweis_geloest`): Kontakt an Tickets/Verträgen/Personen, Objekt an Tickets, Vorgang an Buchungen, Buchung/Mietanpassung an Ereignissen, Datei-Zuordnung. Neu: `GET /api/loeschen/{tabelle}/{id}` (Vorschau für den Bestätigungsdialog) und `DELETE` für Kontakte, Objekte, Mietverhältnisse, Mietanpassungen, Sollstellungen, Tickets, Einträge, Buchungen; bestehende Löschrouten (Ereignis/Zähler/Zählerstand/Vertrag/Person/Anhang) nutzen dieselbe Mechanik. Zähler-Sperre bei vorhandenen Ständen entfällt (Kaskade).
- **Zählernummer** (Migration 007): `zaehler.nummer` (optional); Zähler-Formular, Anzeige, Zählerstände, Vollexport (Spalte Nummer), MCP `zaehler_neu`/`zaehler_aendern`. Optional beim Anlegen in derselben Transaktion: erster `zaehlerstand` (`mietverhaeltnis_id`, `datum`, `wert`, `stand_notiz`).
- **QA-Fixes:** B1 doppelte Mietanpassung → klare Meldung „Für JJJJ-MM gibt es schon eine Mietanpassung“; B2 Zählerstand-Wert nur deutsches Format (`1.234,5`, `1500,25`), `1.5`/`-5` abgelehnt mit Format-Hinweis; B3/U3 Status `aktiv|künftig|beendet` zentral (`mv_status`), Objekt-/Kontakt-Detail und Dashboard zeigen künftige Mietverhältnisse; B4 `grund` ist bei allen ändernden MCP-Werkzeugen Pflicht (Schema + Backend); B5 einheitliche Fehlermeldungen („Objekt nicht gefunden“); B6 `person_loeschen` liefert `{ok, id}`; B7 Links als „Link“ statt „Drive-Link“; B8 Avatare mit Initialen beider Namensteile; U1 Bearbeiten-Formular auf Objekt-/Kontakt-Detail einklappbar (Lesekopf oben); U2 bleibt bei Vornamen-Anzeigename (Sören 23.12.). U4 nur Notiz.
- **MCP: 61 Werkzeuge** (8 neu: `kontakt_loeschen`, `objekt_loeschen`, `mietverhaeltnis_loeschen`, `mietanpassung_loeschen`, `sollstellung_loeschen`, `vorgang_loeschen`, `eintrag_loeschen`, `zahlung_loeschen`).
- Golden-Zahlen 2026 unverändert (Tests). `sw.js` Shell-Version v11.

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
