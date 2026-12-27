"""MCP über JSON-RPC 2.0 und Streamable HTTP."""
import hashlib
import hmac
import json
import logging
import time
from collections import defaultdict, deque
from datetime import date

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from . import config, db
from .core import Fehler

PROTOCOL_VERSION = "2025-06-18"
MAX_REQUEST_BYTES = 1 << 20
MAX_RESPONSE_BYTES = 64 << 10
MAX_RECORDS = 50
RATE_LIMIT = 60
RATE_WINDOW = 60
OFFSET = {"type": "integer", "minimum": 0, "multipleOf": MAX_RECORDS}
router = APIRouter()
_rate: dict[bytes, deque] = defaultdict(deque)
log = logging.getLogger(__name__)


def _error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _schema(properties=None, required=()):
    return {"type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}


STRING = {"type": "string"}
INTEGER = {"type": "integer"}
BOOLEAN = {"type": "boolean"}
OBJEKTE = {"type": "array", "items": {"type": "object"}}
INTEGERS = {"type": "array", "items": INTEGER}


TOOLS = [
    {"name": "suche", "description": "Lokale Volltextsuche über Buchungen, Tickets (Vorgänge) mit Einträgen, Kontakte, Objekte, Mietverhältnisse, Ereignisse, Verträge, Soll-Zeilen und Verlaufs-Begründungen. Treffer: typ (zahlung|vorgang|eintrag|kontakt|objekt|mietverhaeltnis|ereignis|vertrag|sollstellung|aenderung), id, titel, auszug.",
     "inputSchema": _schema({"q": STRING, "offset": OFFSET}, ("q",))},
    {"name": "uebersicht", "description": "Jahresübersicht und Mietstatus.",
     "inputSchema": _schema({"jahr": INTEGER})},
    {"name": "auswertung", "description": "Jahresauswertung der Buchungen, inkl. WEG-Topf (weg_topf_cent = Bestand kumuliert: "
     "Erhaltungsrücklage + Vorschuss WEG − Häkchen-Zeilen), Zufluss/Minderung je Jahr, alle Einnahmen "
     "(einnahmen_alle_cent) und steuerrelevante Einnahmen (einnahmen_cent).",
     "inputSchema": _schema({"jahr": INTEGER}, ("jahr",))},
    {"name": "kontakte", "description": "Sichtbare Kontakte auflisten.", "inputSchema": _schema()},
    {"name": "objekte", "description": "Objekte auflisten.", "inputSchema": _schema()},
    {"name": "mietverhaeltnisse", "description": "Mietverhältnisse auflisten.", "inputSchema": _schema()},
    {"name": "zahlungen", "description": "Zahlungen nach Jahr, Kategorie, Steuerart, Richtung, "
     "Zahlungsstatus, WEG-Topf-Menge oder Zeitraum filtern. topf=true liefert die Topf-Menge "
     "(Kategorie Erhaltungsrücklage/Vorschuss WEG oder Häkchen), von/bis (JJJJ-MM-TT) filtern auf "
     "COALESCE(datum_zahlung, datum_rechnung, faellig) — Zeilen ohne Datum fallen dann raus.",
     "inputSchema": _schema({"jahr": INTEGER, "kategorie": STRING, "steuerart": STRING, "richtung": STRING,
                             "bezahlt": STRING, "topf": BOOLEAN, "von": STRING, "bis": STRING, "offset": OFFSET})},
    {"name": "zahlung_detail", "description": "Eine Zahlung mit Änderungsverlauf laden.",
     "inputSchema": _schema({"id": INTEGER}, ("id",))},
    {"name": "vorgaenge", "description": "Tickets (Vorgänge) filtern und auflisten.",
     "inputSchema": _schema({"status": STRING, "kategorie": STRING, "q": STRING, "offset": OFFSET})},
    {"name": "vorgang_detail", "description": "Einen Vorgang mit Einträgen und Verlauf laden.",
     "inputSchema": _schema({"id": INTEGER}, ("id",))},
    {"name": "vorgang_neu", "description": "Ein Ticket (Tickets, intern Vorgänge) anlegen. Pflicht: titel; kategorie, "
     "frist (JJJJ-MM-TT), richtung (ein|aus — Richtung des Tickets, optional), kontakt_id, objekt_id, tags optional. "
     "Anhänge nur über die Oberfläche.",
     "inputSchema": _schema({"titel": STRING, "kategorie": STRING, "frist": STRING, "fristhinweis": STRING,
                              "richtung": STRING, "kontakt_id": INTEGER, "objekt_id": INTEGER,
                              "beschreibung": STRING, "status": STRING,
                              "tags": {"type": "array", "items": STRING}}, ("titel",))},
    {"name": "eintrag_neu", "description": "Einen Verlaufseintrag an ein Ticket (Vorgang) anhängen. Pflicht: vorgang_id, text; art z. B. Notiz, E-Mail, Telefon.",
     "inputSchema": _schema({"vorgang_id": INTEGER, "datum": STRING, "zeit": STRING, "art": STRING,
                              "richtung": STRING, "text": STRING},
                             ("vorgang_id", "text"))},
    {"name": "vorgang_aendern", "description": "Ein Ticket (Vorgang) mit Änderungsverlauf aktualisieren (Titel, Kategorie, "
     "Status, Frist, Richtung ein|aus — leer löscht sie, Kontakt, Objekt, Beschreibung, Tags). grund (Pflicht).",
     "inputSchema": _schema({"id": INTEGER, "titel": STRING, "kategorie": STRING, "status": STRING,
                              "frist": STRING, "fristhinweis": STRING, "richtung": STRING, "kontakt_id": INTEGER,
                              "objekt_id": INTEGER, "beschreibung": STRING, "tags": {"type": "array", "items": STRING},
                              "grund": STRING}, ("id", "grund"))},
    {"name": "mieteingang_neu", "description": "Mieteingang erfassen; Zuordnung berechnet das Backend.",
     "inputSchema": _schema({"datum": STRING, "betrag": STRING, "von": STRING, "notiz": STRING,
                              "mietverhaeltnis_id": INTEGER}, ("datum", "betrag"))},
    {"name": "ausgabe_neu", "description": "Ausgabe mit Steuerzuordnung erfassen. weg_topf=true markiert die Buchung als Minderung "
     "des WEG-Topfs (Betrag = Anteil, den die WEG mitteilt; nur bewusst setzen). Kategorie 'Vorschuss WEG' ist eine normale "
     "Ausgabe mit steuerart='keine' (zählt in Ausgaben und Topf, nie in Steuer-Summen). steueranteil_prozent 1–100 "
     "(Default 100), AfA immer 100.",
     "inputSchema": _schema({"verwendung": STRING, "betrag": STRING, "kategorie": STRING, "steuerart": STRING,
                              "datum_rechnung": STRING, "rechnungsnr": STRING, "faellig": STRING, "bezahlt": STRING,
                              "datum_zahlung": STRING, "empfaenger": STRING, "notiz": STRING, "vorgang_id": INTEGER,
                              "steuerjahr": INTEGER, "quelle": STRING, "weg_topf": BOOLEAN,
                              "steueranteil_prozent": INTEGER},
                             ("verwendung", "betrag", "kategorie", "steuerart"))},
    {"name": "soll_aendern", "description": "Eine Sollstellung mit Grund als Betrag oder Prozent anpassen. "
     "Nur unbezahlte Zeilen ohne Zuordnung ab dem laufenden Monat; bezahlte/abgeschlossene Zeilen werden abgewiesen.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING, "betrag": STRING, "prozent": STRING},
                             ("id", "grund"))},
    {"name": "finanz_export", "description": "Finanz-Export (Excel „Bücher“, für die Steuer) erzeugen; von/bis als JJJJ-MM-TT, "
     "ohne Angabe alle Jahre. Antwort: Dateiname, Größe, Zeilen (Datei liegt im Exporte-Ordner).",
     "inputSchema": _schema({"von": STRING, "bis": STRING})},
    {"name": "vollexport", "description": "Vollexport (lesbares Backup aller App-Tabellen als Excel, inkl. Blatt Anhänge) "
     "erzeugen; von/bis als JJJJ-MM-TT filtern datierte Zeilen. Antwort: Dateiname, Größe, Zeilen.",
     "inputSchema": _schema({"von": STRING, "bis": STRING})},
    # --- Schreibwerkzeuge für alles, was die Oberfläche kann (Umbau 2). Beträge als Text (z. B. "1.234,56"), Daten JJJJ-MM-TT.
    {"name": "kontakt_neu", "description": "Kontakt anlegen (auch Handwerker: rolle=Handwerker). Pflicht: name. "
     "Rollen z. B. Mieter, Verwalter, Bauträger, Handwerker, Behörde, Bank, Versicherung, Sonstiges.",
     "inputSchema": _schema({"name": STRING, "rolle": STRING, "email": STRING, "telefon": STRING, "adresse": STRING,
                              "notiz": STRING}, ("name",))},
    {"name": "kontakt_aendern", "description": "Kontakt ändern (nur angegebene Felder); grund (Pflicht) landet im Änderungsverlauf.",
     "inputSchema": _schema({"id": INTEGER, "name": STRING, "rolle": STRING, "email": STRING, "telefon": STRING,
                              "adresse": STRING, "notiz": STRING, "grund": STRING}, ("id", "grund"))},
    {"name": "objekt_neu", "description": "Objekt (Wohnung) anlegen. Pflicht: bezeichnung; typ vermietet|selbstgenutzt. "
     "Optionale Steuerangaben: bodenwert (Euro-Text), afa_beginn (JJJJ-MM), afa_methode (linear|degressiv), "
     "afa_wechsel_jahr (nur degressiv) — AfA ist nur an einem Objekt möglich.",
     "inputSchema": _schema({"bezeichnung": STRING, "typ": STRING, "einheit": STRING, "adresse": STRING,
                              "stellplatz": STRING, "keller": STRING, "notiz": STRING, "bodenwert": STRING,
                              "bodenwert_cent": INTEGER, "afa_beginn": STRING, "afa_methode": STRING,
                              "afa_wechsel_jahr": INTEGER}, ("bezeichnung",))},
    {"name": "objekt_aendern", "description": "Objekt ändern (nur angegebene Felder); grund (Pflicht) landet im Änderungsverlauf. "
     "Steuerfelder wie bei objekt_neu (leer = löschen).",
     "inputSchema": _schema({"id": INTEGER, "bezeichnung": STRING, "typ": STRING, "einheit": STRING, "adresse": STRING,
                              "stellplatz": STRING, "keller": STRING, "notiz": STRING, "bodenwert": STRING,
                              "bodenwert_cent": INTEGER, "afa_beginn": STRING, "afa_methode": STRING,
                              "afa_wechsel_jahr": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "mietverhaeltnis_neu", "description": "Mietverhältnis anlegen; Sollstellungen entstehen automatisch. "
     "Pflicht: objekt_id, beginn, mieter_kontakt_ids (mindestens ein Kontakt). Mitbewohner: Liste aus {name, verhaeltnis}. "
     "Beträge (grundmiete, stellplatz, kueche, nebenkosten_vz, kaution) als Text.",
     "inputSchema": _schema({"objekt_id": INTEGER, "beginn": STRING, "ende": STRING, "mieter_kontakt_ids": INTEGERS,
                              "mitbewohner": OBJEKTE, "grundmiete": STRING, "stellplatz": STRING, "kueche": STRING,
                              "nebenkosten_vz": STRING, "kaution": STRING, "kaution_anlage": STRING,
                              "faellig_tag": INTEGER, "notiz": STRING}, ("objekt_id", "beginn", "mieter_kontakt_ids"))},
    {"name": "mietverhaeltnis_aendern", "description": "Mietverhältnis ändern: beginn, ende (leer = offen), kaution, "
     "kaution_anlage, faellig_tag (1–28), notiz. Mietbeträge ändert mietanpassung_neu. grund (Pflicht).",
     "inputSchema": _schema({"id": INTEGER, "beginn": STRING, "ende": STRING, "kaution": STRING, "kaution_anlage": STRING,
                              "faellig_tag": INTEGER, "notiz": STRING, "grund": STRING}, ("id", "grund"))},
    {"name": "person_neu", "description": "Person an ein Mietverhältnis hängen. rolle=Mieter: kontakt_id ODER name "
     "(legt den Kontakt mit Rolle Mieter an); rolle=Mitbewohner braucht verhaeltnis und name (ohne kontakt_id) — "
     "mit kontakt_id kommt der Name aus dem Kontakt (Rolle Sonstiges beim Anlegen).",
     "inputSchema": _schema({"mietverhaeltnis_id": INTEGER, "rolle": STRING, "kontakt_id": INTEGER, "name": STRING,
                              "verhaeltnis": STRING, "einzug": STRING, "auszug": STRING, "notiz": STRING},
                             ("mietverhaeltnis_id", "rolle"))},
    {"name": "person_aendern", "description": "Person eines Mietverhaeltnisses ändern (nur angegebene Felder; grund Pflicht). "
     "name ohne kontakt_id legt bei Mietern einen Kontakt an; Kontaktdaten (Name, E-Mail, Telefon, Adresse, Notiz) "
     "ändert kontakt_aendern.",
     "inputSchema": _schema({"mietverhaeltnis_id": INTEGER, "person_id": INTEGER, "kontakt_id": INTEGER, "name": STRING,
                              "verhaeltnis": STRING, "einzug": STRING, "auszug": STRING, "notiz": STRING, "grund": STRING},
                             ("mietverhaeltnis_id", "person_id", "grund"))},
    {"name": "person_loeschen", "description": "Person aus einem Mietverhältnis entfernen (Grund Pflicht; der letzte Mieter bleibt).",
     "inputSchema": _schema({"mietverhaeltnis_id": INTEGER, "person_id": INTEGER, "grund": STRING},
                             ("mietverhaeltnis_id", "person_id", "grund"))},
    {"name": "mietanpassung_neu", "description": "Mieterhöhung/-änderung ab einem Monat (ab_monat JJJJ-MM); nicht genannte "
     "Beträge bleiben wie bisher. Sollstellungen werden nachgezogen.",
     "inputSchema": _schema({"mietverhaeltnis_id": INTEGER, "ab_monat": STRING, "grundmiete": STRING, "stellplatz": STRING,
                              "kueche": STRING, "nebenkosten_vz": STRING, "grund": STRING}, ("mietverhaeltnis_id", "ab_monat"))},
    {"name": "sollstellung_neu", "description": "Fehlende Sollstellungen eines Mietverhältnisses erzeugen (idempotent), "
     "optional bis Monat JJJJ-MM; ohne Angabe gilt der Standardzeitraum.",
     "inputSchema": _schema({"mietverhaeltnis_id": INTEGER, "bis": STRING}, ("mietverhaeltnis_id",))},
    {"name": "eintrag_aendern", "description": "Verlaufseintrag eines Tickets (Vorgangs) ändern: datum, zeit, art, richtung, text. grund (Pflicht).",
     "inputSchema": _schema({"id": INTEGER, "datum": STRING, "zeit": STRING, "art": STRING, "richtung": STRING,
                              "text": STRING, "grund": STRING}, ("id", "grund"))},
    {"name": "anhang_loeschen", "description": "Anhang endgültig löschen (Datei, Verknüpfung, Verlauf). Grund Pflicht. "
     "Hochladen geht nur über die Oberfläche (max. 20 MB).",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "zahlung_neu", "description": "Allgemeine Buchung anlegen (Ausgabe oder Einnahme). Pflicht: verwendung, betrag; "
     "richtung Ausgabe|Einnahme, kategorie, steuerart, datum_zahlung/datum_rechnung, bezahlt ja|nein. "
     "Für Miete eher mieteingang_neu, für Ausgaben ausgabe_neu. weg_topf=true mindert den WEG-Topf "
     "(Ausgaben und Einnahmen gleich, betragsrichtig). Kategorie 'Vorschuss WEG' = Zufluss an die WEG "
     "(Ausgabe, steuerart='keine'); ihre Rückzahlung ist eine Einnahme derselben Kategorie MIT weg_topf=true "
     "(mindernd) — steuerrelevante Einnahmen hängen am Flag der Kategorie. Auf Ausgaben der Kategorien "
     "Erhaltungsrücklage und Vorschuss WEG ist weg_topf verboten (zählen schon über die Kategorie). "
     "steueranteil_prozent 1–100 (Default 100), AfA immer 100.",
     "inputSchema": _schema({"verwendung": STRING, "betrag": STRING, "richtung": STRING, "kategorie": STRING,
                              "steuerart": STRING, "datum_rechnung": STRING, "datum_zahlung": STRING, "faellig": STRING,
                              "bezahlt": STRING, "empfaenger": STRING, "rechnungsnr": STRING, "quelle": STRING,
                              "notiz": STRING, "steuerjahr": INTEGER, "grund": STRING, "mietverhaeltnis_id": INTEGER,
                              "vorgang_id": INTEGER, "weg_topf": BOOLEAN, "steueranteil_prozent": INTEGER},
                             ("verwendung", "betrag"))},
    {"name": "zahlung_aendern", "description": "Buchung ändern. Grund Pflicht (Änderungsverlauf). Felder: verwendung, "
     "empfaenger, kategorie, steuerart, datum_rechnung, rechnungsnr, faellig, datum_zahlung, quelle, notiz, "
     "bezahlt, vorgang_id, steuerjahr, weg_topf (Minderung des WEG-Topfs, Ausgaben und Einnahmen), betrag "
     "(Euro-Text wie beim Anlegen, > 0 — das Vorzeichen setzt die Richtung; nur aktive Buchungen, nicht bei "
     "Vorgangsbuchungen Mieteingang/WEG-Zahlung oder Storno-Zeilen). Richtung bleibt gesperrt (Storno + neue "
     "Buchung), betrag_cent als Eingabe ist abgelehnt. steueranteil_prozent 1–100 (Default 100), AfA immer 100.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING, "verwendung": STRING, "empfaenger": STRING,
                              "kategorie": STRING, "steuerart": STRING, "datum_rechnung": STRING, "rechnungsnr": STRING,
                              "faellig": STRING, "datum_zahlung": STRING, "quelle": STRING, "notiz": STRING,
                              "bezahlt": STRING, "vorgang_id": INTEGER, "steuerjahr": INTEGER, "weg_topf": BOOLEAN,
                              "betrag": STRING, "steueranteil_prozent": INTEGER}, ("id", "grund"))},
    {"name": "zahlung_ausblenden", "description": "Buchung ausblenden (Grund Pflicht; zählt dann nicht mehr, bleibt im Verlauf).",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "zahlung_wiederherstellen", "description": "Ausgeblendete Buchung wiederherstellen.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id",))},
    {"name": "zahlung_storno", "description": "Buchung stornieren: Gegenbuchung mit Grund (Pflicht), optional datum.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING, "datum": STRING}, ("id", "grund"))},
    {"name": "zuordnung_setzen", "description": "Einnahme Sollstellungen zuordnen. zuordnungen: Liste aus "
     "{sollstellung_id, betrag_cent} (Cent, positiv); Summe höchstens der noch freie Betrag. grund (Pflicht).",
     "inputSchema": _schema({"zahlung_id": INTEGER, "zuordnungen": OBJEKTE, "grund": STRING}, ("zahlung_id", "zuordnungen", "grund"))},
    {"name": "vorgang_status_setzen", "description": "Status eines Tickets (Vorgangs) setzen: neu, in Arbeit, "
     "wartet auf Antwort, erledigt, geschlossen. Nur von Hand/auf Anweisung, nie automatisch. grund (Pflicht).",
     "inputSchema": _schema({"id": INTEGER, "status": STRING, "grund": STRING}, ("id", "status", "grund"))},
    {"name": "wertelisten", "description": "Alle pflegbaren Wertelisten mit je id, text, schluessel (nur Systemwerte), "
     "gilt_fuer und steuerrelevant (nur Buchungskategorie) sowie verwendet-Zähler, alphabetisch: Kontakt-Rolle, "
     "Ticket-Kategorie, Eintrag-Art, Vertragsart, Zähler-Einheit, Buchungskategorie.",
     "inputSchema": _schema()},
    {"name": "werteliste_neu", "description": "Wertelisten-Eintrag anlegen. Pflicht: liste, text (je Liste eindeutig, "
     "max. 60 Zeichen); gilt_fuer (ausgabe|einnahme|beide) nur und Pflicht bei liste=zahlung_kategorie; "
     "steuerrelevant (0/1, Standard ja) nur bei liste=zahlung_kategorie (filtert Steuer-Bereich und Export bei Einnahmen).",
     "inputSchema": _schema({"liste": STRING, "text": STRING, "gilt_fuer": STRING, "steuerrelevant": INTEGER}, ("liste", "text"))},
    {"name": "werteliste_umbenennen", "description": "Wertelisten-Eintrag umbenennen — auch benutzte (die Anzeige ändert "
     "sich überall, Speicherung ist die id). gilt_fuer und steuerrelevant nur bei Buchungskategorie.",
     "inputSchema": _schema({"id": INTEGER, "text": STRING, "gilt_fuer": STRING, "steuerrelevant": INTEGER}, ("id", "text"))},
    {"name": "werteliste_loeschen", "description": "Unbenutzten Wertelisten-Eintrag löschen. In Benutzung → Fehler "
     "(erst Verwendung umstellen); der letzte Eintrag einer Liste bleibt.",
     "inputSchema": _schema({"id": INTEGER}, ("id",))},
    {"name": "mietverhaeltnis_detail", "description": "Ein Mietverhältnis mit Personen, Ereignissen (Chronik), Zählerständen (mit Verbrauch) und Tickets des Mieters laden.",
     "inputSchema": _schema({"id": INTEGER}, ("id",))},
    {"name": "objekt_detail", "description": "Ein Objekt mit Mietverhältnissen, Ereignissen, Zählern, Verträgen und Tickets laden.",
     "inputSchema": _schema({"id": INTEGER}, ("id",))},
    {"name": "ereignis_neu", "description": "Ereignis anlegen (Chronik-Eintrag, kein Ticket). Pflicht: art, datum (JJJJ-MM-TT) und Bezug genau "
     "Mietverhältnis ODER Objekt ODER WEG (weg_id). Mietverhältnis: Einzug|Jahresabrechnung|Auszug|Sonstiges; "
     "Objekt: Jahresversammlung; WEG: Jahresversammlung|Verwalterwechsel|Wirtschaftsplan|Jahresabrechnung|Sonderumlage|Sonstiges. "
     "Sonstiges braucht titel. Jahresabrechnung: jahr Pflicht, betrag_cent (Nachzahlung +, Guthaben −), zahlung_id optional; "
     "anpassung {ab_monat JJJJ-MM, grundmiete?, stellplatz?, kueche?, nebenkosten_vz? (Text), grund?} legt in derselben "
     "Transaktion die Mietanpassung an (nicht genannte Beträge bleiben wie bisher). Einzug/Auszug: kaution_datum, kaution_cent (>= 0); "
     "Auszug auch zahlung_id. Am WEG: Verwalterwechsel schreibt verwaltung_kontakt_id/iban/bic/kontoinhaber in den WEG-Eintrag "
     "(notiz oder grund Pflicht); Wirtschaftsplan setzt mit ab_monat (JJJJ-MM) und einheiten [{einheit_id, hausgeld, ruecklage (Text)}] "
     "neue Werte — unbezahlte, nicht manuelle Sollstellungen ab diesem Monat werden angepasst, bezahlte bleiben (Abweichung wird gemeldet); "
     "Rückdatierung wirkt nur auf Unbezahltes. verweis = Drive-Link/Ordner.",
     "inputSchema": _schema({"mietverhaeltnis_id": INTEGER, "objekt_id": INTEGER, "weg_id": INTEGER, "art": STRING, "datum": STRING,
                              "titel": STRING, "notiz": STRING, "verweis": STRING, "jahr": INTEGER, "betrag_cent": INTEGER,
                              "kaution_datum": STRING, "kaution_cent": INTEGER, "zahlung_id": INTEGER,
                              "verwaltung_kontakt_id": INTEGER, "iban": STRING, "bic": STRING, "kontoinhaber": STRING,
                              "ab_monat": STRING, "einheiten": OBJEKTE, "grund": STRING,
                              "anpassung": {"type": "object"}}, ("art", "datum"))},
    {"name": "ereignis_aendern", "description": "Ereignis ändern (nur angegebene Felder; Art und Bezug sind fest, leerer Text löscht ein Feld). "
     "Buchung und Mietanpassung bleiben unberührt. grund (Pflicht) landet im Änderungsverlauf.",
     "inputSchema": _schema({"id": INTEGER, "datum": STRING, "titel": STRING, "notiz": STRING, "verweis": STRING,
                              "jahr": INTEGER, "betrag_cent": INTEGER, "kaution_datum": STRING, "kaution_cent": INTEGER,
                              "zahlung_id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "ereignis_loeschen", "description": "Ereignis löschen (Grund Pflicht). Verknüpfte Buchung/Mietanpassung bleiben bestehen.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "zaehler_neu", "description": "Zähler an einem Objekt anlegen. Pflicht: objekt_id, bezeichnung; nummer (Zählernummer, z. B. '1 DZG00 6155 5073'), "
     "einheit (Standard kWh, z. B. m³, MWh), notiz optional. Optional in derselben Transaktion der erste Zählerstand: "
     "mietverhaeltnis_id + datum + wert (+ stand_notiz).",
     "inputSchema": _schema({"objekt_id": INTEGER, "bezeichnung": STRING, "nummer": STRING, "einheit": STRING, "notiz": STRING,
                              "mietverhaeltnis_id": INTEGER, "datum": STRING, "wert": STRING, "stand_notiz": STRING},
                             ("objekt_id", "bezeichnung"))},
    {"name": "zaehler_aendern", "description": "Zähler ändern: bezeichnung, nummer, einheit, notiz. grund (Pflicht).",
     "inputSchema": _schema({"id": INTEGER, "bezeichnung": STRING, "nummer": STRING, "einheit": STRING, "notiz": STRING, "grund": STRING},
                             ("id", "grund"))},
    {"name": "zaehler_loeschen", "description": "Zähler löschen (Grund Pflicht); seine Zählerstände werden mitgelöscht (Kaskade, Verlauf).",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "zaehlerstand_neu", "description": "Zählerstand an einem Mietverhältnis erfassen. Pflicht: zaehler_id (gehört zum Objekt des "
     "Mietverhältnisses), mietverhaeltnis_id, datum, wert (Zahl >= 0 im deutschen Format, z. B. '1500,25' oder '1.234,5'). Verbrauch wird beim Lesen berechnet.",
     "inputSchema": _schema({"zaehler_id": INTEGER, "mietverhaeltnis_id": INTEGER, "datum": STRING, "wert": STRING, "notiz": STRING},
                             ("zaehler_id", "mietverhaeltnis_id", "datum", "wert"))},
    {"name": "zaehlerstand_aendern", "description": "Zählerstand ändern: datum, wert, notiz (Zähler und Mietverhältnis sind fest). grund (Pflicht).",
     "inputSchema": _schema({"id": INTEGER, "datum": STRING, "wert": STRING, "notiz": STRING, "grund": STRING}, ("id", "grund"))},
    {"name": "zaehlerstand_loeschen", "description": "Zählerstand löschen (Grund Pflicht).",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "vertrag_neu", "description": "Vertrag an einem Objekt festhalten (reine Info-Liste, keine Erinnerung). Pflicht: objekt_id, "
     "art (Versicherung|Finanzierung|Energie|Hausverwaltung|Sonstiges), bezeichnung; partner_kontakt_id, beginn, ende (JJJJ-MM-TT), "
     "kuendigungsfrist (Text), verweis (Drive-Link), notiz optional.",
     "inputSchema": _schema({"objekt_id": INTEGER, "art": STRING, "bezeichnung": STRING, "partner_kontakt_id": INTEGER,
                              "beginn": STRING, "ende": STRING, "kuendigungsfrist": STRING, "verweis": STRING, "notiz": STRING},
                             ("objekt_id", "art", "bezeichnung"))},
    {"name": "vertrag_aendern", "description": "Vertrag ändern (nur angegebene Felder; leerer Text löscht ein Feld). grund (Pflicht).",
     "inputSchema": _schema({"id": INTEGER, "art": STRING, "bezeichnung": STRING, "partner_kontakt_id": INTEGER, "beginn": STRING,
                              "ende": STRING, "kuendigungsfrist": STRING, "verweis": STRING, "notiz": STRING, "grund": STRING}, ("id", "grund"))},
    {"name": "vertrag_loeschen", "description": "Vertrag löschen (Grund Pflicht).",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    # --- Löschen mit Schranke (0.7.0): alles löschbar, Kaskade + Grund, Verlauf je Zeile.
    {"name": "kontakt_loeschen", "description": "Kontakt löschen (Grund Pflicht). Kaskade: alle Mietverhältnisse, in denen er Hauptmieter ist, "
     "mit vollem Umfang (Sollstellungen, Buchungen, Zählerstände, Ereignisse, Personen); Verweise an Tickets/Verträgen/anderen Mietverhältnissen werden gelöst.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "objekt_loeschen", "description": "Objekt löschen (Grund Pflicht). Kaskade: alle Mietverhältnisse des Objekts (voller Umfang), "
     "Zähler mit Zählerständen, Verträge, Objekt-Ereignisse; Verweise an Tickets/Dateizuordnungen werden gelöst.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "mietverhaeltnis_loeschen", "description": "Mietverhältnis löschen (Grund Pflicht). Kaskade: Mietanpassungen, Sollstellungen mit "
     "Zuordnungen, Buchungen des Mietverhältnisses (mit Zuordnungen, Storno-Paare), Zählerstände, Ereignisse, Personen.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "mietanpassung_loeschen", "description": "Mietanpassung löschen (Grund Pflicht); Sollstellungen bleiben unverändert, "
     "Ereignis-Verknüpfung wird gelöst.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "sollstellung_loeschen", "description": "Sollstellung löschen (Grund Pflicht). Kaskade: ihre Zuordnungen (Buchung bleibt).",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "vorgang_loeschen", "description": "Ticket (Vorgang) löschen (Grund Pflicht). Kaskade: Einträge, Tags, Anhangsverknüpfungen "
     "(Dateien bleiben); Verweise an Buchungen/Dateizuordnungen werden gelöst.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "eintrag_loeschen", "description": "Verlaufseintrag eines Tickets löschen (Grund Pflicht); Anhangsverknüpfungen werden mitgelöscht (Dateien bleiben).",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "zahlung_loeschen", "description": "Buchung endgültig löschen (Grund Pflicht). Kaskade: Zuordnungen; eine stornierte Buchung "
     "löscht das Storno-Paar mit. Summen ändern sich entsprechend.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    # --- WEG und Monatsvorgänge (0.10.0, Block B)
    {"name": "wege", "description": "WEG-Einträge auflisten (mit Anzahl Einheiten und offenen Monaten).",
     "inputSchema": _schema()},
    {"name": "weg_detail", "description": "Einen WEG-Eintrag mit Einheiten (Hausgeld und enthaltener Erhaltungsrücklage), offenen Monaten, Ereignissen und "
     "Änderungsverlauf laden.",
     "inputSchema": _schema({"id": INTEGER}, ("id",))},
    {"name": "weg_neu", "description": "WEG-Eintrag anlegen (wie ein Mietverhältnis, U-35). Pflicht: bezeichnung, beginn (JJJJ-MM-TT), "
     "einheiten: Liste aus {bezeichnung (z. B. 'Wohnung Nr. 20'), nummer?, anteil_tsd? (Tausendstel, nur speichern/anzeigen), "
     "hausgeld, ruecklage (Text; Erhaltungsrücklage ist Teil des Hausgelds)}. Optional: anschrift, verwaltung_kontakt_id, iban, bic, "
     "kontoinhaber, ende, notiz. Sollstellungen (laufender + Folgemonat) entstehen automatisch.",
     "inputSchema": _schema({"bezeichnung": STRING, "anschrift": STRING, "verwaltung_kontakt_id": INTEGER, "iban": STRING,
                              "bic": STRING, "kontoinhaber": STRING, "beginn": STRING, "ende": STRING, "notiz": STRING,
                              "einheiten": OBJEKTE}, ("bezeichnung", "beginn", "einheiten"))},
    {"name": "weg_aendern", "description": "WEG-Eintrag ändern (Stammdaten; Einheiten separat). grund (Pflicht).",
     "inputSchema": _schema({"id": INTEGER, "bezeichnung": STRING, "anschrift": STRING, "verwaltung_kontakt_id": INTEGER,
                              "iban": STRING, "bic": STRING, "kontoinhaber": STRING, "beginn": STRING, "ende": STRING,
                              "notiz": STRING, "grund": STRING}, ("id", "grund"))},
    {"name": "weg_einheit_neu", "description": "Einheit (Wohnung/Tiefgarage) an einen WEG-Eintrag hängen. Pflicht: bezeichnung, "
     "hausgeld, ruecklage (Text; Erhaltungsrücklage ist Teil des Hausgelds).",
     "inputSchema": _schema({"weg_id": INTEGER, "bezeichnung": STRING, "nummer": STRING, "anteil_tsd": INTEGER,
                              "hausgeld": STRING, "ruecklage": STRING, "grund": STRING},
                             ("weg_id", "bezeichnung", "hausgeld", "ruecklage"))},
    {"name": "weg_einheit_aendern", "description": "WEG-Einheit ändern (bezeichnung, nummer, anteil_tsd, hausgeld, ruecklage). "
     "grund (Pflicht). Unbezahlte Sollstellungen werden nachgezogen.",
     "inputSchema": _schema({"id": INTEGER, "bezeichnung": STRING, "nummer": STRING, "anteil_tsd": INTEGER,
                              "hausgeld": STRING, "ruecklage": STRING, "grund": STRING}, ("id", "grund"))},
    {"name": "weg_loeschen", "description": "WEG-Eintrag löschen (Grund Pflicht). Kaskade: Einheiten, WEG-Sollstellungen, Ereignisse am WEG.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "weg_einheit_loeschen", "description": "WEG-Einheit löschen (Grund Pflicht); ihre WEG-Sollstellungen werden mitgelöscht.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "mieteingang_offen", "description": "Offene Mieteingang-Monate auflisten: je (Mietverhaeltnis, Periode) die vier "
     "Soll-Zeilen (Miete, Stellplatz, Küche, Nebenkosten) mit Rest; künftige zählen nicht.",
     "inputSchema": _schema({"stand": STRING})},
    {"name": "mieteingang_monat", "description": "Monatsansicht Mieteingang laden (alle Soll-Zeilen der Periode).",
     "inputSchema": _schema({"mietverhaeltnis_id": INTEGER, "periode": STRING, "stand": STRING},
                            ("mietverhaeltnis_id", "periode"))},
    {"name": "mieteingang_bestaetigen", "description": "Monatsvorgang Mieteingang: eine Einnahme-Buchung über die Summe, "
     "Zuordnungen je Position. Pflicht: datum (JJJJ-MM-TT), periode (JJJJ-MM), positionen: Liste aus {sollstellung_id, "
     "haken (Standard true), betrag (Text, Standard = Soll), akzeptiert (bool: Soll = gezahlt), grund}. Haken weg setzt die "
     "Soll-Zeile auf 0 (Grund Pflicht, 'schuldet es nicht'); gezahlt < Soll ohne akzeptiert bleibt als Teilzahlung offen. "
     "mietverhaeltnis_id nur nötig, wenn mehrere existieren.",
     "inputSchema": _schema({"mietverhaeltnis_id": INTEGER, "periode": STRING, "datum": STRING, "grund": STRING,
                              "positionen": OBJEKTE}, ("periode", "datum", "positionen"))},
    {"name": "weg_monate_offen", "description": "Offene WEG-Zahlungs-Monate auflisten (je WEG und Periode).",
     "inputSchema": _schema({"stand": STRING})},
    {"name": "weg_soll_monat", "description": "Monatsansicht WEG-Zahlung laden: je Einheit Hausgeld und darin enthaltene "
     "Erhaltungsrücklage.",
     "inputSchema": _schema({"weg_id": INTEGER, "periode": STRING, "stand": STRING}, ("weg_id", "periode"))},
    {"name": "weg_zahlung_bestaetigen", "description": "Monatsvorgang WEG-Zahlung: je Einheit zwei Buchungen — "
     "„Hausgeld {Einheit} {Monat}“ (Ausgabe ohne Rücklagenanteil, Sofort) und „Erhaltungsrücklage {Einheit} {Monat}“ "
     "(positiv, steuerart 'keine', zählt in den WEG-Topf) — plus Verknüpfung auf der Soll-Zeile. Pflicht: weg_id, "
     "periode (JJJJ-MM), datum, einheiten: Liste aus {einheit_id, haken (Standard true), hausgeld, ruecklage "
     "(Text, Standard = Soll), akzeptiert (bool: Soll = gezahlt), grund}. Haken weg setzt die Soll-Zeile auf 0 "
     "(Grund Pflicht). Storno einer Buchung löst die Verknüpfung, der Monat gilt wieder als offen.",
     "inputSchema": _schema({"weg_id": INTEGER, "periode": STRING, "datum": STRING, "grund": STRING, "quelle": STRING,
                              "einheiten": OBJEKTE}, ("weg_id", "periode", "datum", "einheiten"))},
    # --- Darlehen / Kreditraten (0.14.0, dritter Turnus)
    {"name": "darlehen", "description": "Darlehen (Kredite) auflisten (mit Bank, Rate formatiert und Anzahl offener Monate).",
     "inputSchema": _schema()},
    {"name": "darlehen_detail", "description": "Ein Darlehen mit Feldern, Verlauf und allen Monaten (bezahlt/offen) laden.",
     "inputSchema": _schema({"id": INTEGER}, ("id",))},
    {"name": "darlehen_neu", "description": "Darlehen (Kredit) an einem Objekt anlegen. Pflicht: objekt_id, bezeichnung, "
     "rate (Euro-Text, monatliche Gesamtrate), erste_rate (JJJJ-MM). Optional: bank_kontakt_id, darlehensbetrag, "
     "beginn (JJJJ-MM-TT, Auszahlung), faellig_tag (1–31, Standard 28), start_zins/start_tilgung (Euro-Text, "
     "Vorbelegung der Bestätigungsmaske), sollzins, tilgungssatz, zinsbindung, laufzeit, sondertilgung, notiz. "
     "Sollstellungen (erste Rate bis heute+1 Monat) entstehen automatisch.",
     "inputSchema": _schema({"objekt_id": INTEGER, "bezeichnung": STRING, "bank_kontakt_id": INTEGER,
                              "darlehensbetrag": STRING, "rate": STRING, "beginn": STRING, "erste_rate": STRING,
                              "faellig_tag": INTEGER, "start_zins": STRING, "start_tilgung": STRING,
                              "sollzins": STRING, "tilgungssatz": STRING, "zinsbindung": STRING, "laufzeit": STRING,
                              "sondertilgung": STRING, "notiz": STRING},
                             ("objekt_id", "bezeichnung", "rate", "erste_rate"))},
    {"name": "darlehen_aendern", "description": "Darlehen ändern (nur angegebene Felder; Felder wie darlehen_neu). "
     "grund (Pflicht) landet im Änderungsverlauf; unbezahlte Sollstellungen werden nachgezogen.",
     "inputSchema": _schema({"id": INTEGER, "bezeichnung": STRING, "bank_kontakt_id": INTEGER,
                              "darlehensbetrag": STRING, "rate": STRING, "beginn": STRING, "erste_rate": STRING,
                              "faellig_tag": INTEGER, "start_zins": STRING, "start_tilgung": STRING,
                              "sollzins": STRING, "tilgungssatz": STRING, "zinsbindung": STRING, "laufzeit": STRING,
                              "sondertilgung": STRING, "notiz": STRING, "grund": STRING}, ("id", "grund"))},
    {"name": "darlehen_loeschen", "description": "Darlehen löschen (Grund Pflicht). Kaskade: Darlehen-Sollstellungen "
     "und Zahlungs-Verknüpfungen; die gebuchten Zahlungen bleiben bestehen.",
     "inputSchema": _schema({"id": INTEGER, "grund": STRING}, ("id", "grund"))},
    {"name": "darlehen_offen", "description": "Offene Kreditraten-Monate auflisten (je Darlehen und Periode, mit "
     "offenem Betrag und ueberfaellig = fällig < Stichtag).",
     "inputSchema": _schema({"stand": STRING})},
    {"name": "darlehen_soll_monat", "description": "Monatsansicht Kreditrate laden: Rate, fällig, bezahlt, offen, "
     "gezahlte Zinsen/Tilgung und Vorbelegung (zuletzt bestätigte Aufteilung, sonst Startwerte).",
     "inputSchema": _schema({"darlehen_id": INTEGER, "periode": STRING, "stand": STRING},
                            ("darlehen_id", "periode"))},
    {"name": "darlehen_rate_bestaetigen", "description": "Monatsvorgang Kreditrate: bis zu zwei Ausgaben — "
     "„Zinsen {Bezeichnung} {Monat}“ (Kategorie Zinsen, Steuerart Finanzierung) und „Tilgung {Bezeichnung} {Monat}“ "
     "(Kategorie Tilgung, Steuerart 'keine', nur wenn > 0) — plus Verknüpfung auf der Soll-Zeile. Pflicht: "
     "darlehen_id, periode (JJJJ-MM), datum, zins und/oder tilgung (Euro-Text). Summe < Rate ohne akzeptiert = "
     "Teilzahlung (Monat bleibt offen); akzeptiert (bool) mit notiz (Pflicht, Grund) setzt das Soll dieses Monats "
     "auf die gebuchten Beträge. Storno einer Buchung löst die Verknüpfung (komponentenweise), der Monat gilt "
     "wieder als offen.",
     "inputSchema": _schema({"darlehen_id": INTEGER, "periode": STRING, "datum": STRING, "zins": STRING,
                              "tilgung": STRING, "zins_cent": INTEGER, "tilgung_cent": INTEGER,
                              "akzeptiert": BOOLEAN, "notiz": STRING},
                             ("darlehen_id", "periode", "datum"))},
]
_TOOL_MAP = {tool["name"]: tool for tool in TOOLS}


def _rate_limited(token: str) -> bool:
    now = time.monotonic()
    key = hashlib.sha256(token.encode()).digest()
    calls = _rate[key]
    while calls and calls[0] <= now - RATE_WINDOW:
        calls.popleft()
    if len(calls) >= RATE_LIMIT:
        return True
    calls.append(now)
    return False


def _validate_args(schema, args):
    if not isinstance(args, dict):
        return "arguments muss ein Objekt sein"
    for key in schema.get("required", []):
        if key not in args:
            return f"Pflichtfeld fehlt: {key}"
    props = schema.get("properties", {})
    for key, value in args.items():
        spec = props.get(key)
        if spec is None:
            return f"Unbekanntes Feld: {key}"
        typ = spec.get("type")
        valid = (typ == "string" and isinstance(value, str)
                 or typ == "integer" and isinstance(value, int) and not isinstance(value, bool)
                 or typ == "boolean" and isinstance(value, bool)
                 or typ == "array" and isinstance(value, list)
                 or typ == "object" and isinstance(value, dict))
        if not valid:
            return f"Ungültiger Typ für Feld: {key}"
        if key == "offset" and (value < 0 or value % MAX_RECORDS):
            return f"offset muss nichtnegativ und ein Vielfaches von {MAX_RECORDS} sein"
        if typ == "array":
            item_type = spec.get("items", {}).get("type")
            if item_type == "object":
                ok = all(isinstance(x, dict) for x in value)
            elif item_type == "string":
                ok = all(isinstance(x, str) for x in value)
            else:
                ok = all(isinstance(x, int) and not isinstance(x, bool) for x in value)
            if not ok:
                return f"Ungültiger Listeneintrag in Feld: {key}"
    return None


def _dispatch(name, args, conn):
    from . import core, erfassung, exporter, main, stammdaten, suche, vorgaenge
    offset = args.get("offset", 0)

    if name == "suche":
        page = suche.suchen(conn, args["q"], limit=MAX_RECORDS, offset=offset, mit_gesamt=True)
        return _page_result(page, offset)
    if name == "uebersicht":
        return main.uebersicht(args.get("jahr"), conn)
    if name == "auswertung":
        return main.auswertung_jahr(args["jahr"], conn=conn)
    if name == "kontakte":
        return main.kontakte(conn)
    if name == "objekte":
        return main.objekte(conn)
    if name == "mietverhaeltnisse":
        return stammdaten.liste(conn)
    if name == "zahlungen":
        von, bis = exporter.zeitraum(args.get("von"), args.get("bis"))     # 0.13.1 (L-81): neue Filter
        page = core.zahlungen_liste(conn, args.get("jahr"), args.get("kategorie"), args.get("steuerart"),
                                    richtung=args.get("richtung"), bezahlt=args.get("bezahlt"),
                                    topf=1 if args.get("topf") else None, von=von, bis=bis,
                                    limit=MAX_RECORDS, offset=offset, mit_gesamt=True)
        return _page_result(page, offset)
    if name == "zahlung_detail":
        return main.zahlung_detail(args["id"], conn)
    if name == "vorgaenge":
        page = vorgaenge.liste(conn, status=args.get("status"), kategorie=args.get("kategorie"), q=args.get("q"),
                               limit=MAX_RECORDS, offset=offset, mit_gesamt=True)
        return _page_result(page, offset)
    if name == "vorgang_detail":
        return vorgaenge.detail(conn, args["id"])
    if name == "vorgang_neu":
        return vorgaenge.anlegen(conn, args, wer="mcp")
    if name == "eintrag_neu":
        data = {k: v for k, v in args.items() if k != "vorgang_id"}
        return vorgaenge.eintrag_anlegen(conn, args["vorgang_id"], data, wer="mcp")
    if name == "vorgang_aendern":
        _grund(args)
        data = {k: v for k, v in args.items() if k not in ("id", "grund")}
        return vorgaenge.aendern(conn, args["id"], data, wer="mcp", grund=args.get("grund"))
    if name == "mieteingang_neu":
        return erfassung.mieteingang(conn, args, wer="mcp")
    if name == "ausgabe_neu":
        return erfassung.ausgabe(conn, args, wer="mcp")
    if name == "soll_aendern":
        return stammdaten.soll_aendern(conn, args["id"], args["grund"], args.get("betrag"),
                                       args.get("prozent"), wer="mcp")
    if name == "mietverhaeltnis_detail":
        return stammdaten.detail(conn, args["id"])
    if name == "objekt_detail":
        return stammdaten.objekt_detail(conn, args["id"])
    if name == "finanz_export":
        von, bis = exporter.zeitraum(args.get("von"), args.get("bis"))
        return exporter.finanz_export(conn, von=von, bis=bis)
    if name == "vollexport":
        von, bis = exporter.zeitraum(args.get("von"), args.get("bis"))
        return exporter.vollexport(conn, von=von, bis=bis)
    if name in ("wege", "weg_detail", "mieteingang_offen", "mieteingang_monat", "weg_monate_offen", "weg_soll_monat",
                "darlehen", "darlehen_detail", "darlehen_offen", "darlehen_soll_monat"):
        from . import weg as _weg
        if name == "wege":
            return _weg.liste(conn)
        if name == "weg_detail":
            return _weg.detail(conn, args["id"])
        if name == "darlehen":
            from . import darlehen as _dar
            return _dar.liste(conn)
        if name == "darlehen_detail":
            from . import darlehen as _dar
            return _dar.detail(conn, args["id"])
        stand = args.get("stand")
        heute = date.fromisoformat(stand) if stand else None
        if name == "mieteingang_offen":
            return core.mieteingang_monate(conn, heute)
        if name == "mieteingang_monat":
            return core.mieteingang_monat(conn, args["mietverhaeltnis_id"], args["periode"], heute)
        if name == "weg_monate_offen":
            return _weg.weg_monate(conn, heute)
        if name == "darlehen_offen":
            from . import darlehen as _dar
            return _dar.darlehen_monate(conn, heute)
        if name == "weg_soll_monat":
            return _weg.soll_monat(conn, args["weg_id"], args["periode"], heute)
        from . import darlehen as _dar
        return _dar.soll_monat(conn, args["darlehen_id"], args["periode"], heute)
    return _schreiben(name, args, conn)


def _ohne(args, *namen):
    return {k: v for k, v in args.items() if k not in namen}


def _ok(r, **extra):
    return {"ok": True, "id": r.get("id") if isinstance(r, dict) else None, **extra}


def _grund(args) -> str:
    """Grund-Pflicht für alle ändernden MCP-Werkzeuge (B4)."""
    g = (args.get("grund") or "").strip()
    if not g:
        raise Fehler("Änderung braucht einen Grund (Änderungsverlauf)")
    return g


def _schreiben(name, args, conn):
    """Schreibwerkzeuge: dünne Hüllen auf die Fachfunktionen (wer=mcp, knappe Rückgabe, nie Dateiinhalte)."""
    from . import core, dokumente, stammdaten, vorgaenge
    w = "mcp"
    if name == "kontakt_neu":
        return _ok(stammdaten.kontakt_anlegen(conn, args, wer=w))
    if name == "kontakt_aendern":
        _grund(args)
        return _ok(stammdaten.kontakt_aendern(conn, args["id"], _ohne(args, "id"), wer=w))
    if name == "objekt_neu":
        return _ok(stammdaten.objekt_anlegen(conn, args, wer=w))
    if name == "objekt_aendern":
        _grund(args)
        return _ok(stammdaten.objekt_aendern(conn, args["id"], _ohne(args, "id"), wer=w))
    if name == "mietverhaeltnis_neu":
        body = {**_ohne(args, "mieter_kontakt_ids"), "mieter": [{"kontakt_id": k} for k in args["mieter_kontakt_ids"]]}
        r = stammdaten.mv_neu(conn, body, wer=w)
        return _ok(r, mieter=r["mieter"], sollstellungen=len(r.get("sollstellungen") or []))
    if name == "mietverhaeltnis_aendern":
        _grund(args)
        r = stammdaten.aendern(conn, args["id"], _ohne(args, "id"), wer=w)
        return _ok(r, mieter=r["mieter"])
    if name == "person_neu":
        r = stammdaten.person_neu(conn, args["mietverhaeltnis_id"], args["rolle"], _ohne(args, "mietverhaeltnis_id", "rolle"), wer=w)
        return _ok(r, personen=len(r["personen"]))
    if name == "person_aendern":
        _grund(args)
        r = stammdaten.person_aendern(conn, args["mietverhaeltnis_id"], args["person_id"],
                                      _ohne(args, "mietverhaeltnis_id", "person_id"), wer=w)
        return _ok(r, personen=len(r["personen"]))
    if name == "person_loeschen":
        return stammdaten.person_entfernen(conn, args["mietverhaeltnis_id"], args["person_id"], args["grund"], wer=w)
    if name == "mietanpassung_neu":
        r = stammdaten.mietanpassung_neu(conn, args["mietverhaeltnis_id"], _ohne(args, "mietverhaeltnis_id"), wer=w)
        return {"ok": True, "id": args["mietverhaeltnis_id"], "sollstellungen": r}
    if name == "sollstellung_neu":
        r = core.sollstellungen_erzeugen(conn, args["mietverhaeltnis_id"], bis=args.get("bis"), wer=w)
        return {"ok": True, "id": args["mietverhaeltnis_id"], "sollstellungen": r}
    if name == "eintrag_aendern":
        _grund(args)
        r = vorgaenge.eintrag_aendern(conn, args["id"], _ohne(args, "id"), wer=w)
        return _ok(r, vorgang_id=r["vorgang_id"])
    if name == "anhang_loeschen":
        return dokumente.loeschen(conn, args["id"], args["grund"], wer=w)
    if name == "zahlung_neu":
        z = core.zahlung_anlegen(conn, args, wer=w)
        return _ok(z, betrag=z["betrag"], steuerjahr=z.get("steuerjahr"))
    if name == "zahlung_aendern":
        z = core.zahlung_aendern(conn, args["id"], _ohne(args, "id", "grund"), args["grund"], wer=w)
        return _ok(z, betrag=z["betrag"])
    if name == "zahlung_ausblenden":
        return _ok(core.ausblenden(conn, args["id"], args["grund"], wer=w), status="ausgeblendet")
    if name == "zahlung_wiederherstellen":
        return _ok(core.wiederherstellen(conn, args["id"], args.get("grund"), wer=w), status="aktiv")
    if name == "zahlung_storno":
        r = core.storno(conn, args["id"], args["grund"], wer=w, datum=args.get("datum"))
        return {"ok": True, "id": args["id"], "storno_id": r["storno"]["id"]}
    if name == "zuordnung_setzen":
        _grund(args)
        core.zuordnen(conn, args["zahlung_id"], args["zuordnungen"], wer=w, grund=args.get("grund"))
        return {"ok": True, "id": args["zahlung_id"], "zuordnungen": len(args["zuordnungen"])}
    if name == "vorgang_status_setzen":
        _grund(args)
        r = vorgaenge.aendern(conn, args["id"], {"status": args["status"]}, wer=w, grund=args.get("grund"))
        return _ok(r, nummer=r["nummer"], status=r["status"])
    if name in ("wertelisten", "werteliste_neu", "werteliste_umbenennen", "werteliste_loeschen"):
        from . import wertelisten as wl
        if name == "wertelisten":
            return wl.alle(conn)
        if name == "werteliste_neu":
            return {**wl.neu(conn, args["liste"], args["text"], args.get("gilt_fuer"), args.get("steuerrelevant"), wer=w), "ok": True}
        if name == "werteliste_umbenennen":
            return {**wl.umbenennen(conn, args["id"], args["text"], args.get("gilt_fuer"), args.get("steuerrelevant"), wer=w), "ok": True}
        return wl.loeschen(conn, args["id"], wer=w)
    return _schreiben_p5(name, args, conn)


def _schreiben_p5(name, args, conn):
    from . import core, ereignisse, vertraege, zaehler
    w = "mcp"
    if name == "ereignis_neu":
        r = ereignisse.anlegen(conn, args, wer=w)
        extra = {k: r[k] for k in ("sollstellungen", "sollstellungen_fehler") if k in r}
        return _ok(r, art=r["art"], mietanpassung_id=r["mietanpassung_id"], **extra)
    if name == "ereignis_aendern":
        _grund(args)
        return _ok(ereignisse.aendern(conn, args["id"], _ohne(args, "id"), wer=w))
    if name == "ereignis_loeschen":
        return ereignisse.loeschen(conn, args["id"], args["grund"], wer=w)
    if name == "zaehler_neu":
        return _ok(zaehler.zaehler_anlegen(conn, args, wer=w))
    if name == "zaehler_aendern":
        _grund(args)
        return _ok(zaehler.zaehler_aendern(conn, args["id"], _ohne(args, "id"), wer=w))
    if name == "zaehler_loeschen":
        return zaehler.zaehler_loeschen(conn, args["id"], args["grund"], wer=w)
    if name == "zaehlerstand_neu":
        r = zaehler.stand_anlegen(conn, args, wer=w)
        return _ok(r, verbrauch=r["verbrauch"])
    if name == "zaehlerstand_aendern":
        _grund(args)
        r = zaehler.stand_aendern(conn, args["id"], _ohne(args, "id"), wer=w)
        return _ok(r, verbrauch=r["verbrauch"])
    if name == "zaehlerstand_loeschen":
        return zaehler.stand_loeschen(conn, args["id"], args["grund"], wer=w)
    if name == "vertrag_neu":
        return _ok(vertraege.anlegen(conn, args, wer=w))
    if name == "vertrag_aendern":
        _grund(args)
        return _ok(vertraege.aendern(conn, args["id"], _ohne(args, "id"), wer=w))
    if name == "vertrag_loeschen":
        return vertraege.loeschen(conn, args["id"], args["grund"], wer=w)
    # --- WEG und Monatsvorgänge (0.10.0, Block B)
    if name == "weg_neu":
        from . import weg as _weg
        return _ok(_weg.neu(conn, args, wer=w))
    if name == "weg_aendern":
        from . import weg as _weg
        _grund(args)
        return _ok(_weg.aendern(conn, args["id"], _ohne(args, "id"), wer=w))
    if name == "weg_einheit_neu":
        from . import weg as _weg
        return _ok(_weg.einheit_neu(conn, args["weg_id"], _ohne(args, "weg_id"), wer=w))
    if name == "weg_einheit_aendern":
        from . import weg as _weg
        _grund(args)
        return _ok(_weg.einheit_aendern(conn, args["id"], _ohne(args, "id"), wer=w))
    if name == "mieteingang_bestaetigen":
        return _ok(core.mieteingang_bestaetigen(conn, args, wer=w))
    if name == "weg_zahlung_bestaetigen":
        from . import weg as _weg
        return _ok(_weg.zahlung_bestaetigen(conn, args, wer=w))
    # --- Darlehen / Kreditraten (0.14.0)
    if name == "darlehen_neu":
        from . import darlehen as _dar
        return _ok(_dar.neu(conn, args, wer=w))
    if name == "darlehen_aendern":
        from . import darlehen as _dar
        _grund(args)
        return _ok(_dar.aendern(conn, args["id"], _ohne(args, "id"), wer=w))
    if name == "darlehen_rate_bestaetigen":
        from . import darlehen as _dar
        r = _dar.rate_bestaetigen(conn, args, wer=w)
        return _ok(r, periode=r["periode"], buchungen=r["buchungen"], offene_monate=r["offene_monate"])
    if name == "darlehen_loeschen":   # über darlehen.loeschen, damit der FTS-Treffer verschwindet (Luna-Review Runde 1, Befund 3)
        from . import darlehen as _dar
        return _dar.loeschen(conn, args["id"], args["grund"], wer=w)
    loesch_tools = {"kontakt_loeschen": "kontakt", "objekt_loeschen": "objekt",
                    "mietverhaeltnis_loeschen": "mietverhaeltnis", "mietanpassung_loeschen": "mietanpassung",
                    "sollstellung_loeschen": "sollstellung", "vorgang_loeschen": "vorgang",
                    "eintrag_loeschen": "eintrag", "zahlung_loeschen": "zahlung",
                    "weg_loeschen": "weg", "weg_einheit_loeschen": "weg_einheit"}
    if name in loesch_tools:
        from . import loeschen
        return loeschen.loeschen(conn, loesch_tools[name], args["id"], args["grund"], wer=w)
    raise LookupError("Unbekanntes Werkzeug")


def _page_result(page, offset):
    daten, gesamt = page["daten"], page["gesamt"]
    naechster = offset + len(daten) if offset + len(daten) < gesamt else None
    return {"daten": daten, "offset": offset, "gesamt": gesamt, "gekuerzt": gesamt > len(daten),
            "mehr": naechster is not None, "naechster_offset": naechster}


def _trim_records(value, truncations=None, path=""):
    if truncations is None:
        truncations = []
    if isinstance(value, list):
        if len(value) > MAX_RECORDS:
            truncations.append((path or "Ergebnis", len(value)))
        return [_trim_records(item, truncations, f"{path}[{i}]") for i, item in enumerate(value[:MAX_RECORDS])]
    if isinstance(value, dict):
        return {key: _trim_records(item, truncations, f"{path}.{key}" if path else str(key))
                for key, item in value.items()}
    return value


def _bounded_json(body, status_code=200):
    encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_RESPONSE_BYTES:
        error = body.get("error") if isinstance(body, dict) else None
        code = error.get("code", -32000) if isinstance(error, dict) else -32000
        rid = body.get("id") if isinstance(body, dict) else None
        if isinstance(rid, bool) or not isinstance(rid, (str, int)) or len(str(rid)) > 128:
            rid = None
        body = {"jsonrpc": "2.0", "id": rid,
                "error": {"code": code, "message": "Fehlerantwort wegen Größenlimit gekürzt."}}
    return JSONResponse(body, status_code=status_code)


def _error_response(rid, code, message, status_code=200):
    return _bounded_json(_error(rid, code, message), status_code)


def _response(rid, result):
    body = {"jsonrpc": "2.0", "id": rid, "result": result}
    if len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > MAX_RESPONSE_BYTES:
        gekuerzt = {"content": [{"type": "text", "text": "Antwort gekürzt; der Aufruf ist ausgeführt. Bitte Ergebnis enger filtern."}],
                    "isError": False}
        if isinstance(result, dict) and "structuredContent" in result:
            gekuerzt["structuredContent"] = result["structuredContent"]
        body["result"] = gekuerzt
    return _bounded_json(body)


def _tool_result(value, is_error=False):
    truncations = []
    value = _trim_records(value, truncations)
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    content = [{"type": "text", "text": text}]
    if truncations:
        content.append({"type": "text", "text": " ".join(
            f"Liste gekürzt: {MAX_RECORDS} von {gesamt} Datensätzen ({pfad})." for pfad, gesamt in truncations)})
    result = {"content": content, "isError": is_error}
    page_keys = ("offset", "gesamt", "gekuerzt", "mehr", "naechster_offset")
    if isinstance(value, dict) and all(key in value for key in page_keys):
        result["structuredContent"] = {key: value[key] for key in page_keys}
    return result


def _audit(name, started, ok, message=None):
    conn = db.connect()
    try:
        conn.execute("INSERT INTO mcp_aufruf(werkzeug,quelle,dauer_ms,ok,fehlermeldung) VALUES (?,?,?,?,?)",
                     (str(name)[:100], "mcp", max(0, int((time.monotonic() - started) * 1000)), int(ok),
                      str(message)[:300] if message else None))
    finally:
        conn.close()


def _audit_best_effort(name, started, ok, message=None):
    try:
        _audit(name, started, ok, message)
    except Exception as exc:
        log.warning("MCP-Aufruf konnte nicht protokolliert werden (%s)", type(exc).__name__)


def _call_tool(rid, params):
    name = params.get("name") if isinstance(params.get("name"), str) else "(unbekannt)"
    started = time.monotonic()
    tool = _TOOL_MAP.get(name)
    if not tool:
        _audit_best_effort("(unbekannt)", started, False, "Unbekanntes Werkzeug")
        return _error_response(rid, -32602, "Unbekanntes Werkzeug")
    args = params.get("arguments", {})
    invalid = _validate_args(tool["inputSchema"], args)
    if invalid:
        _audit_best_effort(name, started, False, "Ungültige Werkzeugparameter")
        return _error_response(rid, -32602, invalid)
    conn = db.connect()
    try:
        result = _dispatch(name, args, conn)
    except Exception as exc:
        from .core import Fehler
        message = str(exc) if isinstance(exc, (Fehler, ValueError, LookupError)) else type(exc).__name__
        _audit_best_effort(name, started, False, type(exc).__name__)
        return _error_response(rid, -32000, message)
    else:
        _audit_best_effort(name, started, True)
        return _response(rid, _tool_result(result))
    finally:
        conn.close()


@router.api_route("/mcp", methods=["GET", "POST"])
async def endpoint(request: Request):
    token = config.mcp_token()
    if not token:
        return Response(status_code=404)
    if request.method == "GET":
        return Response(status_code=405, headers={"Allow": "POST"})

    supplied = request.headers.get("authorization", "")
    if supplied.lower().startswith("bearer "):
        supplied = supplied[7:].strip()
    else:
        supplied = request.headers.get("x-api-key", "")
    if not hmac.compare_digest(supplied.encode(), token.encode()):
        return Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
    if _rate_limited(token):
        return Response(status_code=429, headers={"Retry-After": "60"})

    length = request.headers.get("content-length")
    if length and (not length.isdigit() or int(length) > MAX_REQUEST_BYTES):
        return Response(status_code=413)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_REQUEST_BYTES:
            return Response(status_code=413)
    try:
        body = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error_response(None, -32700, "Parse error", status_code=400)
    if not isinstance(body, dict) or body.get("jsonrpc") != "2.0" or not isinstance(body.get("method"), str):
        rid = body.get("id") if isinstance(body, dict) else None
        return _error_response(rid, -32600, "Invalid Request", status_code=400)

    # Notifications have no id. Only acknowledge them; never run tools without a request id.
    if "id" not in body:
        return Response(status_code=204)
    rid = body["id"]
    method = body["method"]
    params = body.get("params") or {}
    if not isinstance(params, dict):
        return _error_response(rid, -32600, "Invalid Request", status_code=400)
    if method == "notifications/initialized":
        return Response(status_code=204)
    if method == "initialize":
        # MCP-Spec: eine angebotene Version, die der Server nicht kennt, wird nicht abgelehnt,
        # sondern mit der eigenen unterstützten Version beantwortet (der Client entscheidet weiter).
        result = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                  "serverInfo": {"name": "reimora", "version": config.VERSION}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        if not isinstance(params.get("name"), str):
            return _error_response(rid, -32602, "Tool name is required", status_code=400)
        return _call_tool(rid, params)
    else:
        return _error_response(rid, -32601, "Method not found")
    return _response(rid, result)
