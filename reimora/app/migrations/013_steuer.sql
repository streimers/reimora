-- 013 (0.12.0): Objekt-Steuerangaben (optional, leer = keine AfA-Rechnung), Kategorie
-- „Erhaltungsrücklage verbraucht“ und Schlüssel für die 10-Tage-Regel (Nebenkosten/Versicherung).
-- CHECK-Erweiterung steuerjahr_herkunft um 'regel' (Tabellen-Neubau zahlung) läuft in Python
-- (db._nach_013, OHNE_FK) — wie 008/010/011/012. user_version 13.
ALTER TABLE objekt ADD COLUMN bodenwert_cent INTEGER;          -- nicht abschreibbarer Anteil Grund und Boden (Cent)
ALTER TABLE objekt ADD COLUMN afa_beginn TEXT;                 -- JJJJ-MM der Bezugsfertigkeit
ALTER TABLE objekt ADD COLUMN afa_methode TEXT CHECK (afa_methode IN ('linear','degressiv'));
ALTER TABLE objekt ADD COLUMN afa_wechsel_jahr INTEGER;        -- ab da linear (nur bei degressiv)
INSERT OR IGNORE INTO werteliste(liste,text,schluessel,gilt_fuer)
  VALUES ('zahlung_kategorie','Erhaltungsrücklage verbraucht','ruecklage_verbraucht','ausgabe');
UPDATE werteliste SET schluessel='nebenkosten'  WHERE liste='zahlung_kategorie' AND text='Nebenkosten'  AND schluessel IS NULL;
UPDATE werteliste SET schluessel='versicherung' WHERE liste='zahlung_kategorie' AND text='Versicherung' AND schluessel IS NULL;
