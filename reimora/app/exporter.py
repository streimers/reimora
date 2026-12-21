"""Excel-Export: Blätter je Jahr (A–N, wie Bestand) + Auswertung mit Werten (keine Formeln) + Tab „Einnahmen“.
Summen kommen ausschließlich aus auswertung.jahreswerte()."""
import json
import os
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from . import auswertung, config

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
    rows = conn.execute("SELECT * FROM zahlung WHERE jahr=? AND status='aktiv' AND kostenwirksam=1 "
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
    w = auswertung.jahreswerte(conn, jahr)
    a = r_i + 2                      # eine Leerzeile; reimport stoppt an „Gesamt bezahlt:“ in Spalte C
    put = lambda r, c, v, fmt=EURO: (ws.cell(r, c, v), setattr(ws.cell(r, c), "number_format", fmt) if isinstance(v, Decimal) else None)
    ws.cell(a, 3, "Gesamt bezahlt:")
    put(a, 4, _eur(w["bezahlt_cent"])); put(a, 5, _eur(w["afa_wohnung_leitwert_cent"]))
    put(a, 6, _eur(w["finanzierung_cent"])); put(a, 7, _eur(w["sofort_cent"]))
    ws.cell(a, 8, "Kredit"); ws.cell(a, 9, "Eigenkapital")
    ws.cell(a + 1, 2, f"in Lohnsteuer {jahr} berücksichtigt"); ws.cell(a + 1, 3, "noch offen:")
    put(a + 1, 4, _eur(w["offen_cent"])); put(a + 1, 5, _eur(w["afa_kueche_leitwert_cent"]))
    ws.cell(a + 1, 7, "355K"); put(a + 1, 8, _eur(w["kredit_355_cent"])); put(a + 1, 9, _eur(w["eigenkapital_cent"]))
    ws.cell(a + 2, 3, "Gesamtkosten:"); put(a + 2, 4, _eur(w["gesamt_cent"]))
    ws.cell(a + 2, 7, "100K"); put(a + 2, 8, _eur(w["kredit_100_cent"]))
    ws.cell(a + 3, 3, "davon Zinskosten:"); put(a + 3, 4, _eur(w["zinsen_cent"]))
    ws.cell(a + 3, 7, "Gesamt:"); put(a + 3, 8, _eur(w["kredit_gesamt_cent"]))
    ws.cell(a + 4, 7, "Rest:"); put(a + 4, 8, _eur(w["kredit_rest_cent"]))
    ws.cell(a + 5, 5, "Erh.-rücklage:"); put(a + 5, 6, _eur(w["ruecklage_cent"]))
    ws.cell(a + 5, 7, f"{jahr} - 355K:"); put(a + 5, 8, _eur(w["kredit_355_jahr_cent"]))
    ws.cell(a + 6, 7, f"{jahr} - 100K:"); put(a + 6, 8, _eur(w["kredit_100_jahr_cent"]))
    ws.cell(a + 7, 2, "AfA Basis (Spalte E) = Anschaffungskosten kumuliert inkl. Vorjahre und offener Raten (Leitwert); "
            f"davon bezahlt: Wohnung {w['anzeige']['afa_wohnung_davon_bezahlt']} €, Küche {w['anzeige']['afa_kueche_davon_bezahlt']} €")
    ws.auto_filter.ref = f"A2:N{max(r_i, 3)}"
    for col, wd in zip("ABCDEFGHIJKLMN", (6, 38, 26, 14, 10, 12, 8, 14, 22, 12, 9, 14, 18, 40)):
        ws.column_dimensions[col].width = wd
    return ws


def _sheet_einnahmen(wb, conn):
    ws = wb.create_sheet("Einnahmen")
    kopf = ["Datum Zahlung", "Mieter", "Kategorie", "Betrag", "Verwendung", "Soll-Zeilen", "Quelle", "Kommentar"]
    for i, h in enumerate(kopf, 1):
        ws.cell(1, i, h).font = Font(bold=True)
    rows = conn.execute("""SELECT z.*, k.name AS mieter,
        (SELECT group_concat(s.periode||' '||s.art, ', ') FROM zuordnung u JOIN sollstellung s ON s.id=u.sollstellung_id WHERE u.zahlung_id=z.id) AS soll
        FROM zahlung z LEFT JOIN mietverhaeltnis m ON m.id=z.mietverhaeltnis_id LEFT JOIN kontakt k ON k.id=m.mieter_kontakt_id
        WHERE z.richtung='Einnahme' AND z.kostenwirksam=0 AND z.status='aktiv' ORDER BY z.datum_zahlung, z.id""").fetchall()
    summe = 0
    r_i = 1
    for z in rows:
        r_i += 1
        summe += -z["betrag_cent"]
        vals = [_d(z["datum_zahlung"]), z["mieter"], z["kategorie"], _eur(-z["betrag_cent"]), z["verwendung"],
                z["soll"], z["quelle"], z["notiz"]]
        for i, v in enumerate(vals, 1):
            c = ws.cell(r_i, i, v)
            if i == 4:
                c.number_format = EURO
            elif i == 1:
                c.number_format = DATUM
    ws.cell(r_i + 2, 3, "Summe Einnahmen:").font = Font(bold=True)
    c = ws.cell(r_i + 2, 4, _eur(summe)); c.number_format = EURO
    for col, wd in zip("ABCDEFGH", (14, 24, 16, 14, 36, 28, 18, 30)):
        ws.column_dimensions[col].width = wd


def excel_exportieren(conn, ziel_dir: Path | None = None, name: str | None = None) -> Path:
    ziel_dir = Path(ziel_dir or config.exporte_dir())
    ziel_dir.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)
    for jahr in auswertung.jahre(conn):
        if conn.execute("SELECT 1 FROM zahlung WHERE jahr=? AND status='aktiv' AND kostenwirksam=1", (jahr,)).fetchone():
            _sheet_jahr(wb, conn, jahr)
    _sheet_einnahmen(wb, conn)
    name = name or f"Reimora-Export-{datetime.now():%Y%m%d-%H%M%S}.xlsx"
    ziel = ziel_dir / os.path.basename(name)
    n = 1
    while ziel.exists():                 # nie eine vorhandene Datei überschreiben
        n += 1
        ziel = ziel_dir / f"{Path(name).stem}-{n}.xlsx"
    tmp = ziel.with_suffix(".tmp")
    wb.save(tmp)
    os.replace(tmp, ziel)           # atomar; nie ein Original überschreiben (neuer Zeitstempelname)
    return ziel
