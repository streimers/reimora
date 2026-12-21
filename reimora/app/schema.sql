-- Reimora Schema v1 (PRAGMA user_version = 1). Geld immer Integer-Cent.
-- Kostensicht: Ausgaben positiv, Einnahmen negativ (wie Spalte D der Excel ab 2027).

CREATE TABLE objekt (
  id INTEGER PRIMARY KEY,
  typ TEXT NOT NULL DEFAULT 'vermietet' CHECK (typ IN ('vermietet','selbstgenutzt')),
  bezeichnung TEXT NOT NULL,
  einheit TEXT, adresse TEXT, stellplatz TEXT, keller TEXT, notiz TEXT,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE kontakt (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  rolle TEXT NOT NULL DEFAULT 'Sonstiges',
  email TEXT, telefon TEXT, adresse TEXT, notiz TEXT,
  ausgeblendet INTEGER NOT NULL DEFAULT 0,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE mietverhaeltnis (
  id INTEGER PRIMARY KEY,
  objekt_id INTEGER NOT NULL REFERENCES objekt(id),
  mieter_kontakt_id INTEGER NOT NULL REFERENCES kontakt(id),
  beginn TEXT NOT NULL,                -- YYYY-MM-DD
  ende TEXT,
  grundmiete_cent INTEGER NOT NULL DEFAULT 0,
  stellplatz_cent INTEGER NOT NULL DEFAULT 0,
  kueche_cent INTEGER NOT NULL DEFAULT 0,
  nebenkosten_vz_cent INTEGER NOT NULL DEFAULT 0,
  faellig_tag INTEGER NOT NULL DEFAULT 3,
  kaution_cent INTEGER NOT NULL DEFAULT 0,
  kaution_anlage TEXT,
  notiz TEXT,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE mietanpassung (          -- Mieterhöhung: gilt ab Monat (YYYY-MM)
  id INTEGER PRIMARY KEY,
  mietverhaeltnis_id INTEGER NOT NULL REFERENCES mietverhaeltnis(id),
  ab_monat TEXT NOT NULL,
  grundmiete_cent INTEGER NOT NULL,
  stellplatz_cent INTEGER NOT NULL,
  kueche_cent INTEGER NOT NULL,
  nebenkosten_vz_cent INTEGER NOT NULL,
  grund TEXT,
  UNIQUE (mietverhaeltnis_id, ab_monat)
);

CREATE TABLE sollstellung (
  id INTEGER PRIMARY KEY,
  mietverhaeltnis_id INTEGER NOT NULL REFERENCES mietverhaeltnis(id),
  periode TEXT NOT NULL,              -- YYYY-MM
  art TEXT NOT NULL CHECK (art IN ('Miete','Stellplatz','Küche','Nebenkosten-VZ')),
  soll_cent INTEGER NOT NULL,
  faellig TEXT NOT NULL,
  ausgeblendet INTEGER NOT NULL DEFAULT 0,
  UNIQUE (mietverhaeltnis_id, periode, art)
);

CREATE TABLE zahlung (
  id INTEGER PRIMARY KEY,
  jahr INTEGER NOT NULL,              -- Excel-Blatt / Buchungsjahr
  nr INTEGER,                         -- Excel-Spalte A
  verwendung TEXT NOT NULL DEFAULT '',
  empfaenger TEXT,
  betrag_cent INTEGER NOT NULL DEFAULT 0,
  betrag_fehlt INTEGER NOT NULL DEFAULT 0,   -- Excel-Zelle D war leer
  richtung TEXT NOT NULL CHECK (richtung IN ('Einnahme','Ausgabe')),
  kategorie TEXT NOT NULL DEFAULT 'Sonstiges',
  steuerart TEXT NOT NULL DEFAULT 'keine'
     CHECK (steuerart IN ('AfA Wohnung','AfA Küche','Finanzierung','Sofort','keine')),
  datum_rechnung TEXT, rechnungsnr TEXT, faellig TEXT,
  bezahlt TEXT NOT NULL DEFAULT 'nein' CHECK (bezahlt IN ('ja','nein','n/a')),
  datum_zahlung TEXT,
  quelle TEXT,
  notiz TEXT,
  kostenwirksam INTEGER NOT NULL DEFAULT 1,  -- 0 = nur Einnahmen-Tab, nicht in Kostensummen
  mietverhaeltnis_id INTEGER REFERENCES mietverhaeltnis(id),
  vorgang_id INTEGER,
  beleg_dokument_id INTEGER,
  import_key TEXT UNIQUE,
  import_ident TEXT,                  -- blatt|nr, erkennt geänderte Excel-Zeilen
  roh_json TEXT,
  status TEXT NOT NULL DEFAULT 'aktiv' CHECK (status IN ('aktiv','ausgeblendet')),
  storno_von_id INTEGER REFERENCES zahlung(id),
  storniert_durch_id INTEGER REFERENCES zahlung(id),
  herkunft TEXT NOT NULL DEFAULT 'App',
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  geaendert TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX idx_zahlung_jahr ON zahlung(jahr, status);
CREATE INDEX idx_zahlung_ident ON zahlung(import_ident);

CREATE TABLE zuordnung (               -- Zahlung → Sollstellung (Teil-/Überzahlung, mehrere Monate)
  id INTEGER PRIMARY KEY,
  zahlung_id INTEGER NOT NULL REFERENCES zahlung(id),
  sollstellung_id INTEGER NOT NULL REFERENCES sollstellung(id),
  betrag_cent INTEGER NOT NULL        -- positiv = Eingang; Storno-Zeilen negativ
);
CREATE INDEX idx_zuordnung_soll ON zuordnung(sollstellung_id);
CREATE INDEX idx_zuordnung_zahlung ON zuordnung(zahlung_id);

CREATE TABLE aenderung (               -- Änderungsverlauf (wer/wann/warum)
  id INTEGER PRIMARY KEY,
  tabelle TEXT NOT NULL,
  datensatz_id INTEGER NOT NULL,
  zeit TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  wer TEXT NOT NULL,
  aktion TEXT NOT NULL,
  grund TEXT,
  vorher_json TEXT
);
CREATE INDEX idx_aenderung ON aenderung(tabelle, datensatz_id);

CREATE TABLE dokument (
  id INTEGER PRIMARY KEY,
  dateipfad TEXT NOT NULL,            -- relativ zu Dokumente/
  dateiname TEXT NOT NULL,            -- Originalname (sanitisiert)
  sha256 TEXT NOT NULL UNIQUE,
  groesse INTEGER NOT NULL,
  mime TEXT NOT NULL,
  titel TEXT NOT NULL,
  kategorie TEXT NOT NULL DEFAULT 'Sonstiges',
  datum TEXT,
  zuordnung_typ TEXT,                 -- vertrag|mietverhaeltnis|zahlung|vorgang|nebenkosten
  zuordnung_id INTEGER,
  ausgeblendet INTEGER NOT NULL DEFAULT 0,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

-- P2 füllt API/UI; Tabellen existieren schon.
CREATE TABLE vorgang (
  id INTEGER PRIMARY KEY, nummer TEXT, titel TEXT NOT NULL, kategorie TEXT,
  status TEXT NOT NULL DEFAULT 'neu', frist TEXT, kontakt_id INTEGER REFERENCES kontakt(id),
  beschreibung TEXT,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE TABLE eintrag (
  id INTEGER PRIMARY KEY, vorgang_id INTEGER NOT NULL REFERENCES vorgang(id),
  datum TEXT, zeit TEXT, art TEXT, richtung TEXT, text TEXT, anhang TEXT, gmail_thread_id TEXT
);

CREATE TABLE session (
  token_hash TEXT PRIMARY KEY,
  erstellt TEXT NOT NULL,
  zuletzt TEXT NOT NULL,
  laeuft_ab TEXT NOT NULL
);

CREATE TABLE einstellung (key TEXT PRIMARY KEY, wert TEXT NOT NULL);

CREATE TABLE import_lauf (
  id INTEGER PRIMARY KEY,
  zeit TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  dateiname TEXT, sha256 TEXT,
  neu INTEGER, uebersprungen INTEGER, geaendert INTEGER, ausgeblendet INTEGER
);

-- FTS5: nur Dokument-Titel/Kategorie und Zahlungstext (BUILD-P1). Pflege per Python (suche.py).
CREATE VIRTUAL TABLE suche USING fts5(
  typ UNINDEXED, ref UNINDEXED, titel, text, tokenize = 'unicode61 remove_diacritics 2'
);
