-- 017 (0.14.0): Dritter Turnus — Kreditraten (KONZEPT 26.12.2026, PAKET-0.14.0 §1).
-- darlehen = je Kredit am Objekt (Stammdaten, nur rate_cent/erste_rate/faellig_tag sind rechenwirksam);
-- darlehen_sollstellung = monatliche Rate (nur die Rate — die Aufteilung Zins/Tilgung kommt aus der
-- Bankbuchung); darlehen_zahlung = je Bestätigung eine Zeile, mehrere Zeilen je Sollzeile = Teilzahlungen.
CREATE TABLE darlehen (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  objekt_id INTEGER NOT NULL REFERENCES objekt(id),
  bezeichnung TEXT NOT NULL,
  bank_kontakt_id INTEGER REFERENCES kontakt(id),
  darlehensbetrag_cent INTEGER NOT NULL DEFAULT 0,
  rate_cent INTEGER NOT NULL DEFAULT 0,
  beginn TEXT,
  erste_rate TEXT NOT NULL,
  faellig_tag INTEGER NOT NULL DEFAULT 28,
  start_zins_cent INTEGER NOT NULL DEFAULT 0,
  start_tilgung_cent INTEGER NOT NULL DEFAULT 0,
  sollzins TEXT, tilgungssatz TEXT, zinsbindung TEXT, laufzeit TEXT, sondertilgung TEXT,
  notiz TEXT,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  geaendert TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX idx_darlehen_objekt ON darlehen(objekt_id);
CREATE TABLE darlehen_sollstellung (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  darlehen_id INTEGER NOT NULL REFERENCES darlehen(id) ON DELETE CASCADE,
  periode TEXT NOT NULL,
  rate_cent INTEGER NOT NULL,
  faellig TEXT NOT NULL,
  manuell INTEGER NOT NULL DEFAULT 0,
  ausgeblendet INTEGER NOT NULL DEFAULT 0,
  UNIQUE (darlehen_id, periode)
);
CREATE INDEX idx_darlehen_soll ON darlehen_sollstellung(darlehen_id, periode);
CREATE TABLE darlehen_zahlung (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  darlehen_sollstellung_id INTEGER NOT NULL REFERENCES darlehen_sollstellung(id) ON DELETE CASCADE,
  zins_zahlung_id INTEGER REFERENCES zahlung(id) ON DELETE CASCADE,
  tilgung_zahlung_id INTEGER REFERENCES zahlung(id) ON DELETE CASCADE,
  zins_cent INTEGER NOT NULL DEFAULT 0,
  tilgung_cent INTEGER NOT NULL DEFAULT 0,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX idx_darlehen_zahlung_soll ON darlehen_zahlung(darlehen_sollstellung_id);
CREATE INDEX idx_darlehen_zahlung_zins ON darlehen_zahlung(zins_zahlung_id);
CREATE INDEX idx_darlehen_zahlung_tilg ON darlehen_zahlung(tilgung_zahlung_id);
