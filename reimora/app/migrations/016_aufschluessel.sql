-- 0.13.1 (Luna 9): Schlüssel für Küche und Stellplatz nachtragen, damit die
-- Einnahmen-Aufschlüsselung (auswertung.einnahmen_alle_aufschl) über schluessel
-- statt über Anzeigetexte zuordnet. Bestehende umbenannte Zeilen bleiben unberührt
-- (schluessel IS NULL) und fallen dann auf „sonstiges“.
UPDATE werteliste SET schluessel='kueche'      WHERE liste='zahlung_kategorie' AND text='Küche'      AND schluessel IS NULL;
UPDATE werteliste SET schluessel='stellplatz' WHERE liste='zahlung_kategorie' AND text='Stellplatz' AND schluessel IS NULL;
