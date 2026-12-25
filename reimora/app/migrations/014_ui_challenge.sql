-- 014 (0.13.0 „UI- & Funktions-Challenge“): kostenwirksam entfällt (Kosten = richtung='Ausgabe',
-- Einnahmen = richtung='Einnahme'), Tabelle ruecklage_bewegung und Werteliste ruecklage_art
-- entfallen (Tabelle ist leer), Flag steuerrelevant an der Werteliste zahlung_kategorie
-- (wirkt auf Einnahmen), gilt_fuer-Umbauten (Erhaltungsrücklage → ausgabe, Vorschuss WEG → beide).
-- Tabellen-Neubau zahlung (Spalte kostenwirksam weg) läuft in Python (db._nach_014, OHNE_FK).
ALTER TABLE werteliste ADD COLUMN steuerrelevant INTEGER NOT NULL DEFAULT 1;
UPDATE werteliste SET steuerrelevant=0
  WHERE liste='zahlung_kategorie' AND schluessel IN ('darlehensrueckfluss','vorschuss_weg','sonstiges');
UPDATE werteliste SET gilt_fuer='ausgabe' WHERE liste='zahlung_kategorie' AND schluessel='erhaltungsruecklage';
UPDATE werteliste SET gilt_fuer='beide'   WHERE liste='zahlung_kategorie' AND schluessel='vorschuss_weg';
DROP TABLE ruecklage_bewegung;
DELETE FROM werteliste WHERE liste='ruecklage_art';
