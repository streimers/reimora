"""Excel-Bestandsimport (Blätter 2025/2026/…; Spalten A–N). Idempotent, schreibt nie die Quelldatei.
Spalten-Mapping: docs/NOTES-P1.md."""
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from . import core, suche
from .db import log_aenderung, tx
from .money import parse_cent

STOP_MARKER = "Gesamt bezahlt:"
FELDER = ("nr", "verwendung", "empfaenger", "betrag", "e", "f", "g", "datum_rechnung", "rechnungsnr",
          "faellig", "bezahlt", "datum_zahlung", "quelle", "kommentar", "steueranteil")   # O = Export-Kopf „Steueranteil %“


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def kategorie_aus(verwendung: str, steuerart: str, betrag_cent: int) -> str:
    v = (verwendung or "").strip()
    vl = v.lower()
    if v.endswith("Erhaltungsrücklage)"):
        return "Erhaltungsrücklage"
    if vl.startswith("zinsen"):
        return "Zinsen"
    if vl.startswith("tilgung"):
        return "Tilgung"
    if vl.startswith("hausgeld"):
        return "Hausgeld"
    if "restauszahlung" in vl:
        return "Darlehensrückfluss"
    if steuerart == "AfA Küche" or vl.startswith("küche"):
        return "Küche"
    if vl.startswith("zahlungsanforderung"):
        return "Kaufpreis"
    if any(vl.startswith(p) for p in ("notar", "grunderwerbsteuer", "eigentumsvormerkung", "sonstige eintragung",
                                       "grundschuldeintrag", "energieausweis", "porto", "briefumschlag", "parken",
                                       "fahrt zum notar")):
        return "Erwerbsnebenkosten"
    if any(k in vl for k in ("inserat", "mietvertrag", "mietersuche")):
        return "Vermietungskosten"
    if "versicherung" in vl:
        return "Versicherung"
    if "reparatur" in vl:
        return "Reparatur"
    if "miete" in vl and betrag_cent < 0:
        return "Miete"
    return "Sonstiges"


