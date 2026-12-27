"""Excel-Exporte (xlsx, nur Werte, keine Formeln, keine Geheimnisse).

* Finanz-Export („Bücher“, für die Steuer): Blätter je Jahr (A–N, wie Bestand) + Auswertung + Tab „Einnahmen“.
  Summen kommen ausschließlich aus auswertung.jahreswerte().
* Vollexport (lesbares Backup): Übersicht + je App-Tabelle ein Blatt + „Anhänge“ (Verweisliste, keine Dateien).
`von`/`bis` (ISO-Datum, beide optional): Finanz-Export nimmt die Jahre von.year…bis.year (Jahresblatt = ganzes Jahr)
und filtert die Einnahmen nach Zahlungsdatum; der Vollexport filtert datierte Zeilen, Stammdaten bleiben vollständig.
"""
import json
import os
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from . import auswertung, config
from .core import Fehler

KOPF = ["Nr. ", "Verwendung", "Empfänger", "Betrag", "AfA Basis", "Finanzierung", "Sofort", "Datum Rechnung",
        "Rechnungsnr.", "Fälligkeit", "bezahlt", "Datum Zahlung", "Quelle", "Kommentar"]
EURO = "#,##0.00 €"
DATUM = "yyyy-mm-dd;@"


def _d(iso):
    return datetime.fromisoformat(iso) if iso else None


def _dz(z, key):
    """ISO-Datum → datetime; sonst Originaltext aus dem Import (z. B. „tbd“, „nicht notw.“) unverändert."""
    if z[key]:
        return _d(z[key])
    try:
        roh = json.loads(z["roh_json"] or "{}").get(key)
    except ValueError:
        return None
    return roh if isinstance(roh, str) else None


def _eur(c):
    return Decimal(c) / 100


def _sheet_jahr(wb, conn, jahr):
    ws = wb.create_sheet(str(jahr))
    ws["A1"] = f"Ausgaben für das Jahr {jahr}"
    ws["A1"].font = Font(bold=True)
    for i, h in enumerate(KOPF, 1):
        c = ws.cell(2, i, h)
        c.font = Font(bold=True)
    # 0.15.0 (A-215): Kopf O/P separat setzen — nicht in KOPF aufnehmen (sonst verschiebt sich der Reimport)
    for spalte, titel in ((15, "Steueranteil %"), (16, "steuerrelevant €")):
        c = ws.cell(2, spalte, titel)
        c.font = Font(bold=True)
    rows = conn.execute("SELECT * FROM zahlung WHERE jahr=? AND status='aktiv' AND richtung='Ausgabe' "
                        "ORDER BY COALESCE(nr,999999), id", (jahr,)).fetchall()
    nr_max = max([r["nr"] or 0 for r in rows] + [0])
    r_i = 2
    for z in rows:
        r_i += 1
        nr = z["nr"] if z["nr"] is not None else (nr_max := nr_max + 1)
        e = {"AfA Wohnung": "Wo", "AfA Küche": "Kü"}.get(z["steuerart"])
        vals = [nr, z["verwendung"], z["empfaenger"], None if z["betrag_fehlt"] else _eur(z["betrag_cent"]), e,
                "ja" if z["steuerart"] == "Finanzierung" else None, "ja" if z["steuerart"] == "Sofort" else None,
                _dz(z, "datum_rechnung"), z["rechnungsnr"], _dz(z, "faellig"), z["bezahlt"], _dz(z, "datum_zahlung"),
                z["quelle"], z["notiz"]]
        for i, v in enumerate(vals, 1):
            c = ws.cell(r_i, i, v)
            if i == 4:
                c.number_format = EURO
            elif i in (8, 10, 12):
                c.number_format = DATUM
        if z["steueranteil_prozent"] != 100:     # 0.15.0 (A-215): O/P nur bei Anteil ≠ 100
            ws.cell(r_i, 15, z["steueranteil_prozent"])
            c16 = ws.cell(r_i, 16, _eur(auswertung.steuer_cent(z["betrag_cent"], z["steueranteil_prozent"])))
            c16.number_format = EURO
    w = auswertung.jahreswerte(conn, jahr)
    a = r_i + 2                      # eine Leerzeile; reimport stoppt an „Gesamt bezahlt:“ in Spalte C
    put = lambda r, c, v, fmt=EURO: (ws.cell(r, c, v), setattr(ws.cell(r, c), "number_format", fmt) if isinstance(v, Decimal) else None)
    ws.cell(a, 3, "Gesamt bezahlt:")
    put(a, 4, _eur(w["bezahlt_cent"]))
    put(a, 6, _eur(w["finanzierung_cent"])); put(a, 7, _eur(w["sofort_cent"]))
    ws.cell(a, 8, "Kredit"); ws.cell(a, 9, "Eigenkapital")
    ws.cell(a + 1, 2, f"in Lohnsteuer {jahr} berücksichtigt"); ws.cell(a + 1, 3, "noch offen:")
    put(a + 1, 4, _eur(w["offen_cent"]))
    ws.cell(a + 1, 7, "355K"); put(a + 1, 8, _eur(w["kredit_355_cent"])); put(a + 1, 9, _eur(w["eigenkapital_cent"]))
    ws.cell(a + 2, 3, "Gesamtkosten:"); put(a + 2, 4, _eur(w["gesamt_cent"]))
    ws.cell(a + 2, 7, "100K"); put(a + 2, 8, _eur(w["kredit_100_cent"]))
    ws.cell(a + 3, 3, "davon Zinskosten:"); put(a + 3, 4, _eur(w["zinsen_cent"]))
    ws.cell(a + 3, 7, "Gesamt:"); put(a + 3, 8, _eur(w["kredit_gesamt_cent"]))
    ws.cell(a + 4, 7, "Rest:"); put(a + 4, 8, _eur(w["kredit_rest_cent"]))
    # 0.13.1 (Q-7): „Erh.-rücklage:“-Zeile, AfA-Basis-Zeilen und AfA-Basis-Hinweis entfallen —
    # stattdessen die WEG-Topf-Werte wie in der Auswertung
    ws.cell(a + 5, 5, "WEG-Topf (Bestand):"); put(a + 5, 6, _eur(w["weg_topf_cent"]))
    ws.cell(a + 5, 7, f"{jahr} - 355K:"); put(a + 5, 8, _eur(w["kredit_355_jahr_cent"]))
    ws.cell(a + 6, 5, "Topf-Zufluss (Rücklage + Vorschuss):"); put(a + 6, 6, _eur(w["weg_topf_zufluss_jahr_cent"]))
    ws.cell(a + 6, 7, f"{jahr} - 100K:"); put(a + 6, 8, _eur(w["kredit_100_jahr_cent"]))
    ws.cell(a + 7, 5, "Topf-Minderung (Häkchen):"); put(a + 7, 6, _eur(w["weg_topf_minderung_jahr_cent"]))
    # 0.13.0 (S6): Block „Steuer <jahr>“ — nur Text/Zahlen in Spalte C/D, keine Formeln,
    # nur wenn mindestens ein Wert ≠ 0; Excel-Spiegel (A–N, Summen, Import-Stoppzeile) bleibt unverändert
    steuer = [("Einnahmen (steuerrelevant)", w["einnahmen_cent"]), ("Finanzierung", w["finanzierung_cent"]),
              ("Sofort", w["sofort_cent"]), ("AfA Gebäude", w["afa_wohnung_cent"]),
              ("AfA Küche", w["afa_kueche_cent"])]
    if any(v for _, v in steuer):
        r = a + 9
        ws.cell(r, 3, f"Steuer {jahr}:").font = Font(bold=True)
        for i, (label, v) in enumerate(steuer, 1):
            ws.cell(r + i, 3, label)
            put(r + i, 4, _eur(v))
    ws.auto_filter.ref = f"A2:P{max(r_i, 3)}"
    for col, wd in zip("ABCDEFGHIJKLMNOP", (6, 38, 26, 14, 10, 12, 8, 14, 22, 12, 9, 14, 18, 40, 14, 14)):
        ws.column_dimensions[col].width = wd
    return ws


