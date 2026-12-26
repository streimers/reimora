-- 018 (0.14.2 „Zahlungsstatus ohne n/a“): bezahlt kennt nur noch ja/nein. Vorhandene n/a-Zeilen
-- werden unbezahlt (Live: nur die Einnahme „(Restauszahlung Commerzbank)“, 5.334,00 €, noch nicht
-- geflossen); „Erhaltungsrücklage verbraucht“ wird beglichen (ja), weil sie nach dem Konzept
-- bezahlt ist und nur über das Häkchen den WEG-Topf mindert. Der CHECK in der Tabellendefinition lässt sich per ALTER nicht öffnen → Tabellen-
-- Neubau läuft in Python (db._nach_018, OHNE_FK) — Muster wie 013/014.
UPDATE zahlung SET bezahlt='ja'
 WHERE bezahlt='n/a'
   AND kategorie_id IN (SELECT id FROM werteliste WHERE liste='zahlung_kategorie' AND schluessel='ruecklage_verbraucht');
UPDATE zahlung SET bezahlt='nein' WHERE bezahlt='n/a';