def _datum(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return None


def _text(v):
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s or None


def _zip_pruefen(path: Path, max_entpackt=200 * 1024 * 1024, max_eintraege=2000):
    import zipfile
    from .core import Fehler
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
    except zipfile.BadZipFile:
        raise Fehler("Keine gültige xlsx-Datei")
    if len(infos) > max_eintraege or sum(i.file_size for i in infos) > max_entpackt:
        raise Fehler("xlsx zu groß/komplex (entpackt > 200 MB oder > 2000 Einträge)")


def zeilen_lesen(path: Path):
    """Liefert [(blatt:int, zeilen_index, dict)] aus allen Jahresblättern; Auswertungsblock wird ignoriert."""
    _zip_pruefen(Path(path))
    wb = load_workbook(path, data_only=False)
    out = []
    for ws in wb.worksheets:
        if not re.fullmatch(r"\d{4}", ws.title.strip()):
            continue
        blatt = int(ws.title)
        for r in range(3, ws.max_row + 1):
            row = [ws.cell(r, c).value for c in range(1, 16)]   # 0.15.0 (A-215): Spalte O (Steueranteil) mitlesen
            if row[2] == STOP_MARKER:
                break
            d = dict(zip(FELDER, row))
            if d["verwendung"] is None and d["empfaenger"] is None and d["betrag"] is None:
                continue
            out.append((blatt, r, d))
    return out


def _normalisieren(blatt, zeile, d):
    roh = {k: (v.isoformat() if isinstance(v, (datetime, date)) else v) for k, v in d.items()}
    hinweise = []
    # Steuerzuordnung E/F/G
    arten = []
    if d["e"] in ("Wo", "ja"):
        arten.append("AfA Wohnung")
    elif d["e"] == "Kü":
        arten.append("AfA Küche")
    elif d["e"] not in (None, ""):
        hinweise.append(f"Spalte E unbekannt: {d['e']!r}")
    if d["f"] == "ja":
        arten.append("Finanzierung")
    if d["g"] == "ja":
        arten.append("Sofort")
    if len(arten) > 1:
        hinweise.append(f"Mehrfach-Steuerzuordnung {arten}, erste gilt")
    steuerart = arten[0] if arten else "keine"
    # 0.15.0 (A-215): Spalte O — Ganzzahl 1–100 (float mit is_integer()/Text ok), sonst 100 mit Hinweis;
    # AfA-Zeilen sind immer 100.
    a = d.get("steueranteil")
    anteil = None
    if a not in (None, ""):
        if isinstance(a, bool):
            anteil = None
        elif isinstance(a, float):
            anteil = int(a) if a.is_integer() else None
        elif isinstance(a, int):
            anteil = a
        elif isinstance(a, str) and a.strip().lstrip("+-").isdigit():
            anteil = int(a.strip())
    if anteil is None or not 1 <= anteil <= 100:
        if a not in (None, ""):
            hinweise.append(f"Steueranteil ungültig: {a!r} → 100")
        anteil = 100
    if steuerart in ("AfA Wohnung", "AfA Küche") and anteil != 100:
        hinweise.append(f"Steueranteil {anteil} bei AfA → 100 (AfA bleibt immer 100 %)")
        anteil = 100
    # Betrag
    betrag_fehlt = 0
    try:
        cent = parse_cent(d["betrag"])
    except ValueError:
        cent, betrag_fehlt = 0, 1
        hinweise.append("Betrag leer → 0,00 importiert, bitte nachtragen" if d["betrag"] in (None, "")
                        else f"Betrag nicht lesbar: {d['betrag']!r} → 0,00 importiert")
    kat = kategorie_aus(d["verwendung"] or "", steuerart, cent)
    richtung = "Einnahme" if cent < 0 and kat != "Erhaltungsrücklage" else "Ausgabe"
    bz = (_text(d["bezahlt"]) or "nein").lower()
    if bz == "n/a":
        bz = "nein"                     # 0.14.2: „entfällt“ gibt es nicht mehr — n/a gilt als unbezahlt
    if bz not in ("ja", "nein"):
        hinweise.append(f"bezahlt unbekannt: {d['bezahlt']!r}")
        bz = "nein"
    daten = {}
    for k in ("datum_rechnung", "faellig", "datum_zahlung"):
        daten[k] = _datum(d[k])
        if d[k] not in (None, "") and daten[k] is None:
            hinweise.append(f"{k} kein Datum: {d[k]!r}")
    nr = d["nr"] if isinstance(d["nr"], int) else (int(d["nr"]) if isinstance(d["nr"], float) and d["nr"].is_integer() else None)
    ident = f"{blatt}|{nr}" if nr is not None else f"{blatt}|z{zeile}"
    rec = {
        "jahr": blatt, "nr": nr, "verwendung": "" if d["verwendung"] is None else str(d["verwendung"]),
        "empfaenger": _text(d["empfaenger"]),
        "betrag_cent": cent, "betrag_fehlt": betrag_fehlt, "richtung": richtung, "kategorie": kat,
        "steuerart": steuerart, "datum_rechnung": daten["datum_rechnung"], "rechnungsnr": _text(d["rechnungsnr"]),
        "faellig": daten["faellig"], "bezahlt": bz, "datum_zahlung": daten["datum_zahlung"],
        "quelle": _text(d["quelle"]), "notiz": _text(d["kommentar"]), "import_ident": ident,
        "steueranteil_prozent": anteil,
        "steuerjahr": (core.steuerjahr_aus(bz, daten["datum_zahlung"]) or (blatt if bz == "ja" else None)),
        "steuerjahr_herkunft": "auto" if bz == "ja" else None,
    }
    if hinweise:
        roh["_hinweise"] = hinweise
    rec["roh_json"] = json.dumps(roh, ensure_ascii=False, default=str)
    return rec


def import_key(r) -> str:
    teile = [r["jahr"], r["nr"], r["betrag_cent"], r["datum_rechnung"], r["rechnungsnr"], r["bezahlt"],
             r["datum_zahlung"], r["steuerart"], r["quelle"], r["verwendung"], r["faellig"], r["empfaenger"], r["notiz"],
             r["steueranteil_prozent"]]   # 0.15.0 (A-215): geänderter Anteil → neue Fassung
    return hashlib.sha256("|".join("" if t is None else str(t) for t in teile).encode()).hexdigest()


def excel_importieren(conn, path, wer="Import") -> dict:
    path = Path(path)
    datei_sha = sha256_file(path)
    res = {"neu": 0, "uebersprungen": 0, "geaendert": 0, "ausgeblendet": 0, "hinweise": [], "datei_sha256": datei_sha}
    seen: dict[str, int] = {}
    with tx(conn):
        for blatt, zeile, d in zeilen_lesen(path):
            rec = _normalisieren(blatt, zeile, d)
            key = import_key(rec)
            n = seen.get(key, 0) + 1
            seen[key] = n
            if n > 1:                       # echte Duplikate innerhalb der Datei bleiben getrennt erhalten
                key = f"{key}#{n}"
            rec["import_key"] = key
            if conn.execute("SELECT 1 FROM zahlung WHERE import_key=?", (key,)).fetchone():
                res["uebersprungen"] += 1
                continue
            alt = conn.execute(
                "SELECT id FROM zahlung WHERE import_ident=? AND herkunft='Import' AND status='aktiv' AND storno_von_id IS NULL",
                (rec["import_ident"],)).fetchall() if "#" not in key else []
            for a in alt:
                conn.execute("UPDATE zahlung SET status='ausgeblendet' WHERE id=?", (a["id"],))
                log_aenderung(conn, "zahlung", a["id"], wer, "ausgeblendet",
                              f"Excel-Zeile {rec['import_ident']} wurde geändert (neue Fassung importiert)")
                suche.reindex_zahlung(conn, a["id"])
                res["ausgeblendet"] += 1
            if alt:
                res["geaendert"] += 1
            # A-106 (0.11.0): Kategorie als id aus der Werteliste (Textspalte gibt es nicht mehr)
            from . import wertelisten
            rec["kategorie_id"] = wertelisten.id_aus_text(conn, "zahlung_kategorie", rec.pop("kategorie"))
            cols = ",".join(rec)
            cur = conn.execute(f"INSERT INTO zahlung({cols},herkunft) VALUES ({','.join('?' * len(rec))},'Import')",
                               tuple(rec.values()))
            log_aenderung(conn, "zahlung", cur.lastrowid, wer, "importiert", rec["import_ident"])
            suche.reindex_zahlung(conn, cur.lastrowid)
            res["neu"] += 1
            h = json.loads(rec["roh_json"]).get("_hinweise")
            if h:
                res["hinweise"].append({"blatt": blatt, "zeile": zeile, "hinweise": h})
        conn.execute("INSERT INTO import_lauf(dateiname,sha256,neu,uebersprungen,geaendert,ausgeblendet) VALUES (?,?,?,?,?,?)",
                     (path.name, datei_sha, res["neu"], res["uebersprungen"], res["geaendert"], res["ausgeblendet"]))
    return res
