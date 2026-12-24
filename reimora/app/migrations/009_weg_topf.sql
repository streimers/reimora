-- 009 (0.9.0): WEG-Topf (Markierung an der Ausgabe-Buchung) und pflegbare Erhaltungsrücklage (KONZEPT 24.12.2026).
-- weg_topf: 1 = diese Ausgabe mindert den WEG-Topf (Anteil, den die WEG mitteilt); Markierung setzt Sören selbst.
ALTER TABLE zahlung ADD COLUMN weg_topf INTEGER NOT NULL DEFAULT 0;

CREATE TABLE ruecklage_bewegung (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  jahr INTEGER NOT NULL,
  datum TEXT,
  art TEXT NOT NULL CHECK (art IN ('Anfangsbestand','Zuführung','Entnahme','Zins','Korrektur')),
  betrag_cent INTEGER NOT NULL CHECK (betrag_cent <> 0),
  notiz TEXT,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX idx_ruecklage_bewegung_jahr ON ruecklage_bewegung(jahr)
