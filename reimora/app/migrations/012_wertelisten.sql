-- 012 (0.11.0): Wertelisten pflegbar (A-106/U-17), Nebenkosten-VZ → Nebenkosten, Rücklagenarten normalisiert
-- (Einzahlung/Entnahme statt Zuführung/Korrektur), Buchungsjahr von Hand (A-109), Merkmal Vorgangsbuchung (W6),
-- Einstellung „faelligkeitstag“ entfällt (W0). Altwerte normalisieren, Seed, Backfill der *_id-Spalten und die
-- Tabellen-Neubauten (sollstellung CHECK art, ruecklage_bewegung art → art_id) laufen in Python (db._nach_012)
-- mit ausgesetzten Fremdschlüsseln — wie 008/010/011. Anschließend FTS-Neuaufbau (suche.rebuild).
CREATE TABLE werteliste (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  liste TEXT NOT NULL CHECK (liste IN ('kontakt_rolle','vorgang_kategorie','eintrag_art','vertrag_art',
        'zaehler_einheit','zahlung_kategorie','ruecklage_art')),
  text TEXT NOT NULL COLLATE NOCASE,
  schluessel TEXT,
  gilt_fuer TEXT CHECK (gilt_fuer IN ('ausgabe','einnahme','beide')),
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  UNIQUE (liste, text),
  UNIQUE (liste, schluessel),
  CHECK ((liste = 'zahlung_kategorie') = (gilt_fuer IS NOT NULL))
);
ALTER TABLE kontakt ADD COLUMN rolle_id INTEGER REFERENCES werteliste(id) ON DELETE RESTRICT;
ALTER TABLE vorgang ADD COLUMN kategorie_id INTEGER REFERENCES werteliste(id) ON DELETE RESTRICT;
ALTER TABLE eintrag ADD COLUMN art_id INTEGER REFERENCES werteliste(id) ON DELETE RESTRICT;
ALTER TABLE vertrag ADD COLUMN art_id INTEGER REFERENCES werteliste(id) ON DELETE RESTRICT;
ALTER TABLE zaehler ADD COLUMN einheit_id INTEGER REFERENCES werteliste(id) ON DELETE RESTRICT;
ALTER TABLE zahlung ADD COLUMN kategorie_id INTEGER REFERENCES werteliste(id) ON DELETE RESTRICT;
ALTER TABLE ruecklage_bewegung ADD COLUMN art_id INTEGER REFERENCES werteliste(id) ON DELETE RESTRICT;
ALTER TABLE zahlung ADD COLUMN jahr_manuell INTEGER NOT NULL DEFAULT 0;
ALTER TABLE zahlung ADD COLUMN vorgangsbuchung INTEGER NOT NULL DEFAULT 0;
DELETE FROM einstellung WHERE key='faelligkeitstag';