def _sheet_einnahmen(wb, conn, von=None, bis=None):
    ws = wb.create_sheet("Einnahmen")
    kopf = ["Datum Zahlung", "Mieter", "Kategorie", "Betrag", "Verwendung", "Soll-Zeilen", "Quelle", "Kommentar",
            "Steueranteil %", "steuerrelevant €"]      # 0.15.0 (A-215): Spalten I/J
    for i, h in enumerate(kopf, 1):
        ws.cell(1, i, h).font = Font(bold=True)
    rows = conn.execute("""SELECT z.*, wk.text AS kategorie, k.name AS mieter,
        (SELECT group_concat(s.periode||' '||s.art, ', ') FROM zuordnung u JOIN sollstellung s ON s.id=u.sollstellung_id WHERE u.zahlung_id=z.id) AS soll
        FROM zahlung z JOIN werteliste wk ON wk.id=z.kategorie_id
        LEFT JOIN mietverhaeltnis m ON m.id=z.mietverhaeltnis_id LEFT JOIN kontakt k ON k.id=m.mieter_kontakt_id
        WHERE z.richtung='Einnahme' AND z.status='aktiv' AND wk.steuerrelevant=1
          AND (? IS NULL OR COALESCE(z.steuerjahr, CAST(substr(z.datum_zahlung,1,4) AS INTEGER)) >= CAST(substr(?,1,4) AS INTEGER))
          AND (? IS NULL OR COALESCE(z.steuerjahr, CAST(substr(z.datum_zahlung,1,4) AS INTEGER)) <= CAST(substr(?,1,4) AS INTEGER))
        ORDER BY z.datum_zahlung, z.id""", (von, von, bis, bis)).fetchall()
    summe = 0
    summe_steuer = 0
    r_i = 1
    for z in rows:
        r_i += 1
        summe += -z["betrag_cent"]                      # 0.15.0 (A-215): „Summe Einnahmen“ bleibt voll
        summe_steuer += auswertung.steuer_cent(-z["betrag_cent"], z["steueranteil_prozent"])
        vals = [_d(z["datum_zahlung"]), z["mieter"], z["kategorie"], _eur(-z["betrag_cent"]), z["verwendung"],
                z["soll"], z["quelle"], z["notiz"], z["steueranteil_prozent"],
                _eur(auswertung.steuer_cent(-z["betrag_cent"], z["steueranteil_prozent"]))]
        for i, v in enumerate(vals, 1):
            c = ws.cell(r_i, i, v)
            if i in (4, 10):
                c.number_format = EURO
            elif i == 1:
                c.number_format = DATUM
    ws.cell(r_i + 2, 3, "Summe Einnahmen:").font = Font(bold=True)
    c = ws.cell(r_i + 2, 4, _eur(summe)); c.number_format = EURO
    ws.cell(r_i + 4, 3, "Summe steuerrelevant:").font = Font(bold=True)
    c = ws.cell(r_i + 4, 4, _eur(summe_steuer)); c.number_format = EURO
    for col, wd in zip("ABCDEFGHIJ", (14, 24, 16, 14, 36, 28, 18, 30, 14, 14)):
        ws.column_dimensions[col].width = wd
    return len(rows)


