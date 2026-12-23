-- Umbau 1 (0.4.0): Dokumentenverwaltung, Eingang, Fakten, Drive-Spiegel, Hermes/Google entfallen (KONZEPT 22.12.2026).
-- Ticket-Anhänge und Buchungs-Belege bleiben (Tabellen dokument/eintrag_anhang), Testdaten werden gelöscht (Sören 22.12.).
-- FTS-Index wird danach in Python neu gebaut (db.migrate-Hook), Altdateien räumt betrieb.altlasten_bereinigen auf.
DROP TABLE dokument_fakt;
DROP TABLE eingang;
UPDATE zahlung SET beleg_dokument_id = NULL WHERE beleg_dokument_id IS NOT NULL;
DELETE FROM eintrag_anhang;
DELETE FROM dokument;
DELETE FROM aenderung WHERE tabelle IN ('dokument','eingang','dokument_fakt');
DELETE FROM einstellung WHERE key LIKE 'drive_%' OR key LIKE 'google%' OR key LIKE 'hermes%' OR key LIKE 'spiegel%' OR key LIKE 'eingang%';
DELETE FROM suche WHERE typ = 'dokument';
