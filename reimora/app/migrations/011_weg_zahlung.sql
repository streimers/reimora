-- 011 (0.10.1): WEG-Teilzahlung — Zuordnungstabelle weg_zahlung (KONZEPT 24.12.2026, Paket 0.10.1/N2).
-- weg_sollstellung verliert bezahlt_hausgeld_id/bezahlt_ruecklage_id; der Tabellenumbau läuft in
-- Python (db._nach_011) mit ausgesetzten Fremdschlüsseln — wie 008/010. Eine Zeile = eine Zahlung
-- je Einheit/Monat; mehrere Teilzahlungen summieren sich, erst wenn Soll gedeckt ist, ist der Monat zu.
CREATE TABLE weg_zahlung (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  weg_sollstellung_id INTEGER NOT NULL REFERENCES weg_sollstellung(id) ON DELETE CASCADE,
  hausgeld_zahlung_id INTEGER REFERENCES zahlung(id) ON DELETE CASCADE,
  ruecklage_zahlung_id INTEGER REFERENCES zahlung(id) ON DELETE CASCADE,
  hausgeld_cent INTEGER NOT NULL DEFAULT 0,      -- in dieser Zahlung gezahltes Hausgeld
  ruecklage_cent INTEGER NOT NULL DEFAULT 0,    -- darin enthaltene Erhaltungsrücklage
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX idx_weg_zahlung_soll ON weg_zahlung(weg_sollstellung_id);
CREATE INDEX idx_weg_zahlung_hausgeld ON weg_zahlung(hausgeld_zahlung_id);
CREATE INDEX idx_weg_zahlung_ruecklage ON weg_zahlung(ruecklage_zahlung_id);