def zeitraum(von=None, bis=None):
    """(von, bis) als ISO-Strings oder None; prüft Format und Reihenfolge."""
    out = []
    for name, v in (("von", von), ("bis", bis)):
        if v in (None, ""):
            out.append(None)
            continue
        try:
            out.append(date.fromisoformat(str(v)).isoformat())
        except ValueError:
            raise Fehler(f"{name}: Datum als JJJJ-MM-TT erwartet") from None
    if out[0] and out[1] and out[0] > out[1]:
        raise Fehler("von liegt nach bis")
    return tuple(out)


def dateiname(art: str, jetzt: datetime | None = None, zusatz: str | None = None, monat: bool = False) -> str:
    """Reimora-<art>-JJJJ-MM.xlsx (Monatslauf) bzw. …-JJJJ-MM-TT-HHMM.xlsx (Handlauf); zusatz ersetzt den Zeitstempel."""
    jetzt = jetzt or config.jetzt()
    stempel = zusatz or (f"{jetzt:%Y-%m}" if monat else f"{jetzt:%Y-%m-%d-%H%M}")
    return f"Reimora-{art}-{stempel}.xlsx"


def _speichern(wb, ziel_dir, name) -> Path:
    ziel_dir = Path(ziel_dir or config.exporte_dir())
    ziel_dir.mkdir(parents=True, exist_ok=True)
    ziel = ziel_dir / os.path.basename(name)
    n = 1
    while ziel.exists():                 # nie eine vorhandene Datei überschreiben
        n += 1
        ziel = ziel_dir / f"{Path(name).stem}-{n}.xlsx"
    tmp = ziel.with_name(ziel.name + ".tmp")
    wb.save(tmp)
    os.replace(tmp, ziel)                # atomar
    return ziel


def _finanz_wb(conn, von=None, bis=None):
    von, bis = zeitraum(von, bis)
    wb = Workbook()
    wb.remove(wb.active)
    zeilen = 0
    for jahr in auswertung.jahre(conn):
        if (von and jahr < int(von[:4])) or (bis and jahr > int(bis[:4])):
            continue
        n = conn.execute("SELECT COUNT(*) FROM zahlung WHERE jahr=? AND status='aktiv' AND richtung='Ausgabe'", (jahr,)).fetchone()[0]
        if n:
            _sheet_jahr(wb, conn, jahr)
            zeilen += n
    zeilen += _sheet_einnahmen(wb, conn, von, bis)
    return wb, zeilen


def excel_exportieren(conn, ziel_dir: Path | None = None, name: str | None = None, von=None, bis=None) -> Path:
    wb, _ = _finanz_wb(conn, von, bis)
    return _speichern(wb, ziel_dir, name or dateiname("Finanz-export"))


def finanz_export(conn, ziel_dir=None, name=None, von=None, bis=None) -> dict:
    wb, zeilen = _finanz_wb(conn, von, bis)
    p = _speichern(wb, ziel_dir, name or dateiname("Finanz-export"))
    return {"datei": p.name, "groesse": p.stat().st_size, "zeilen": zeilen}


# ---------------------------------------------------------------- Vollexport
EURO_FMT = "#,##0.00 €"
DATUM_FMT = "DD.MM.YYYY"
ZEIT_FMT = "DD.MM.YYYY HH:MM"


def _datum(v):
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v)[:10])
    except ValueError:
        return str(v)


def _zeit(v):
    """UTC-Zeitstempel (…Z) bzw. ISO-Zeit → lokale Zeit ohne Zeitzone (Excel kennt keine)."""
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return str(v)
    if d.tzinfo:
        d = d.astimezone(config.TZ).replace(tzinfo=None)
    return d


def _eur_c(c):
    return None if c is None else Decimal(int(c)) / 100


def _blatt(wb, titel, spalten, zeilen):
    """spalten = [(Kopf, Art)] mit Art text|int|euro|zahl|datum|zeit; zeilen = Listen in Spaltenreihenfolge."""
    ws = wb.create_sheet(titel)
    breiten = [len(k) + 2 for k, _ in spalten]
    for i, (k, _) in enumerate(spalten, 1):
        ws.cell(1, i, k).font = Font(bold=True)
    n = 0
    for z in zeilen:
        n += 1
        for i, ((_, art), v) in enumerate(zip(spalten, z), 1):
            c = ws.cell(n + 1, i)
            c.value = v
            if isinstance(v, str):
                if v.startswith("="):            # nie als Formel auslegen
                    c.data_type = "s"
                if len(v) > 60:
                    c.alignment = Alignment(wrap_text=True, vertical="top")
            if art == "euro":
                c.number_format = EURO_FMT
            elif art == "zahl":
                c.number_format = "#,##0.###"
            elif art == "datum":
                c.number_format = DATUM_FMT
            elif art == "zeit":
                c.number_format = ZEIT_FMT
            shown = len(str(v)) if v is not None and not isinstance(v, (datetime, Decimal)) else 16
            breiten[i - 1] = max(breiten[i - 1], min(shown + 2, 60))
    for i, b in enumerate(breiten, 1):
        ws.column_dimensions[get_column_letter(i)].width = b
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(spalten))}{max(n + 1, 2)}"
    return n


