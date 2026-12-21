-- P3a-1: Fakten (Vorschlag → bestätigt), Dokumentart/Textstand, Drive-Herkunft im Eingang. Nur vorwärts.
-- Hinweis: Tabelle einstellung(key, wert) existiert seit P1 (schema.sql) und bleibt unverändert.
ALTER TABLE dokument ADD COLUMN art TEXT;
ALTER TABLE dokument ADD COLUMN text_stand TEXT CHECK (text_stand IN ('ok','leer','fehler'));

CREATE TABLE dokument_fakt (
  id INTEGER PRIMARY KEY,
  dokument_id INTEGER NOT NULL REFERENCES dokument(id),
  art TEXT NOT NULL,
  feld TEXT NOT NULL,
  wert TEXT NOT NULL,
  beleg_seite INTEGER NOT NULL,
  beleg_zitat TEXT NOT NULL,
  quelle TEXT NOT NULL CHECK (quelle IN ('vorschlag','bestaetigt')),
  modell TEXT,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  bestaetigt_am TEXT,
  verworfen INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_fakt_dokument ON dokument_fakt(dokument_id, verworfen);
-- je Dokument+Feld höchstens ein bestätigter Fakt
CREATE UNIQUE INDEX idx_fakt_bestaetigt ON dokument_fakt(dokument_id, feld)
  WHERE quelle = 'bestaetigt' AND verworfen = 0;

ALTER TABLE eingang ADD COLUMN drive_datei_id TEXT;
CREATE UNIQUE INDEX idx_eingang_drive ON eingang(drive_datei_id) WHERE drive_datei_id IS NOT NULL;
