-- 015 (0.13.1 „Korrekturbaulauf"): Ticket-Richtung (Q-9/L-47, Sören 25.12.2026) —
-- vorgang.richtung 'ein'|'aus' oder NULL. Bestandstickets bleiben NULL (kein Backfill);
-- Einträge (eintrag.richtung) behalten ihre eigene Richtungsspalte.
ALTER TABLE vorgang ADD COLUMN richtung TEXT CHECK (richtung IN ('ein','aus') OR richtung IS NULL);
