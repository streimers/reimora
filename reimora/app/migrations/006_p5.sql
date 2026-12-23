-- P5 (0.6.0): Ereignisse, Zähler, Zählerstände, Verträge (KONZEPT 23.12.2026). Nur neue Tabellen; FTS-Neuaufbau in Python (db.NACH_MIGRATION[6]).
CREATE TABLE ereignis (
  id INTEGER PRIMARY KEY,
  mietverhaeltnis_id INTEGER REFERENCES mietverhaeltnis(id),
  objekt_id INTEGER REFERENCES objekt(id),
  art TEXT NOT NULL CHECK (art IN ('Einzug','Auszug','Jahresabrechnung','Sonstiges','Jahresversammlung')),
  datum TEXT NOT NULL,
  titel TEXT, notiz TEXT, verweis TEXT,
  jahr INTEGER, betrag_cent INTEGER,
  kaution_datum TEXT, kaution_cent INTEGER,
  zahlung_id INTEGER REFERENCES zahlung(id) ON DELETE SET NULL,
  mietanpassung_id INTEGER REFERENCES mietanpassung(id) ON DELETE SET NULL,
  erstellt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  CHECK ((mietverhaeltnis_id IS NOT NULL) <> (objekt_id IS NOT NULL))
);
CREATE INDEX idx_ereignis_mv ON ereignis(mietverhaeltnis_id, datum);
CREATE INDEX idx_ereignis_objekt ON ereignis(objekt_id, datum);

CREATE TABLE zaehler (
  id INTEGER PRIMARY KEY,
  objekt_id INTEGER NOT NULL REFERENCES objekt(id),
  bezeichnung TEXT NOT NULL, einheit TEXT NOT NULL DEFAULT 'kWh', notiz TEXT
);
CREATE INDEX idx_zaehler_objekt ON zaehler(objekt_id);

CREATE TABLE zaehlerstand (
  id INTEGER PRIMARY KEY,
  zaehler_id INTEGER NOT NULL REFERENCES zaehler(id),
  mietverhaeltnis_id INTEGER NOT NULL REFERENCES mietverhaeltnis(id),
  datum TEXT NOT NULL, wert REAL NOT NULL CHECK (wert >= 0), notiz TEXT
);
CREATE INDEX idx_zaehlerstand_mv ON zaehlerstand(mietverhaeltnis_id, datum);
CREATE INDEX idx_zaehlerstand_zaehler ON zaehlerstand(zaehler_id, datum);

CREATE TABLE vertrag (
  id INTEGER PRIMARY KEY,
  objekt_id INTEGER NOT NULL REFERENCES objekt(id),
  art TEXT NOT NULL CHECK (art IN ('Versicherung','Finanzierung','Energie','Hausverwaltung','Sonstiges')),
  bezeichnung TEXT NOT NULL,
  partner_kontakt_id INTEGER REFERENCES kontakt(id),
  beginn TEXT, ende TEXT, kuendigungsfrist TEXT, verweis TEXT, notiz TEXT
);
CREATE INDEX idx_vertrag_objekt ON vertrag(objekt_id)
