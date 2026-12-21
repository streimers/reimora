-- P2: Vorgänge (Tags, Anhänge), Mietverhältnis-Personen, Steuerjahr. Nur vorwärts.
ALTER TABLE vorgang ADD COLUMN objekt_id INTEGER REFERENCES objekt(id);
ALTER TABLE vorgang ADD COLUMN geaendert TEXT;
ALTER TABLE vorgang ADD COLUMN erstellt_von TEXT;
ALTER TABLE vorgang ADD COLUMN fristhinweis TEXT;
ALTER TABLE eintrag ADD COLUMN erstellt TEXT;
CREATE UNIQUE INDEX idx_vorgang_nummer ON vorgang(nummer);
CREATE INDEX idx_eintrag_vorgang ON eintrag(vorgang_id);

CREATE TABLE vorgang_tag (
  vorgang_id INTEGER NOT NULL REFERENCES vorgang(id),
  tag TEXT NOT NULL,
  PRIMARY KEY (vorgang_id, tag)
);
CREATE INDEX idx_vorgang_tag ON vorgang_tag(tag);

CREATE TABLE eintrag_anhang (
  eintrag_id INTEGER NOT NULL REFERENCES eintrag(id),
  dokument_id INTEGER NOT NULL REFERENCES dokument(id),
  PRIMARY KEY (eintrag_id, dokument_id)
);

CREATE TABLE mietverhaeltnis_person (
  id INTEGER PRIMARY KEY,
  mietverhaeltnis_id INTEGER NOT NULL REFERENCES mietverhaeltnis(id),
  rolle TEXT NOT NULL CHECK (rolle IN ('Mieter','Mitbewohner')),
  kontakt_id INTEGER REFERENCES kontakt(id),   -- Pflicht bei Mieter, optional bei Mitbewohner
  name TEXT NOT NULL,
  verhaeltnis TEXT,                            -- Pflicht bei Mitbewohner (Partner, Kind, ...)
  einzug TEXT, auszug TEXT, notiz TEXT,
  sortierung INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_mvp_mv ON mietverhaeltnis_person(mietverhaeltnis_id);

INSERT INTO mietverhaeltnis_person(mietverhaeltnis_id, rolle, kontakt_id, name)
  SELECT m.id, 'Mieter', m.mieter_kontakt_id, k.name
  FROM mietverhaeltnis m JOIN kontakt k ON k.id = m.mieter_kontakt_id;

-- Steuerjahr = Zuflussjahr (§ 11 EStG). Bestand: Jahr von datum_zahlung, sonst Blattjahr (bezahlt=ja).
ALTER TABLE zahlung ADD COLUMN steuerjahr INTEGER;
ALTER TABLE zahlung ADD COLUMN steuerjahr_herkunft TEXT CHECK (steuerjahr_herkunft IN ('auto','manuell'));
UPDATE zahlung SET steuerjahr = CAST(SUBSTR(datum_zahlung, 1, 4) AS INTEGER)
  WHERE bezahlt = 'ja' AND datum_zahlung IS NOT NULL;
UPDATE zahlung SET steuerjahr = jahr WHERE bezahlt = 'ja' AND steuerjahr IS NULL;

-- Eingang: Puffer für Unsortiertes (Upload aus der PWA, Dateien im Ordner, Import-Dateien)
CREATE TABLE eingang (
  id INTEGER PRIMARY KEY,
  dateiname TEXT NOT NULL,            -- Name im Ordner Eingang/
  anzeigename TEXT NOT NULL,          -- Originalname (sanitisiert)
  sha256 TEXT NOT NULL,
  groesse INTEGER NOT NULL,
  mime TEXT NOT NULL,
  herkunft TEXT NOT NULL CHECK (herkunft IN ('Upload','Ordner','Import')),
  status TEXT NOT NULL DEFAULT 'offen' CHECK (status IN ('offen','erledigt')),
  ziel TEXT,                          -- dokument:ID | vorgang:ID
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  UNIQUE (dateiname)
);

-- Soll-Zeile von Hand geändert: automatische Anpassung (Mieterhöhung/Nachziehen) lässt sie in Ruhe
ALTER TABLE sollstellung ADD COLUMN manuell INTEGER NOT NULL DEFAULT 0;

UPDATE zahlung SET steuerjahr_herkunft = 'auto' WHERE steuerjahr IS NOT NULL;