def vollexport_wb(conn, von=None, bis=None):
    von, bis = zeitraum(von, bis)
    wb = Workbook()
    wb.remove(wb.active)
    uebersicht = wb.create_sheet("Übersicht")
    anzahl = {}

    def lim(feld):          # datierte Zeilen filtern; ISO-Strings vergleichen sich lexikographisch
        return f"(? IS NULL OR substr({feld},1,10) >= ?) AND (? IS NULL OR substr({feld},1,10) <= ?)", (von, von, bis, bis)

    def q(sql, extra=()):
        return conn.execute(sql, extra).fetchall()

    # Zahlungen: effektives Datum = Zahlung, sonst Rechnung, sonst Fälligkeit, sonst 1.1. des Blattjahres
    eff = "COALESCE(z.datum_zahlung, z.datum_rechnung, z.faellig, z.jahr || '-01-01')"
    w, p = lim(eff)
    zrows = q(f"""SELECT z.*, wk.text AS kategorie, k.name AS mieter FROM zahlung z
        JOIN werteliste wk ON wk.id=z.kategorie_id
        LEFT JOIN mietverhaeltnis m ON m.id=z.mietverhaeltnis_id LEFT JOIN kontakt k ON k.id=m.mieter_kontakt_id
        WHERE {w} ORDER BY z.jahr, COALESCE(z.nr, 999999), z.id""", p)
    anzahl["Zahlungen"] = _blatt(wb, "Zahlungen", [
        ("ID", "int"), ("Jahr", "int"), ("Steuerjahr", "int"), ("Nr.", "int"), ("Richtung", "text"), ("Kategorie", "text"),
        ("Steuerart", "text"), ("Verwendung", "text"), ("Empfänger", "text"), ("Betrag", "euro"), ("Betrag fehlt", "text"),
        ("Datum Rechnung", "datum"), ("Rechnungsnr.", "text"), ("Fälligkeit", "datum"), ("bezahlt", "text"),
        ("Datum Zahlung", "datum"), ("Quelle", "text"), ("Notiz", "text"), ("Mieter", "text"),
        ("Status", "text"), ("Storno zu ID", "int"), ("storniert durch ID", "int"), ("Herkunft", "text"),
        ("Vorgang-ID", "int"), ("Beleg-Anhang-ID", "int"), ("mindert WEG-Topf", "text"), ("Steueranteil %", "int"),
        ("angelegt", "zeit")],
        ([z["id"], z["jahr"], z["steuerjahr"], z["nr"], z["richtung"], z["kategorie"], z["steuerart"], z["verwendung"],
          z["empfaenger"], _eur_c(z["betrag_cent"]), "ja" if z["betrag_fehlt"] else None, _dz(z, "datum_rechnung"),
          z["rechnungsnr"], _dz(z, "faellig"), z["bezahlt"], _dz(z, "datum_zahlung"), z["quelle"], z["notiz"],
          z["mieter"], z["status"], z["storno_von_id"], z["storniert_durch_id"],
          z["herkunft"], z["vorgang_id"], z["beleg_dokument_id"], "ja" if z["weg_topf"] else None,
          z["steueranteil_prozent"], _zeit(z["erstellt"])] for z in zrows))
    zids = {z["id"] for z in zrows}

    anzahl["Mietverhältnisse"] = _blatt(wb, "Mietverhältnisse", [
        ("ID", "int"), ("Objekt", "text"), ("Mieter", "text"), ("Beginn", "datum"), ("Ende", "datum"),
        ("Grundmiete", "euro"), ("Stellplatz", "euro"), ("Küche", "euro"), ("Nebenkosten", "euro"),
        ("Fällig am", "int"), ("Kaution", "euro"), ("Kaution Anlage", "text"), ("Notiz", "text")],
        ([m["id"], m["objekt"], m["mieter"], _datum(m["beginn"]), _datum(m["ende"]), _eur_c(m["grundmiete_cent"]),
          _eur_c(m["stellplatz_cent"]), _eur_c(m["kueche_cent"]), _eur_c(m["nebenkosten_vz_cent"]), m["faellig_tag"],
          _eur_c(m["kaution_cent"]), m["kaution_anlage"], m["notiz"]] for m in q(
            """SELECT m.*, o.bezeichnung AS objekt, k.name AS mieter FROM mietverhaeltnis m
               LEFT JOIN objekt o ON o.id=m.objekt_id LEFT JOIN kontakt k ON k.id=m.mieter_kontakt_id ORDER BY m.id""")))
    anzahl["Personen"] = _blatt(wb, "Personen", [
        ("ID", "int"), ("Mietverhältnis-ID", "int"), ("Rolle", "text"), ("Name", "text"), ("Kontakt-ID", "int"),
        ("Verhältnis", "text"), ("Einzug", "datum"), ("Auszug", "datum"), ("Notiz", "text")],
        ([r["id"], r["mietverhaeltnis_id"], r["rolle"], r["name"], r["kontakt_id"], r["verhaeltnis"],
          _datum(r["einzug"]), _datum(r["auszug"]), r["notiz"]] for r in q("SELECT * FROM mietverhaeltnis_person ORDER BY id")))
    anzahl["Mietanpassungen"] = _blatt(wb, "Mietanpassungen", [
        ("ID", "int"), ("Mietverhältnis-ID", "int"), ("ab Monat", "text"), ("Grundmiete", "euro"), ("Stellplatz", "euro"),
        ("Küche", "euro"), ("Nebenkosten", "euro"), ("Grund", "text")],
        ([r["id"], r["mietverhaeltnis_id"], r["ab_monat"], _eur_c(r["grundmiete_cent"]), _eur_c(r["stellplatz_cent"]),
          _eur_c(r["kueche_cent"]), _eur_c(r["nebenkosten_vz_cent"]), r["grund"]] for r in q("SELECT * FROM mietanpassung ORDER BY id")))
    w, p = lim("s.faellig")
    anzahl["Sollstellungen"] = _blatt(wb, "Sollstellungen", [
        ("ID", "int"), ("Mietverhältnis-ID", "int"), ("Periode", "text"), ("Art", "text"), ("Soll", "euro"),
        ("fällig", "datum"), ("ausgeblendet", "text"), ("von Hand", "text")],
        ([r["id"], r["mietverhaeltnis_id"], r["periode"], r["art"], _eur_c(r["soll_cent"]), _datum(r["faellig"]),
          "ja" if r["ausgeblendet"] else None, "ja" if r["manuell"] else None]
         for r in q(f"SELECT s.* FROM sollstellung s WHERE {w} ORDER BY s.mietverhaeltnis_id, s.periode, s.id", p)))
    anzahl["Zuordnungen"] = _blatt(wb, "Zuordnungen", [
        ("ID", "int"), ("Zahlung-ID", "int"), ("Sollstellung-ID", "int"), ("Periode", "text"), ("Art", "text"), ("Betrag", "euro")],
        ([r["id"], r["zahlung_id"], r["sollstellung_id"], r["periode"], r["art"], _eur_c(r["betrag_cent"])]
         for r in q("""SELECT u.*, s.periode, s.art FROM zuordnung u JOIN sollstellung s ON s.id=u.sollstellung_id ORDER BY u.id""")
         if r["zahlung_id"] in zids))
    anzahl["Objekte"] = _blatt(wb, "Objekte", [
        ("ID", "int"), ("Typ", "text"), ("Bezeichnung", "text"), ("Einheit", "text"), ("Adresse", "text"),
        ("Stellplatz", "text"), ("Keller", "text"), ("Notiz", "text")],
        ([o["id"], o["typ"], o["bezeichnung"], o["einheit"], o["adresse"], o["stellplatz"], o["keller"], o["notiz"]]
         for o in q("SELECT * FROM objekt ORDER BY id")))
    anzahl["Kontakte"] = _blatt(wb, "Kontakte", [
        ("ID", "int"), ("Name", "text"), ("Rolle", "text"), ("E-Mail", "text"), ("Telefon", "text"), ("Adresse", "text"),
        ("Notiz", "text"), ("ausgeblendet", "text")],
        ([k["id"], k["name"], k["rolle"], k["email"], k["telefon"], k["adresse"], k["notiz"], "ja" if k["ausgeblendet"] else None]
         for k in q("SELECT k.*, w.text AS rolle FROM kontakt k JOIN werteliste w ON w.id=k.rolle_id ORDER BY k.id")))
    w, p = lim("v.erstellt")
    anzahl["Tickets"] = _blatt(wb, "Tickets", [
        ("ID", "int"), ("Nummer", "text"), ("Titel", "text"), ("Kategorie", "text"), ("Status", "text"), ("Frist", "datum"),
        ("Fristhinweis", "text"), ("Kontakt", "text"), ("Objekt", "text"), ("Tags", "text"), ("Beschreibung", "text"),
        ("erstellt", "zeit"), ("geändert", "zeit"), ("erstellt von", "text")],
        ([v["id"], v["nummer"], v["titel"], v["kategorie"], v["status"], _datum(v["frist"]), v["fristhinweis"], v["kontakt"],
          v["objekt"], v["tags"], v["beschreibung"], _zeit(v["erstellt"]), _zeit(v["geaendert"]), v["erstellt_von"]]
         for v in q(f"""SELECT v.*, k.name AS kontakt, wk.text AS kategorie, o.bezeichnung AS objekt,
              (SELECT group_concat(tag, ', ') FROM vorgang_tag t WHERE t.vorgang_id=v.id) AS tags
              FROM vorgang v LEFT JOIN kontakt k ON k.id=v.kontakt_id
              LEFT JOIN werteliste wk ON wk.id=v.kategorie_id LEFT JOIN objekt o ON o.id=v.objekt_id
              WHERE {w} ORDER BY v.id""", p)))
    w, p = lim("e.datum")
    anzahl["Ticket-Einträge"] = _blatt(wb, "Ticket-Einträge", [
        ("ID", "int"), ("Ticket-ID", "int"), ("Ticket-Nr.", "text"), ("Datum", "datum"), ("Zeit", "text"), ("Art", "text"),
        ("Richtung", "text"), ("Text", "text"), ("Anhänge", "int")],
        ([e["id"], e["vorgang_id"], e["nummer"], _datum(e["datum"]), e["zeit"], e["art"], e["richtung"], e["text"], e["anhaenge"]]
         for e in q(f"""SELECT e.*, wa.text AS art, v.nummer,
               (SELECT COUNT(*) FROM eintrag_anhang a WHERE a.eintrag_id=e.id) AS anhaenge
              FROM eintrag e JOIN vorgang v ON v.id=e.vorgang_id
              LEFT JOIN werteliste wa ON wa.id=e.art_id WHERE {w} ORDER BY e.vorgang_id, e.datum, e.zeit, e.id""", p)))
    w, p = lim("d.erstellt")
    anzahl["Anhänge"] = _blatt(wb, "Anhänge", [
        ("Anhang-ID", "int"), ("Ticket-Nr.", "text"), ("Eintrag-ID", "int"), ("Eintrag-Datum", "datum"), ("Buchung-ID", "int"),
        ("Dateiname", "text"), ("Art", "text"), ("Typ", "text"), ("Größe (Byte)", "int"), ("Datum", "zeit"), ("sha256", "text")],
        ([a["id"], a["nummer"], a["eintrag_id"], _datum(a["eintrag_datum"]), a["buchung_id"], a["dateiname"], a["kategorie"],
          a["mime"], a["groesse"], _zeit(a["erstellt"]), a["sha256"]] for a in q(f"""
            SELECT d.*, ea.eintrag_id, e.datum AS eintrag_datum, COALESCE(v.nummer, v2.nummer) AS nummer, z.id AS buchung_id
            FROM dokument d LEFT JOIN eintrag_anhang ea ON ea.dokument_id=d.id LEFT JOIN eintrag e ON e.id=ea.eintrag_id
            LEFT JOIN vorgang v ON v.id=e.vorgang_id
            LEFT JOIN vorgang v2 ON d.zuordnung_typ='vorgang' AND v2.id=d.zuordnung_id
            LEFT JOIN zahlung z ON z.beleg_dokument_id=d.id
            WHERE {w} ORDER BY d.id, ea.eintrag_id""", p)))
    w, p = lim("e.datum")
    anzahl["Ereignisse"] = _blatt(wb, "Ereignisse", [
        (("ID"), "int"), ("Mietverhältnis-ID", "int"), ("Mieter", "text"), ("Objekt-ID", "int"), ("Objekt", "text"),
        ("WEG-ID", "int"), ("WEG", "text"), ("Art", "text"),
        ("Datum", "datum"), ("Titel", "text"), ("Notiz", "text"), ("Verweis", "text"), ("Jahr", "int"),
        ("Betrag (Nachzahlung +, Guthaben −)", "euro"), ("Kaution-Datum", "datum"), ("Kaution", "euro"), ("Buchung-ID", "int"),
        ("Mietanpassung-ID", "int"), ("angelegt", "zeit")],
        ([e["id"], e["mietverhaeltnis_id"], e["mieter"], e["objekt_id"], e["objekt"], e["weg_id"], e["weg"], e["art"],
          _datum(e["datum"]), e["titel"],
          e["notiz"], e["verweis"], e["jahr"], _eur_c(e["betrag_cent"]), _datum(e["kaution_datum"]), _eur_c(e["kaution_cent"]),
          e["zahlung_id"], e["mietanpassung_id"], _zeit(e["erstellt"])]
         for e in q(f"""SELECT e.*, k.name AS mieter, o.bezeichnung AS objekt, w2.bezeichnung AS weg FROM ereignis e
              LEFT JOIN mietverhaeltnis m ON m.id=e.mietverhaeltnis_id LEFT JOIN kontakt k ON k.id=m.mieter_kontakt_id
              LEFT JOIN objekt o ON o.id=COALESCE(e.objekt_id, m.objekt_id)
              LEFT JOIN weg w2 ON w2.id=e.weg_id WHERE {w} ORDER BY e.id""", p)))
    anzahl["Zaehler"] = _blatt(wb, "Zaehler", [
        ("ID", "int"), ("Objekt-ID", "int"), ("Objekt", "text"), ("Bezeichnung", "text"), ("Nummer", "text"), ("Einheit", "text"), ("Notiz", "text")],
        ([z["id"], z["objekt_id"], z["objekt"], z["bezeichnung"], z["nummer"], z["einheit"], z["notiz"]]
         for z in q("SELECT z.*, w.text AS einheit, o.bezeichnung AS objekt FROM zaehler z "
                    "JOIN werteliste w ON w.id=z.einheit_id JOIN objekt o ON o.id=z.objekt_id ORDER BY z.id")))
    w, p = lim("s.datum")
    anzahl["Zaehlerstaende"] = _blatt(wb, "Zaehlerstaende", [
        ("ID", "int"), ("Zähler-ID", "int"), ("Zähler", "text"), ("Einheit", "text"), ("Mietverhältnis-ID", "int"), ("Mieter", "text"),
        ("Datum", "datum"), ("Wert", "zahl"), ("Notiz", "text")],
        ([s["id"], s["zaehler_id"], s["zaehler"], s["einheit"], s["mietverhaeltnis_id"], s["mieter"], _datum(s["datum"]),
          s["wert"], s["notiz"]]
         for s in q(f"""SELECT s.*, z.bezeichnung AS zaehler, w.text AS einheit, k.name AS mieter FROM zaehlerstand s
             JOIN zaehler z ON z.id=s.zaehler_id JOIN werteliste w ON w.id=z.einheit_id
             JOIN mietverhaeltnis m ON m.id=s.mietverhaeltnis_id
             LEFT JOIN kontakt k ON k.id=m.mieter_kontakt_id WHERE {w} ORDER BY s.zaehler_id, s.datum, s.id""", p)))
    anzahl["Vertraege"] = _blatt(wb, "Vertraege", [
        ("ID", "int"), ("Objekt-ID", "int"), ("Objekt", "text"), ("Art", "text"), ("Bezeichnung", "text"), ("Partner-ID", "int"),
        ("Partner", "text"), ("Beginn", "datum"), ("Ende", "datum"), ("Kündigungsfrist", "text"), ("Verweis", "text"), ("Notiz", "text")],
        ([v["id"], v["objekt_id"], v["objekt"], v["art"], v["bezeichnung"], v["partner_kontakt_id"], v["partner"], _datum(v["beginn"]),
          _datum(v["ende"]), v["kuendigungsfrist"], v["verweis"], v["notiz"]]
         for v in q("""SELECT v.*, wa.text AS art, o.bezeichnung AS objekt, k.name AS partner FROM vertrag v
              JOIN objekt o ON o.id=v.objekt_id LEFT JOIN werteliste wa ON wa.id=v.art_id
              LEFT JOIN kontakt k ON k.id=v.partner_kontakt_id ORDER BY v.id""")))
    # 0.13.0: Blatt „Ruecklage“ entfällt (Tabelle ist weg)
    w, p = lim("a.zeit")
    anzahl["Änderungsverlauf"] = _blatt(wb, "Änderungsverlauf", [
        ("ID", "int"), ("Zeit", "zeit"), ("Tabelle", "text"), ("Datensatz-ID", "int"), ("wer", "text"), ("Aktion", "text"),
        ("Grund", "text"), ("vorher (JSON)", "text")],
        ([a["id"], _zeit(a["zeit"]), a["tabelle"], a["datensatz_id"], a["wer"], a["aktion"], a["grund"], a["vorher_json"]]
         for a in q(f"SELECT a.* FROM aenderung a WHERE {w} ORDER BY a.id", p)))
    # WEG (B4/B5): Einträge, Einheiten, Sollstellungen — Ereignisse am WEG stehen mit weg_id im Blatt „Ereignisse“
    anzahl["WEG"] = _blatt(wb, "WEG", [
        ("ID", "int"), ("Bezeichnung", "text"), ("Anschrift", "text"), ("Verwaltung", "text"), ("IBAN", "text"),
        ("BIC", "text"), ("Kontoinhaber", "text"), ("Beginn", "datum"), ("Ende", "datum"), ("Notiz", "text")],
        ([w["id"], w["bezeichnung"], w["anschrift"], w["verwaltung"], w["iban"], w["bic"], w["kontoinhaber"],
          _datum(w["beginn"]), _datum(w["ende"]), w["notiz"]] for w in q(
            "SELECT w.*, k.name AS verwaltung FROM weg w LEFT JOIN kontakt k ON k.id=w.verwaltung_kontakt_id ORDER BY w.id")))
    anzahl["WEG-Einheiten"] = _blatt(wb, "WEG-Einheiten", [
        ("ID", "int"), ("WEG-ID", "int"), ("WEG", "text"), ("Bezeichnung", "text"), ("Nummer", "text"),
        ("Anteil (Tausendstel)", "int"), ("Hausgeld", "euro"), ("davon Rücklage", "euro")],
        ([e["id"], e["weg_id"], e["weg"], e["bezeichnung"], e["nummer"], e["anteil_tsd"],
          _eur_c(e["hausgeld_cent"]), _eur_c(e["ruecklage_cent"])] for e in q(
            "SELECT e.*, w.bezeichnung AS weg FROM weg_einheit e JOIN weg w ON w.id=e.weg_id ORDER BY e.weg_id, e.sortierung, e.id")))
    w, p = lim("s.faellig")
    anzahl["WEG-Sollstellungen"] = _blatt(wb, "WEG-Sollstellungen", [
        ("ID", "int"), ("Einheit-ID", "int"), ("Einheit", "text"), ("Periode", "text"), ("Hausgeld", "euro"),
        ("davon Rücklage", "euro"), ("fällig", "datum"), ("gezahlt Hausgeld", "euro"),
        ("gezahlt Rücklage", "euro"), ("von Hand", "text"), ("ausgeblendet", "text")],
        ([s["id"], s["weg_einheit_id"], s["einheit"], s["periode"], _eur_c(s["hausgeld_cent"]), _eur_c(s["ruecklage_cent"]),
          _datum(s["faellig"]), _eur_c(s["gezahlt_hausgeld_cent"]), _eur_c(s["gezahlt_ruecklage_cent"]),
          "ja" if s["manuell"] else None, "ja" if s["ausgeblendet"] else None]
         for s in q(f"""SELECT s.*, e.bezeichnung AS einheit,
              COALESCE(gz.hausgeld, 0) AS gezahlt_hausgeld_cent, COALESCE(gz.ruecklage, 0) AS gezahlt_ruecklage_cent
              FROM weg_sollstellung s JOIN weg_einheit e ON e.id=s.weg_einheit_id
              LEFT JOIN (SELECT weg_sollstellung_id, SUM(hausgeld_cent) AS hausgeld, SUM(ruecklage_cent) AS ruecklage
                         FROM weg_zahlung GROUP BY weg_sollstellung_id) gz ON gz.weg_sollstellung_id=s.id
              WHERE {w} ORDER BY e.weg_id, e.sortierung, s.periode""", p)))
    anzahl["Einstellungen"] = _blatt(wb, "Einstellungen", [("Schlüssel", "text"), ("Wert", "text")],
                                     ([r["key"], r["wert"]] for r in q("SELECT * FROM einstellung ORDER BY key")))
    # 0.14.0 (§7): Darlehen — dritter Turnus; die Zahlungs-Verknüpfung gehört in den Vollexport
    anzahl["Darlehen"] = _blatt(wb, "Darlehen", [
        ("ID", "int"), ("Objekt-ID", "int"), ("Objekt", "text"), ("Bezeichnung", "text"), ("Bank", "text"),
        ("Darlehensbetrag", "euro"), ("Rate", "euro"), ("Beginn", "datum"), ("erste Rate", "text"),
        ("fällig am", "int"), ("Start Zinsen", "euro"), ("Start Tilgung", "euro"),
        ("Sollzins", "text"), ("Tilgungssatz", "text"), ("Zinsbindung", "text"), ("Laufzeit", "text"),
        ("Sondertilgung", "text"), ("Notiz", "text")],
        ([d["id"], d["objekt_id"], d["objekt"], d["bezeichnung"], d["bank"], _eur_c(d["darlehensbetrag_cent"]),
          _eur_c(d["rate_cent"]), _datum(d["beginn"]), d["erste_rate"], d["faellig_tag"],
          _eur_c(d["start_zins_cent"]), _eur_c(d["start_tilgung_cent"]),
          d["sollzins"], d["tilgungssatz"], d["zinsbindung"], d["laufzeit"], d["sondertilgung"], d["notiz"]]
         for d in q("""SELECT d.*, o.bezeichnung AS objekt, k.name AS bank FROM darlehen d
              LEFT JOIN objekt o ON o.id=d.objekt_id LEFT JOIN kontakt k ON k.id=d.bank_kontakt_id ORDER BY d.id""")))
    w, p = lim("s.faellig")
    anzahl["Darlehen-Sollstellungen"] = _blatt(wb, "Darlehen-Sollstellungen", [
        ("ID", "int"), ("Darlehen-ID", "int"), ("Periode", "text"), ("Rate", "euro"),
        ("fällig", "datum"), ("ausgeblendet", "text"), ("von Hand", "text")],
        ([s["id"], s["darlehen_id"], s["periode"], _eur_c(s["rate_cent"]), _datum(s["faellig"]),
          "ja" if s["ausgeblendet"] else None, "ja" if s["manuell"] else None]
         for s in q(f"SELECT s.* FROM darlehen_sollstellung s WHERE {w} ORDER BY s.darlehen_id, s.periode", p)))
    anzahl["Darlehen-Zahlungen"] = _blatt(wb, "Darlehen-Zahlungen", [
        ("ID", "int"), ("Sollstellung-ID", "int"), ("Zins-Buchung-ID", "int"), ("Tilgung-Buchung-ID", "int"),
        ("Zins", "euro"), ("Tilgung", "euro"), ("erstellt", "zeit")],
        ([z["id"], z["darlehen_sollstellung_id"], z["zins_zahlung_id"], z["tilgung_zahlung_id"],
          _eur_c(z["zins_cent"]), _eur_c(z["tilgung_cent"]), _zeit(z["erstellt"])]
         for z in q("SELECT * FROM darlehen_zahlung ORDER BY id")))

    # Übersicht
    ws = uebersicht
    ws["A1"] = "Reimora — Vollexport"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"], ws["B2"] = "Stand", config.jetzt().replace(tzinfo=None)
    ws["B2"].number_format = ZEIT_FMT
    ws["A3"], ws["B3"] = "Zeitraum", (f"{von or 'Anfang'} bis {bis or 'heute'}" if (von or bis) else "alles")
    ws["A4"], ws["B4"] = "Hinweis", ("Beträge in Kostensicht: Ausgaben positiv, Einnahmen negativ. Stammdaten (Objekte, Kontakte, "
                                      "Mietverhältnisse, Personen, Mietanpassungen) sind nie gefiltert. Anhänge: nur Verweisliste, "
                                      "die Dateien liegen im Add-on-Ordner Anhaenge/.")
    for r in (2, 3, 4):
        ws.cell(r, 1).font = Font(bold=True)
    r = 6
    ws.cell(r, 1, "Blatt").font = Font(bold=True)
    ws.cell(r, 2, "Zeilen").font = Font(bold=True)
    for k, n in anzahl.items():
        r += 1
        ws.cell(r, 1, k)
        ws.cell(r, 2, n)
    summe_miete = sum(-z["betrag_cent"] for z in zrows if z["richtung"] == "Einnahme" and z["status"] == "aktiv")
    r += 2
    ws.cell(r, 1, "Mieteingang im Zeitraum (aktive Einnahmen)").font = Font(bold=True)
    c = ws.cell(r, 2, _eur_c(summe_miete)); c.number_format = EURO_FMT
    r += 2
    # 0.13.1 (Q-7): AfA-Spalte entfällt — stattdessen WEG-Topf-Werte wie in der Auswertung
    kopf = ["Jahr", "bezahlt", "noch offen", "Gesamtkosten", "WEG-Topf (Bestand)", "Topf-Zufluss",
            "Finanzierung", "Sofort", "Zeilen"]
    for i, h in enumerate(kopf, 1):
        ws.cell(r, i, h).font = Font(bold=True)
    for jahr in auswertung.jahre(conn):
        if (von and jahr < int(von[:4])) or (bis and jahr > int(bis[:4])):
            continue
        jw = auswertung.jahreswerte(conn, jahr)
        r += 1
        vals = [jahr, jw["bezahlt_cent"], jw["offen_cent"], jw["gesamt_cent"], jw["weg_topf_cent"],
                jw["weg_topf_zufluss_jahr_cent"], jw["finanzierung_cent"], jw["sofort_cent"], jw["anzahl_zeilen"]]
        for i, v in enumerate(vals, 1):
            c = ws.cell(r, i, _eur_c(v) if 2 <= i <= 8 else v)
            if 2 <= i <= 8:
                c.number_format = EURO_FMT
    for col, wd in zip("ABCDEFGHI", (46, 18, 16, 16, 20, 20, 16, 14, 8)):
        ws.column_dimensions[col].width = wd
    ws["B4"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("B4:H4")
    ws.row_dimensions[4].height = 48
    ws.freeze_panes = "A2"
    return wb, sum(anzahl.values())


def vollexport(conn, ziel_dir=None, name=None, von=None, bis=None) -> dict:
    wb, zeilen = vollexport_wb(conn, von, bis)
    p = _speichern(wb, ziel_dir, name or dateiname("Vollexport"))
    return {"datei": p.name, "groesse": p.stat().st_size, "zeilen": zeilen}
