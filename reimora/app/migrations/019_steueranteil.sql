-- 019 (0.15.0 „Steueranteil je Buchung“): Anteil 1–100 %, Default 100 (Bestand bleibt voll).
ALTER TABLE zahlung ADD COLUMN steueranteil_prozent INTEGER NOT NULL DEFAULT 100
  CHECK (steueranteil_prozent BETWEEN 1 AND 100);
