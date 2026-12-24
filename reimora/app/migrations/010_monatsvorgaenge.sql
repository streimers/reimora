-- 010 (0.10.0): WEG-Eintrag mit Einheiten und Sollstellungen (KONZEPT 24.12.2026, Paket B).
-- Ereignis bekommt weg_id + neue WEG-Arten; der Tabellenumbau (CHECK erweitern) läuft in Python
-- (db._nach_010) mit ausgesetzten Fremdschlüsseln — wie 008.
CREATE TABLE weg (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  bezeichnung TEXT NOT NULL,
  anschrift TEXT,
  verwaltung_kontakt_id INTEGER REFERENCES kontakt(id),
  iban TEXT, bic TEXT, kontoinhaber TEXT,
  beginn TEXT NOT NULL,                -- YYYY-MM-DD
  ende TEXT,
  notiz TEXT,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  geaendert TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE weg_einheit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  weg_id INTEGER NOT NULL REFERENCES weg(id),
  bezeichnung TEXT NOT NULL,           -- z. B. „Wohnung Nr. 20“
  nummer TEXT,                         -- z. B. „20“ / „44“
  anteil_tsd INTEGER,                 -- Miteigentumsanteil in Tausendstel (nur speichern/anzeigen)
  hausgeld_cent INTEGER NOT NULL DEFAULT 0,    -- volle monatliche Überweisung inkl. Rücklagenanteil
  ruecklage_cent INTEGER NOT NULL DEFAULT 0,   -- darin enthaltener Erhaltungsrücklagen-Anteil
  sortierung INTEGER NOT NULL DEFAULT 0,
  UNIQUE (weg_id, nummer)
);
CREATE INDEX idx_weg_einheit_weg ON weg_einheit(weg_id, sortierung);

CREATE TABLE weg_sollstellung (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  weg_einheit_id INTEGER NOT NULL REFERENCES weg_einheit(id),
  periode TEXT NOT NULL,               -- YYYY-MM
  hausgeld_cent INTEGER NOT NULL,      -- Kopie der Einheiten-Werte zum Erzeugungszeitpunkt
  ruecklage_cent INTEGER NOT NULL,
  faellig TEXT NOT NULL,
  manuell INTEGER NOT NULL DEFAULT 0,
  ausgeblendet INTEGER NOT NULL DEFAULT 0,
  bezahlt_hausgeld_id INTEGER REFERENCES zahlung(id) ON DELETE SET NULL,   -- leer = offen
  bezahlt_ruecklage_id INTEGER REFERENCES zahlung(id) ON DELETE SET NULL,
  UNIQUE (weg_einheit_id, periode)
);
CREATE INDEX idx_weg_soll_einheit ON weg_sollstellung(weg_einheit_id, periode);
