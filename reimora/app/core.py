"""Kern: Sollstellungen, Zahlungen, Zuordnung/Abgleich, Storno/Ausblenden.
Alle Schreibwege des Backends laufen hier durch (App, später MCP/Hermes)."""
import calendar
import json
import re
from datetime import date, datetime

from . import suche
from . import config
from .db import log_aenderung, tx
from .money import fmt_cent, parse_cent

RICHTUNGEN = ("Einnahme", "Ausgabe")
STEUERARTEN = ("AfA Wohnung", "AfA Küche", "Finanzierung", "Sofort", "keine")
# A-106 (0.11.0): Kategorien wohnen in werteliste (Seed, id-Speicherung, Pflegbarkeit); dies ist der
# Seed-Katalog (KONZEPT 24.12.2026) — „Nebenkosten-VZ“ heißt überall „Nebenkosten“.
KATEGORIEN = ("Miete", "Stellplatz", "Küche", "Nebenkosten", "Hausgeld", "Erhaltungsrücklage",
              "Zinsen", "Tilgung", "Kaufpreis", "Erwerbsnebenkosten", "Vermietungskosten",
              "Darlehensrückfluss", "Reparatur", "Versicherung", "Vorschuss WEG", "Sonstiges")
VORSCHUSS_SCHLUESSEL = "vorschuss_weg"      # Zufluss an die WEG: steuerart 'keine'; Rückzahlung = Einnahme
VERBRAUCH_SCHLUESSEL = "ruecklage_verbraucht"   # 0.12.0: von der WEG verausgabte Erhaltungsrücklage (Sofort, bezahlt ja — 0.14.2: kein n/a mehr)
# 0.12.0 (§ 11 Abs. 1 Satz 2 EStG): regelmäßig wiederkehrende Zahlungen, für die der
# 10-Tage-Vorschlag gilt (Schlüssel aus Migration 013/Seed, kein Text-Fallback, A-124)
REGELMAESSIGE_SCHLUESSEL = ("miete", "nebenkosten", "hausgeld", "zinsen", "versicherung")
ARTEN = ("Miete", "Stellplatz", "Küche", "Nebenkosten")
WARN_TAG = 15      # Rückstandswarnung ab Monatsmitte (Sören 21.12.)


AFA_ARTEN = ("AfA Wohnung", "AfA Küche")     # 0.15.0 (A-215): AfA bleibt serverseitig immer 100 %


def _steueranteil_wert(wert) -> int:
    """1–100 oder Default 100; nur echte Ganzzahlen (float 98.0 / Text '98' ok, 98.5 nicht)."""
    if wert in (None, ""):
        return 100
    if isinstance(wert, bool):
        raise Fehler("steueranteil_prozent: Ganzzahl 1–100")
    if isinstance(wert, float):
        if not wert.is_integer():
            raise Fehler("steueranteil_prozent: Ganzzahl 1–100")
        p = int(wert)
    elif isinstance(wert, str):
        t = wert.strip()
        if not t.lstrip("+-").isdigit():
            raise Fehler("steueranteil_prozent: Ganzzahl 1–100")
        p = int(t)
    else:
        try:
            p = int(wert)
        except (TypeError, ValueError):
            raise Fehler("steueranteil_prozent: Ganzzahl 1–100")
    if not 1 <= p <= 100:
        raise Fehler("steueranteil_prozent: 1–100")
    return p


def _steueranteil_mit_art(steuerart: str, wert) -> int:
    """AfA-Buchungen immer 100: ein mitgeschickter Wert ≠ 100 wird abgewiesen."""
    p = _steueranteil_wert(wert)
    if steuerart in AFA_ARTEN and p != 100:
        raise Fehler("AfA-Buchungen haben immer Steueranteil 100 %")
    return 100 if steuerart in AFA_ARTEN else p


class Fehler(ValueError):
    """Fachlicher Eingabefehler → HTTP 422/409 im API-Layer."""


def _iso(d, feld, pflicht=False):
    if d in (None, ""):
        if pflicht:
            raise Fehler(f"{feld} fehlt")
        return None
    try:
        return date.fromisoformat(str(d)[:10]).isoformat()
    except ValueError:
        raise Fehler(f"{feld}: Datum erwartet (YYYY-MM-DD), erhalten {d!r}")


def _month_add(ym: str, n: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    t = y * 12 + (m - 1) + n
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def _months(von: str, bis: str):
    m = von
    while m <= bis:
        yield m
        m = _month_add(m, 1)


# ---------------------------------------------------------------- Sollstellungen
def _betraege_fuer(mv, anpassungen, periode):
    """Beträge je Art für den Monat: letzte Anpassung mit ab_monat <= periode, sonst Basis."""
    werte = {"Miete": mv["grundmiete_cent"], "Stellplatz": mv["stellplatz_cent"],
             "Küche": mv["kueche_cent"], "Nebenkosten": mv["nebenkosten_vz_cent"]}
    for a in anpassungen:               # aufsteigend nach ab_monat
        if a["ab_monat"] <= periode:
            werte = {"Miete": a["grundmiete_cent"], "Stellplatz": a["stellplatz_cent"],
                     "Küche": a["kueche_cent"], "Nebenkosten": a["nebenkosten_vz_cent"]}
    return werte


def _faellig(periode: str, tag: int) -> str:
    y, m = int(periode[:4]), int(periode[5:7])
    return date(y, m, min(max(tag, 1), calendar.monthrange(y, m)[1])).isoformat()


def sollstellungen_erzeugen(conn, mv_id: int, bis: str | None = None, heute: date | None = None, wer="App"):
    """Idempotent: legt fehlende Soll-Zeilen an; unbezahlte werden bei Betragsänderung angepasst,
    bezahlte bleiben (Abweichung wird gemeldet); Monate nach Ende ohne Zuordnung werden ausgeblendet.
    Horizont (B1/U-31): laufender und Folgemonat — nur für Monate der Vertragslaufzeit.
    Explizites `bis` erweitert den Horizont bewusst (Werkzeug „Sollstellungen erzeugen“); das
    B1-Aufräumen überzähliger künftiger Zeilen läuft dann nicht."""
    heute = heute or config.heute()
    mv = conn.execute("SELECT * FROM mietverhaeltnis WHERE id=?", (mv_id,)).fetchone()
    if not mv:
        raise Fehler("Mietverhältnis nicht gefunden")
    anp = conn.execute("SELECT * FROM mietanpassung WHERE mietverhaeltnis_id=? ORDER BY ab_monat", (mv_id,)).fetchall()
    von = mv["beginn"][:7]
    ende_m = mv["ende"][:7] if mv["ende"] else None
    ziel = bis or _month_add(heute.strftime("%Y-%m"), 1)
    if ende_m and ende_m < ziel:
        ziel = ende_m
    res = {"neu": 0, "angepasst": 0, "abweichung": [], "ausgeblendet": 0}
    horizon = _month_add(heute.strftime("%Y-%m"), 1)
    with tx(conn):
        for per in _months(von, ziel):
            for art, cent in _betraege_fuer(mv, anp, per).items():
                row = conn.execute("SELECT * FROM sollstellung WHERE mietverhaeltnis_id=? AND periode=? AND art=?",
                                   (mv_id, per, art)).fetchone()
                if row is None:
                    if cent:
                        conn.execute("INSERT INTO sollstellung(mietverhaeltnis_id,periode,art,soll_cent,faellig) VALUES (?,?,?,?,?)",
                                     (mv_id, per, art, cent, _faellig(per, mv["faellig_tag"])))
                        res["neu"] += 1
                elif row["manuell"]:
                    continue                      # von Hand geändert (Minderung o. Ä.): nie überschreiben
                elif row["soll_cent"] != cent or row["ausgeblendet"] \
                        or row["faellig"] != _faellig(per, mv["faellig_tag"]):   # 0.14.10 (A-138): Fälligkeitstag-Änderung zieht nach
                    ist = conn.execute("SELECT COALESCE(SUM(betrag_cent),0) FROM zuordnung WHERE sollstellung_id=?",
                                       (row["id"],)).fetchone()[0]
                    if ist == 0:
                        conn.execute("UPDATE sollstellung SET soll_cent=?, ausgeblendet=?, faellig=? WHERE id=?",
                                     (cent, 0 if cent else 1, _faellig(per, mv["faellig_tag"]), row["id"]))
                        res["angepasst"] += 1
                    elif row["soll_cent"] != cent:
                        res["abweichung"].append({"periode": per, "art": art, "alt": row["soll_cent"], "neu": cent})
        if ende_m:
            for r in conn.execute("SELECT id FROM sollstellung WHERE mietverhaeltnis_id=? AND periode>? AND ausgeblendet=0",
                                  (mv_id, ende_m)).fetchall():
                ist = conn.execute("SELECT COALESCE(SUM(betrag_cent),0) FROM zuordnung WHERE sollstellung_id=?", (r["id"],)).fetchone()[0]
                if ist == 0:
                    conn.execute("UPDATE sollstellung SET ausgeblendet=1 WHERE id=?", (r["id"],))
                    res["ausgeblendet"] += 1
        # B1/U-31: überzählige künftige Zeilen (früher 11 Monate Vorschau) ohne Zuordnung und ohne
        # manuelle Änderung ausblenden — Zeilen mit Zuordnung oder manuell=1 bleiben unangetastet.
        if not bis:
            for r in conn.execute("SELECT id, manuell, ausgeblendet FROM sollstellung WHERE mietverhaeltnis_id=? AND periode>?",
                                  (mv_id, horizon)).fetchall():
                if r["manuell"] or r["ausgeblendet"]:
                    continue
                ist = conn.execute("SELECT COALESCE(SUM(betrag_cent),0) FROM zuordnung WHERE sollstellung_id=?", (r["id"],)).fetchone()[0]
                if ist == 0:
                    conn.execute("UPDATE sollstellung SET ausgeblendet=1 WHERE id=?", (r["id"],))
                    res["ausgeblendet"] += 1
        log_aenderung(conn, "mietverhaeltnis", mv_id, wer, "sollstellungen_erzeugen", vorher=res)
    suche.reindex_soll_mv(conn, mv_id)     # 0.13.1 (L-46): Soll-Zeilen im Suchindex aktuell halten
    return res


def _soll_ist(conn, mv_id, heute: date):
    """Je Sollstellung: ist = Summe der Zuordnungen aktiver Zahlungen."""
    rows = conn.execute("""
      SELECT s.*, COALESCE((SELECT SUM(z.betrag_cent) FROM zuordnung z JOIN zahlung p ON p.id=z.zahlung_id
                            WHERE z.sollstellung_id=s.id AND p.status='aktiv'),0) AS ist_cent
      FROM sollstellung s WHERE s.mietverhaeltnis_id=? AND s.ausgeblendet=0 ORDER BY s.periode, s.id""", (mv_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["rest_cent"] = r["soll_cent"] - r["ist_cent"]
        d["status"] = ("bezahlt" if d["rest_cent"] == 0 else "überzahlt" if d["rest_cent"] < 0
                       else "teilbezahlt" if r["ist_cent"] > 0 else "offen")
        d["ueberfaellig"] = d["rest_cent"] > 0 and r["faellig"] < heute.isoformat()
        # Warnung erst ab Monatsmitte: Zeilen des laufenden Monats zählen ab dem 15., ältere sofort
        d["mahnreif"] = d["rest_cent"] > 0 and (r["faellig"][:7] < heute.strftime("%Y-%m")
                                                or (r["faellig"][:7] == heute.strftime("%Y-%m") and heute.day >= WARN_TAG
                                                    and r["faellig"] <= heute.isoformat()))
        out.append(d)
    return out


def abgleich(conn, mv_id: int, heute: date | None = None):
    heute = heute or config.heute()
    zeilen = _soll_ist(conn, mv_id, heute)
    faellig = [z for z in zeilen if z["faellig"] <= heute.isoformat()]
    rueckstand = sum(z["rest_cent"] for z in faellig if z["rest_cent"] > 0)
    ueberzahlt = sum(-z["rest_cent"] for z in zeilen if z["rest_cent"] < 0)
    offen = [z for z in zeilen if z["rest_cent"] > 0]
    naechste = next((z for z in offen if z["faellig"] >= heute.isoformat()), None)
    unzugeordnet = conn.execute("""
      SELECT COALESCE(SUM(-p.betrag_cent - COALESCE((SELECT SUM(betrag_cent) FROM zuordnung WHERE zahlung_id=p.id),0)),0)
      FROM zahlung p WHERE p.mietverhaeltnis_id=? AND p.richtung='Einnahme' AND p.status='aktiv' AND p.storno_von_id IS NULL
        AND p.storniert_durch_id IS NULL""", (mv_id,)).fetchone()[0]
    return {
        "mietverhaeltnis_id": mv_id, "stand": heute.isoformat(),
        "soll_faellig_cent": sum(z["soll_cent"] for z in faellig),
        "ist_cent": sum(z["ist_cent"] for z in zeilen),
        "rueckstand_cent": rueckstand, "ueberzahlt_cent": ueberzahlt,
        "warnung_cent": sum(z["rest_cent"] for z in zeilen if z["mahnreif"]),
        "unzugeordnet_cent": unzugeordnet,
        "naechste_erwartete": ({"periode": naechste["periode"], "art": naechste["art"],
                                "rest_cent": naechste["rest_cent"], "faellig": naechste["faellig"]} if naechste else None),
        "zeilen": zeilen,
    }


# ---------------------------------------------------------------- Zahlungen
def _zahlung_dict(r):
    d = dict(r)
    d["betrag"] = fmt_cent(abs(r["betrag_cent"]))   # 0.14.5: Anzeigebetrag immer positiv, Richtung steht in `richtung` (auch Storno)
    d.pop("roh_json", None)
    return d


def zahlung_holen(conn, zid):
    r = conn.execute(ZAHLUNG_SEL + " WHERE z.id=?", (zid,)).fetchone()
    if not r:
        raise Fehler("Buchung nicht gefunden")
    return r


def _jahr(d):
    """Buchungsjahr (= Auswertungsblatt). Zuflussprinzip: Zahlungsdatum zuerst, offene Posten nach Rechnungsdatum."""
    if d.get("jahr"):
        return int(d["jahr"])
    for k in ("steuerjahr", "datum_zahlung", "datum_rechnung"):
        if d.get(k):
            return int(str(d[k])[:4])
    return config.heute().year


def steuerjahr_aus(bezahlt, datum_zahlung):
    """Steuerjahr = Zuflussjahr (§ 11 EStG): Jahr von datum_zahlung bei bezahlt=ja; offene Posten ohne."""
    if bezahlt == "ja" and datum_zahlung:
        return int(str(datum_zahlung)[:4])
    return None


def steuerjahr_hinweis(datum_zahlung):
    """§ 11 Abs. 1 Satz 2 EStG (10-Tage-Regel): Zahlung 22.12.–10.01. → Hinweis, Entscheidung per Hand.
    Der automatische Vorschlag (steuerjahr_vorschlag) greift nur mit Fälligkeit im Gegenfenster
    und einer regelmäßig wiederkehrenden Kategorie — sonst bleibt es bei diesem Hinweis.
    Liefert None oder {hinweis, standard, alternative}."""
    if not datum_zahlung:
        return None
    d = date.fromisoformat(str(datum_zahlung)[:10])
    if d.month == 12 and d.day >= 22:
        alt = d.year + 1
    elif d.month == 1 and d.day <= 10:
        alt = d.year - 1
    else:
        return None
    return {"hinweis": (f"Zahlung {d.strftime('%d.%m.%Y')} liegt im 10-Tage-Fenster um den Jahreswechsel "
                        f"(§ 11 Abs. 1 Satz 2 EStG). Regelmäßig wiederkehrende Zahlungen gelten im Jahr der "
                        f"Fälligkeit — hier fehlt die Fälligkeit im Gegenfenster oder die Zahlung ist nicht "
                        f"regelmäßig wiederkehrend, dann gilt das Zahlungsjahr. "
                        f"Steuerjahr {d.year} (Zahlung) oder {alt}? Bitte bewusst entscheiden."),
            "standard": d.year, "alternative": alt}


def steuerjahr_vorschlag(kat_schluessel, bezahlt, faellig, datum_zahlung):
    """10-Tage-Regel (§ 11 Abs. 1 Satz 2 EStG), automatische Vorbelegung (0.12.0): regelmäßig
    wiederkehrende Zahlung (Schlüssel), bezahlt, mit Fälligkeit im Gegenfenster.
    Zahlung 22.12.–31.12. + fällig 01.01.–10.01. des Folgejahres → Folgejahr; Zahlung
    01.01.–10.01. + fällig 22.12.–31.12. des Vorjahres → Vorjahr. Sonst None."""
    if bezahlt != "ja" or not datum_zahlung or not faellig:
        return None
    if kat_schluessel not in REGELMAESSIGE_SCHLUESSEL:
        return None
    z = date.fromisoformat(str(datum_zahlung)[:10])
    f = date.fromisoformat(str(faellig)[:10])
    if z.month == 12 and z.day >= 22 and f.month == 1 and f.day <= 10 and f.year == z.year + 1:
        vorschlag, richtung = z.year + 1, "gilt als im Folgejahr zugeflossen"
    elif z.month == 1 and z.day <= 10 and f.month == 12 and f.day >= 22 and f.year == z.year - 1:
        vorschlag, richtung = z.year - 1, "gilt als im Vorjahr abgeflossen"
    else:
        return None
    return {"vorschlag": vorschlag,
            "text": (f"{richtung} (10-Tage-Regel, § 11 Abs. 1 Satz 2 EStG): regelmäßig wiederkehrend, "
                     f"fällig am {f.strftime('%d.%m.%Y')}, gezahlt am {z.strftime('%d.%m.%Y')}"),
            "standard": z.year, "alternative": vorschlag}


def _steuerjahr_pruefen(sj, bezahlt, dz):
    """Manuelle Wahl nur bezahlt und nur Zahlungsjahr oder das Nachbarjahr im 10-Tage-Fenster."""
    if sj in (None, ""):
        return steuerjahr_aus(bezahlt, dz)
    sj = int(sj)
    std = steuerjahr_aus(bezahlt, dz)
    if std is None:
        raise Fehler("steuerjahr nur bei bezahlten Posten mit Zahlungsdatum")
    h = steuerjahr_hinweis(dz)
    if sj != std and not (h and sj == h["alternative"]):
        raise Fehler(f"steuerjahr {sj} nicht zulässig (Zahlungsjahr {std}" +
                     (f" oder {h['alternative']}" if h else "") + ")")
    return sj


def _flag(v, feld) -> int:
    if v in (None, "", 0, "0", False, "nein"):
        return 0
    if v in (1, "1", True, "ja"):
        return 1
    raise Fehler(f"{feld}: 0/1 (ja/nein) erwartet")


def _vorschuss_pruefen(kat: dict, richtung, steuerart, weg_topf=0):
    """Vorschuss WEG (Schlüssel an der Buchungskategorie): zwingend steuerart='keine'. Bei der Ausgabe
    (Zufluss) ist weg_topf verboten — sie steht über die Kategorie im Topf, das Häkchen würde doppelt
    zählen (NOTES-0.13.0 Auflage 1). Die Rückzahlung (Einnahme) mindert den Topf über das Häkchen.
    0.13.1 (L-75): dasselbe Häkchen-Verbot gilt für Ausgaben der Kategorie Erhaltungsrücklage
    (auch Turnus-Buchungen) — auch sie stehen schon über die Kategorie im Topf."""
    if kat.get("schluessel") == VORSCHUSS_SCHLUESSEL and steuerart != "keine":
        raise Fehler("Vorschuss WEG trägt keine Steuerzuordnung (steuerart='keine' ist zwingend)")
    if weg_topf and richtung == "Ausgabe" and kat.get("schluessel") in (VORSCHUSS_SCHLUESSEL, "erhaltungsruecklage"):
        raise Fehler("weg_topf: Erhaltungsrücklage und Vorschuss WEG (Ausgabe) zählen bereits über die "
                     "Kategorie — das Häkchen würde doppelt zählen")


def zahlung_anlegen(conn, d: dict, wer="App", heute: date | None = None, ohne_auto=False):
    """d: verwendung, betrag (Text/Zahl) oder betrag_cent, richtung, kategorie, steuerart, … Einnahmen werden
    negativ gespeichert (Kostensicht); bei mietverhaeltnis_id wird automatisch/vorschlagsweise zugeordnet.
    ohne_auto=True: keine Automatik-Zuordnung (Monatsvorgänge B2/B5 bringen ihre Zuordnungen selbst mit)."""
    with tx(conn):
        return _zahlung_einfuegen(conn, d, wer, heute, ohne_auto)


# Zahlungen: Text der Buchungskategorie über Join (Spalte heißt kategorie_id, A-106);
# kategorie_schluessel liefert den internen Schlüssel mit (A-124), kategorie_steuerrelevant das
# 0.13.0-Flag der Kategorie (Hinweis „nicht steuerrelevant“ in Zeile/Detail/Formular)
ZAHLUNG_SEL = ("SELECT z.*, wk.text AS kategorie, wk.schluessel AS kategorie_schluessel, "
               "wk.steuerrelevant AS kategorie_steuerrelevant "
               "FROM zahlung z JOIN werteliste wk ON wk.id=z.kategorie_id")


def _kategorie_holen(conn, kategorie_id) -> dict:
    from . import wertelisten
    r = conn.execute("SELECT id, text, schluessel, gilt_fuer FROM werteliste WHERE id=?", (kategorie_id,)).fetchone()
    if not r:
        raise Fehler(f"Buchungskategorie #{kategorie_id} fehlt in der Werteliste")
    return dict(r)


def _zahlung_einfuegen(conn, d: dict, wer="App", heute: date | None = None, ohne_auto=False):
    """Legt die Buchung an — ohne eigene Transaktion (Aufrufer öffnet sie, z. B. Monatsvorgänge B2/B5).
    vorgangsbuchung=1 setzen nur die Monatsvorgänge (Mieteingang/WEG, W6)."""
    from . import wertelisten
    richtung = d.get("richtung", "Ausgabe")
    if richtung not in RICHTUNGEN:
        raise Fehler(f"richtung: {RICHTUNGEN}")
    steuerart = d.get("steuerart", "keine")
    if steuerart not in STEUERARTEN:
        raise Fehler(f"steuerart: {STEUERARTEN}")
    prozent = _steueranteil_mit_art(steuerart, d.get("steueranteil_prozent"))
    try:
        cent = int(d["betrag_cent"]) if d.get("betrag_cent") is not None else parse_cent(d.get("betrag"))
    except ValueError as e:
        raise Fehler(str(e))
    if cent == 0:
        raise Fehler("Betrag darf nicht 0 sein")
    if richtung == "Einnahme":
        cent = -abs(cent)
        if steuerart != "keine":
            raise Fehler("Einnahmen tragen keine Steuerzuordnung (AfA/Finanzierung/Sofort)")
    dz = _iso(d.get("datum_zahlung"), "datum_zahlung")
    dr = _iso(d.get("datum_rechnung"), "datum_rechnung")
    bezahlt = d.get("bezahlt") or ("ja" if dz else "nein")
    if bezahlt not in ("ja", "nein"):
        raise Fehler("bezahlt: ja|nein")
    if richtung == "Einnahme" and not dz:
        raise Fehler("Einnahme braucht datum_zahlung")
    sj = _steuerjahr_pruefen(d.get("steuerjahr"), bezahlt, dz)
    sj_herk = None if sj is None else ("manuell" if d.get("steuerjahr") not in (None, "") else "auto")
    if sj_herk == "manuell" and not (d.get("grund") or d.get("steuerjahr_grund") or "").strip():
        raise Fehler("Manuelles steuerjahr braucht einen Grund (grund)")
    # A-124 (0.11.1): interne Aufrufer geben den Schlüssel mit (kategorie_schluessel), nicht den Text
    if d.get("kategorie_schluessel"):
        kategorie_id = wertelisten.standard(conn, "zahlung_kategorie", d["kategorie_schluessel"])
    elif d.get("kategorie"):
        kategorie_id = wertelisten.id_aus_text(conn, "zahlung_kategorie", d["kategorie"])
    else:               # Vorbelegung über den Schlüssel (gelöscht/umbenannt → erster Eintrag alphabetisch)
        kategorie_id = wertelisten.standard(conn, "zahlung_kategorie",
                                            "miete" if richtung == "Einnahme" else "sonstiges")
    kat = _kategorie_holen(conn, kategorie_id)
    if richtung == "Ausgabe" and cent < 0 and kat.get("schluessel") != "erhaltungsruecklage":
        raise Fehler("Ausgabe braucht einen positiven Betrag (Rückbuchung: Storno; negativ nur bei Erhaltungsrücklage)")
    weg_topf = _flag(d.get("weg_topf"), "weg_topf")
    _vorschuss_pruefen(kat, richtung, steuerart, weg_topf)
    if kat.get("schluessel") == VERBRAUCH_SCHLUESSEL:      # 0.12.0: Verausgabung durch die WEG
        if richtung != "Ausgabe":
            raise Fehler("Erhaltungsrücklage verbraucht ist eine Ausgabe (Ihr Anteil laut WEG-Mitteilung)")
        if steuerart != "Sofort":
            raise Fehler("Erhaltungsrücklage verbraucht: steuerart='Sofort' ist zwingend (Abzug erst bei Verausgabung)")
        if dz:
            raise Fehler("Erhaltungsrücklage verbraucht: kein Zahlungsdatum (kein Geldabfluss)")
        if d.get("steuerjahr") not in (None, ""):
            raise Fehler("Erhaltungsrücklage verbraucht trägt kein steuerjahr")
        bezahlt, sj, sj_herk = "ja", None, None           # 0.14.2: beglichen, kein Geldabfluss — steuerjahr bleibt NULL, jahr folgt datum_rechnung/heute
    # 0.14.2: bezahlt=ja braucht datum_zahlung — Erhaltungsrücklage verbraucht ist die einzige
    # Ausnahme (beglichen ohne Zahlungsdatum), deshalb die Prüfung erst nach dem Verbrauch-Block
    if bezahlt == "ja" and not dz and kat.get("schluessel") != VERBRAUCH_SCHLUESSEL:
        raise Fehler("bezahlt=ja braucht datum_zahlung (Zuflussjahr)")
    # 0.12.0 (S4b): 10-Tage-Vorschlag (§ 11 Abs. 1 Satz 2) — nur ohne Handentscheidung (steuerjahr leer)
    vorschlag = None if kat.get("schluessel") == VERBRAUCH_SCHLUESSEL else \
        steuerjahr_vorschlag(kat.get("schluessel"), bezahlt, d.get("faellig"), dz)
    if vorschlag and d.get("steuerjahr") in (None, ""):
        sj, sj_herk = vorschlag["vorschlag"], "regel"
    verw = (d.get("verwendung") or "").strip()
    if not verw:
        raise Fehler("verwendung fehlt")
    mv_id = d.get("mietverhaeltnis_id")
    if richtung == "Einnahme" and not mv_id:
        n = conn.execute("SELECT id FROM mietverhaeltnis").fetchall()
        mv_id = n[0]["id"] if len(n) == 1 else None
    cur = conn.execute(
        """INSERT INTO zahlung(jahr,nr,verwendung,empfaenger,betrag_cent,richtung,kategorie_id,steuerart,datum_rechnung,
           rechnungsnr,faellig,bezahlt,datum_zahlung,quelle,notiz,mietverhaeltnis_id,vorgang_id,herkunft,
           steuerjahr,steuerjahr_herkunft,weg_topf,vorgangsbuchung,steueranteil_prozent)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (_jahr({"jahr": d.get("jahr"), "steuerjahr": sj, "datum_zahlung": dz, "datum_rechnung": dr}), d.get("nr"), verw,
         d.get("empfaenger"), cent, richtung, kategorie_id, steuerart, dr, d.get("rechnungsnr"),
         _iso(d.get("faellig"), "faellig"), bezahlt, dz, d.get("quelle"), d.get("notiz"), mv_id,
         d.get("vorgang_id"), wer, sj, sj_herk, weg_topf, 1 if d.get("vorgangsbuchung") else 0, prozent))
    zid = cur.lastrowid
    log_aenderung(conn, "zahlung", zid, wer, "angelegt",
                  "10-Tage-Regel (§ 11 Abs. 1 Satz 2)" if sj_herk == "regel"
                  else ((d.get("grund") or d.get("steuerjahr_grund")) if sj_herk == "manuell" else None))
    auto = None
    if richtung == "Einnahme" and mv_id and not ohne_auto:
        auto = _auto_zuordnen(conn, zid, heute or config.heute(), wer)
    suche.reindex_zahlung(conn, zid)
    out = _zahlung_dict(zahlung_holen(conn, zid))
    if sj_herk == "regel" and vorschlag:
        out["steuerjahr_hinweis"] = {"hinweis": vorschlag["text"], "standard": vorschlag["standard"],
                                     "alternative": vorschlag["vorschlag"]}
    else:
        out["steuerjahr_hinweis"] = steuerjahr_hinweis(dz) if sj is not None else None
    out["zuordnung"] = auto
    if richtung == "Einnahme" and mv_id and auto and not auto["zugeordnet"]:
        out["vorschlaege"] = vorschlaege(conn, zid, heute)
    return out


# ---------------------------------------------------------------- Zuordnung
def _rest_offen(conn, zid):
    z = zahlung_holen(conn, zid)
    verteilt = conn.execute("SELECT COALESCE(SUM(betrag_cent),0) FROM zuordnung WHERE zahlung_id=?", (zid,)).fetchone()[0]
    return -z["betrag_cent"] - verteilt


def _auto_zuordnen(conn, zid, heute, wer):
    """Eindeutig = (a) genau eine offene Soll-Zeile mit gleichem Rest und Monat der Zahlung oder
    (b) Betrag = Summe aller offenen Soll-Zeilen dieses Monats. Sonst nichts (→ Vorschlag)."""
    z = zahlung_holen(conn, zid)
    betrag = -z["betrag_cent"]
    monat = (z["datum_zahlung"] or "")[:7]
    offen = [s for s in _soll_ist(conn, z["mietverhaeltnis_id"], heute) if s["rest_cent"] > 0]
    gleich = [s for s in offen if s["rest_cent"] == betrag and s["periode"] == monat]
    if len(gleich) == 1:
        zuordnen(conn, zid, [{"sollstellung_id": gleich[0]["id"], "betrag_cent": betrag}], wer, _intern=True)
        return {"zugeordnet": True, "regel": "eindeutig", "sollstellungen": [gleich[0]["id"]]}
    im_monat = [s for s in offen if s["periode"] == monat]
    if len(im_monat) > 1 and sum(s["rest_cent"] for s in im_monat) == betrag:
        zuordnen(conn, zid, [{"sollstellung_id": s["id"], "betrag_cent": s["rest_cent"]} for s in im_monat], wer, _intern=True)
        return {"zugeordnet": True, "regel": "monatssumme", "sollstellungen": [s["id"] for s in im_monat]}
    return {"zugeordnet": False, "regel": None, "sollstellungen": []}


def vorschlaege(conn, zid, heute: date | None = None, limit=3, alle=False):
    """Zuordnungs-Vorschläge. alle=True (U-27): alle offenen Soll-Zeilen des Zahlungsmonats
    (auch die darüber hinausliegenden, zur Anzeige in der Buchung), sonst die Top-3 über alle Monate."""
    heute = heute or config.heute()
    z = zahlung_holen(conn, zid)
    if not z["mietverhaeltnis_id"] or z["richtung"] != "Einnahme":
        return []
    rest = _rest_offen(conn, zid)
    monat = (z["datum_zahlung"] or "")[:7] or heute.strftime("%Y-%m")
    out = []
    for s in _soll_ist(conn, z["mietverhaeltnis_id"], heute):
        if s["rest_cent"] <= 0:
            continue
        if alle and s["periode"] != monat:
            continue
        diff = abs((int(s["periode"][:4]) * 12 + int(s["periode"][5:])) - (int(monat[:4]) * 12 + int(monat[5:])))
        score = (0 if s["rest_cent"] == rest else 1, diff, s["faellig"])
        out.append((score, {"sollstellung_id": s["id"], "periode": s["periode"], "art": s["art"],
                            "rest_cent": s["rest_cent"], "passt_betrag": s["rest_cent"] == rest,
                            "vorschlag_cent": min(rest, s["rest_cent"])}))
    out.sort(key=lambda t: t[0])
    return [o for _, o in out if alle] if alle else [o for _, o in out[:limit]]


def zuordnen(conn, zid, allokationen, wer="App", grund=None, _intern=False):
    """Bestätigte Zuordnung. Summe ≤ Zahlungsbetrag (Rest bleibt 'unzugeordnet'); je Soll-Zeile darf
    überzahlt werden nur, wenn kein Soll-Rest-Vorschlag entgegensteht — Überzahlung wird angezeigt, nicht verboten."""
    z = zahlung_holen(conn, zid)
    if z["richtung"] != "Einnahme" or z["status"] != "aktiv":
        raise Fehler("Nur aktive Einnahmen lassen sich Soll-Zeilen zuordnen")
    if z["storno_von_id"] or z["storniert_durch_id"]:
        raise Fehler("Stornierte Buchungen und Storno-Buchungen werden nicht zugeordnet")
    summe = 0
    for a in allokationen:
        c = int(a["betrag_cent"])
        if c <= 0:
            raise Fehler("Zuordnungsbetrag muss positiv sein")
        s = conn.execute("SELECT * FROM sollstellung WHERE id=?", (a["sollstellung_id"],)).fetchone()
        if not s or s["mietverhaeltnis_id"] != z["mietverhaeltnis_id"]:
            raise Fehler("Soll-Zeile gehört nicht zum Mietverhältnis der Zahlung")
        summe += c
    if summe > _rest_offen(conn, zid):
        raise Fehler("Zuordnung übersteigt den noch nicht verteilten Betrag der Zahlung")

    def _do():
        for a in allokationen:
            conn.execute("INSERT INTO zuordnung(zahlung_id,sollstellung_id,betrag_cent) VALUES (?,?,?)",
                         (zid, a["sollstellung_id"], int(a["betrag_cent"])))
        log_aenderung(conn, "zahlung", zid, wer, "zugeordnet", grund, vorher={"allokationen": allokationen})
    if _intern:
        _do()
    else:
        with tx(conn):
            _do()


# ---------------------------------------------------------------- Ändern / Ausblenden / Storno
AENDERBAR = ("verwendung", "empfaenger", "kategorie", "steuerart", "datum_rechnung", "rechnungsnr", "faellig",
             "datum_zahlung", "quelle", "notiz", "bezahlt", "vorgang_id", "beleg_dokument_id", "steuerjahr", "weg_topf",
             "jahr", "steueranteil_prozent")
_GESPERRT_BEI_VORGANG = ("bezahlt", "datum_zahlung", "kategorie", "jahr")   # B5/A7: Vorgangsbuchungen nur über den Monatsvorgang; 1.0.6 (A-223): auch jahr


def ist_vorgangsbuchung(conn, z) -> bool:
    """W6: aus dem Turnus erzeugt (Mieteingang/WEG-Zahlung/Kreditrate, Merkmal zahlung.vorgangsbuchung)
    oder in weg_zahlung/darlehen_zahlung verknüpft. Von Hand erfasste Miete-Einnahmen bleiben frei bearbeitbar."""
    if z["vorgangsbuchung"]:
        return True
    if conn.execute("SELECT 1 FROM weg_zahlung WHERE hausgeld_zahlung_id=? OR ruecklage_zahlung_id=?",
                    (z["id"], z["id"])).fetchone():
        return True
    return bool(conn.execute("SELECT 1 FROM darlehen_zahlung WHERE zins_zahlung_id=? OR tilgung_zahlung_id=?",
                             (z["id"], z["id"])).fetchone())


def zahlung_aendern(conn, zid, felder: dict, grund: str, wer="App"):
    from . import wertelisten
    z = zahlung_holen(conn, zid)
    if z["status"] != "aktiv":
        raise Fehler("Ausgeblendete Buchung zuerst wiederherstellen")
    vorgang = ist_vorgangsbuchung(conn, z)
    felder = dict(felder)
    # 0.13.1 (Q-11): Betrag aktiver Ausgaben/Einnahmen im Bearbeiten änderbar — als Euro-Text (oder Zahl),
    # > 0; das Vorzeichen setzt der Server aus der Richtung. betrag_cent bleibt gesperrt; Richtung gesperrt
    # (Storno + neu); Vorgangsbuchungen und Storno-Zeilen sind abgelehnt.
    if "betrag_cent" in felder:
        raise Fehler("betrag_cent ist als Eingabe gesperrt — Betrag als Text (betrag, z. B. „12,34“)")
    hand_betrag = None
    if felder.get("betrag") not in (None, ""):
        if z["storno_von_id"] or z["storniert_durch_id"]:
            raise Fehler("Betrag von Storno-/stornierten Buchungen ist gesperrt — Storno-Paar bleibt unverändert")
        if vorgang:
            raise Fehler("Betrag einer Vorgangsbuchung (Mieteingang/WEG-Zahlung/Kreditrate) ist gesperrt — "
                         "über den Turnus oder Storno korrigieren")   # 1.0.7 (A-224): Oberflächen-Wort „Turnus“
        try:
            hand_betrag = parse_cent(felder["betrag"])
        except ValueError as e:
            raise Fehler(f"betrag: {e}")
        # Fix (Luna 8): kein abs() — eine negative Eingabe ist ein Fehler, kein stiller Vorzeichensturz
        if hand_betrag < 0:
            raise Fehler("betrag darf kein Minus haben — das Vorzeichen setzt die Richtung")
        if hand_betrag <= 0:
            raise Fehler("betrag muss größer als 0 sein (Vorzeichen setzt die Richtung)")
        hand_betrag = hand_betrag if z["richtung"] == "Ausgabe" else -hand_betrag
        felder.pop("betrag")
    neu = {}
    hand_jahr = None
    for k, v in felder.items():
        if k not in AENDERBAR:
            raise Fehler(f"Feld {k!r} ist nicht änderbar (Richtung: Storno + neue Buchung; "
                          f"Betrag: Feld betrag, Q-11)")
        if vorgang and k in _GESPERRT_BEI_VORGANG:
            raise Fehler(f"{k} ist bei einer Vorgangsbuchung (Mieteingang/WEG-Zahlung/Kreditrate) gesperrt — "
                         "über Mieteingang/WEG-Zahlung/Kreditrate korrigieren oder stornieren")
        if k in ("datum_rechnung", "faellig", "datum_zahlung"):
            v = _iso(v, k)
        if k == "steuerart" and v not in STEUERARTEN:
            raise Fehler(f"steuerart: {STEUERARTEN}")
        if k == "kategorie":
            neu["kategorie_id"] = wertelisten.id_aus_text(conn, "zahlung_kategorie", v)
            continue
        if k == "bezahlt" and v not in ("ja", "nein"):
            raise Fehler("bezahlt: ja|nein")
        if k == "weg_topf":
            v = _flag(v, "weg_topf")
        if k == "jahr":       # W4 (A-109): von Hand nur im Bearbeiten, mit Grund (global Pflicht), 1980–2100
            if v in (None, ""):
                continue      # leer = automatisch (bei Datumsänderung neu gerechnet)
            try:
                hand_jahr = int(v)
            except (TypeError, ValueError):
                raise Fehler("jahr: Zahl 1980–2100")
            if not 1980 <= hand_jahr <= 2100:
                raise Fehler("jahr: 1980–2100")
            continue
        if k == "steueranteil_prozent":   # 0.15.0 (A-215): Prüfung/Endzustand unten (AfA-Wechsel)
            neu[k] = v
            continue
        neu[k] = v
    if neu.get("steuerjahr") == "":
        neu["steuerjahr"] = None
    if z["richtung"] == "Einnahme" and neu.get("steuerart", "keine") != "keine":
        raise Fehler("Einnahmen tragen keine Steuerzuordnung")
    vorher = {"kategorie" if kk == "kategorie_id" else kk: z["kategorie" if kk == "kategorie_id" else kk]
              for kk in neu}
    if hand_betrag is not None and hand_betrag != z["betrag_cent"]:    # 0.13.1 (Q-11): Verlauf alt → neu
        neu["betrag_cent"] = hand_betrag
        vorher["betrag_cent"] = z["betrag_cent"]
    if not neu and hand_jahr is None:
        return _zahlung_dict(z)
    # Vorschuss WEG / WEG-Topf: Endzustand prüfen (weg_topf gilt seit 0.13.0 für Ausgaben und Einnahmen)
    kat_neu = _kategorie_holen(conn, neu.get("kategorie_id", z["kategorie_id"]))
    st_neu, wt_neu = neu.get("steuerart", z["steuerart"]), neu.get("weg_topf", z["weg_topf"])
    # 0.15.0 (A-215): Endzustand des Steueranteils — ein expliziter Wert wird gegen die (neue) Steuerart geprüft
    # (AfA + ≠ 100 → Fehler); ein fehlender Wert wird beim Wechsel auf AfA still auf 100 zurückgesetzt.
    if "steueranteil_prozent" in neu:
        neu["steueranteil_prozent"] = _steueranteil_mit_art(st_neu, neu["steueranteil_prozent"])
        vorher["steueranteil_prozent"] = z["steueranteil_prozent"]
    elif "steuerart" in neu and st_neu in AFA_ARTEN and z["steueranteil_prozent"] != 100:
        neu["steueranteil_prozent"] = 100
        vorher["steueranteil_prozent"] = z["steueranteil_prozent"]
    if {"kategorie_id", "steuerart", "weg_topf"} & set(neu):
        _vorschuss_pruefen(kat_neu, z["richtung"], st_neu, wt_neu)
    # 0.12.0 (S3): Endzustand „Erhaltungsrücklage verbraucht“ — Sofort/bezahlt erzwingen (Anlegen wie Ändern)
    kat_alt = _kategorie_holen(conn, z["kategorie_id"])
    verbrauch_neu = kat_neu.get("schluessel") == VERBRAUCH_SCHLUESSEL
    verbrauch_alt = kat_alt.get("schluessel") == VERBRAUCH_SCHLUESSEL
    if verbrauch_neu:
        if z["richtung"] != "Ausgabe":
            raise Fehler("Erhaltungsrücklage verbraucht ist eine Ausgabe (Ihr Anteil laut WEG-Mitteilung)")
        if st_neu != "Sofort":
            raise Fehler("Erhaltungsrücklage verbraucht: steuerart='Sofort' ist zwingend (Abzug erst bei Verausgabung)")
        if not verbrauch_alt and "bezahlt" not in neu:
            neu["bezahlt"] = "ja"                # Kategoriewechsel darauf erzwingt Sofort/beglichen
        elif "bezahlt" in neu and neu["bezahlt"] != "ja":
            raise Fehler("bezahlt bleibt ja (Erhaltungsrücklage verbraucht ist beglichen, kein Geldabfluss)")
        if neu.get("datum_zahlung", z["datum_zahlung"]):
            raise Fehler("Erhaltungsrücklage verbraucht: kein Zahlungsdatum (kein Geldabfluss)")
        neu["steuerjahr"] = None
        neu["steuerjahr_herkunft"] = None
        vorher["steuerjahr"] = z["steuerjahr"]
        vorher["steuerjahr_herkunft"] = z["steuerjahr_herkunft"]
    elif {"bezahlt", "datum_zahlung", "steuerjahr", "faellig", "kategorie_id"} & set(neu):
        # 0.12.0 (S4b): Vorschlag neu rechnen bei auto/regel; Handentscheidung (manuell) bleibt stehen
        bez, dz = neu.get("bezahlt", z["bezahlt"]), neu.get("datum_zahlung", z["datum_zahlung"])
        if bez == "ja" and not dz:
            raise Fehler("bezahlt=ja braucht datum_zahlung (Zuflussjahr)")
        wunsch = neu.get("steuerjahr") if "steuerjahr" in neu else None   # neue Zahlungsdaten setzen die Vorgabe zurück
        if wunsch not in (None, ""):
            neu["steuerjahr"] = _steuerjahr_pruefen(wunsch, bez, dz)
            neu["steuerjahr_herkunft"] = "manuell"
        elif z["steuerjahr_herkunft"] == "manuell":
            neu.pop("steuerjahr", None)          # Sörens Wahl bleibt (Handentscheidung mit Grund)
            neu.pop("steuerjahr_herkunft", None)
        else:
            v = steuerjahr_vorschlag(kat_neu.get("schluessel"), bez, neu.get("faellig", z["faellig"]), dz)
            if v:
                neu["steuerjahr"], neu["steuerjahr_herkunft"] = v["vorschlag"], "regel"
            else:
                neu["steuerjahr"] = steuerjahr_aus(bez, dz)
                neu["steuerjahr_herkunft"] = None if neu["steuerjahr"] is None else "auto"
        if neu.get("steuerjahr_herkunft") == "manuell" and not (grund or "").strip():
            raise Fehler("Manuelles steuerjahr braucht einen Grund")
        vorher["steuerjahr"] = z["steuerjahr"]
        vorher["steuerjahr_herkunft"] = z["steuerjahr_herkunft"]
    if hand_jahr is not None:
        # W4: Hand-Jahr gewinnt auch in derselben Anfrage wie Datum/bezahlt/steuerjahr (keine Neuberechnung)
        neu["jahr"] = hand_jahr
        neu["jahr_manuell"] = 1
        vorher["jahr"] = z["jahr"]
    elif {"datum_rechnung", "datum_zahlung", "bezahlt", "steuerjahr"} & set(neu):
        # A-109: Jahr folgt bei jeder Buchung dem Zahlungs-/Rechnungsdatum bzw. steuerjahr (Import-Ausnahme entfällt)
        neu["jahr"] = _jahr({"steuerjahr": neu.get("steuerjahr", z["steuerjahr"]),
                             "datum_zahlung": neu.get("datum_zahlung", z["datum_zahlung"]),
                             "datum_rechnung": neu.get("datum_rechnung", z["datum_rechnung"])})
        neu["jahr_manuell"] = 0
        vorher["jahr"] = z["jahr"]
    with tx(conn):
        sets = ", ".join(f"{k}=?" for k in neu)
        conn.execute(f"UPDATE zahlung SET {sets}, geaendert=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?",
                     (*neu.values(), zid))
        log_aenderung(conn, "zahlung", zid, wer, "geändert", grund, vorher)
        suche.reindex_zahlung(conn, zid)
    return _zahlung_dict(zahlung_holen(conn, zid))


def ausblenden(conn, zid, grund, wer="App"):
    if not (grund or "").strip():
        raise Fehler("Ausblenden braucht einen Grund")
    z = zahlung_holen(conn, zid)
    if z["status"] == "ausgeblendet":
        raise Fehler("Buchung ist bereits ausgeblendet")
    if z["storniert_durch_id"] or z["storno_von_id"]:
        raise Fehler("Stornierte Buchungen und Storno-Gegenbuchungen bleiben sichtbar (kein Ausblenden)")
    with tx(conn):
        conn.execute("UPDATE zahlung SET status='ausgeblendet', geaendert=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (zid,))
        log_aenderung(conn, "zahlung", zid, wer, "ausgeblendet", grund)
        suche.reindex_zahlung(conn, zid)
    return _zahlung_dict(zahlung_holen(conn, zid))


def wiederherstellen(conn, zid, grund, wer="App"):
    z = zahlung_holen(conn, zid)
    if z["status"] != "ausgeblendet":
        raise Fehler("Buchung ist nicht ausgeblendet")
    with tx(conn):
        conn.execute("UPDATE zahlung SET status='aktiv', geaendert=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (zid,))
        log_aenderung(conn, "zahlung", zid, wer, "wiederhergestellt", grund)
        suche.reindex_zahlung(conn, zid)
    return _zahlung_dict(zahlung_holen(conn, zid))


def storno(conn, zid, grund, wer="App", datum: str | None = None):
    """Echte Geldbewegung rückgängig: Gegenbuchung mit Grund; beide Zeilen bleiben sichtbar und zählen.
    0.13.1 (Q-4): Begründung optional (MCP verlangt sie weiter über das Werkzeug-Schema)."""
    grund = (grund or "").strip() or None
    z = zahlung_holen(conn, zid)
    if z["status"] != "aktiv":
        raise Fehler("Nur aktive Buchungen lassen sich stornieren")
    if z["storno_von_id"]:
        raise Fehler("Eine Storno-Buchung lässt sich nicht erneut stornieren")
    if z["storniert_durch_id"]:
        raise Fehler("Buchung ist bereits storniert")
    datum = _iso(datum, "datum") or config.heute().isoformat()
    with tx(conn):
        cur = conn.execute(
            """INSERT INTO zahlung(jahr,nr,verwendung,empfaenger,betrag_cent,richtung,kategorie_id,steuerart,datum_rechnung,
               rechnungsnr,faellig,bezahlt,datum_zahlung,quelle,notiz,mietverhaeltnis_id,storno_von_id,
               herkunft,weg_topf,vorgangsbuchung,jahr_manuell,steueranteil_prozent)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (z["jahr"], None, f"STORNO: {z['verwendung']}", z["empfaenger"], -z["betrag_cent"], z["richtung"],
             z["kategorie_id"],
             z["steuerart"], z["datum_rechnung"], z["rechnungsnr"], z["faellig"], z["bezahlt"],
             datum if z["bezahlt"] == "ja" else z["datum_zahlung"], z["quelle"], f"Storno zu #{zid}: {grund}",
             z["mietverhaeltnis_id"], zid, wer, z["weg_topf"],
             1 if z["vorgangsbuchung"] else 0, z["jahr_manuell"], z["steueranteil_prozent"]))
        sid = cur.lastrowid
        conn.execute("UPDATE zahlung SET storniert_durch_id=? WHERE id=?", (sid, zid))
        # B5: Storno einer WEG-Zahlung entfernt die weg_zahlung-Zeile (auch Teilzahlung) — der Monat
        # gilt anteilig oder ganz wieder als offen; die Gegenbuchung bleibt sichtbar und zählt.
        geloest = conn.execute("DELETE FROM weg_zahlung WHERE hausgeld_zahlung_id=? OR ruecklage_zahlung_id=?",
                               (zid, zid)).rowcount
        if geloest:
            log_aenderung(conn, "zahlung", zid, wer, "weg_verknuepfung_geloest", grund, {"weg_sollstellungen": geloest})
        # 0.14.0 (§3): Kreditrate komponentenweise lösen — Storno nur eines Teils (Zins ODER Tilgung)
        # darf den anderen Anteil nicht verlieren; erst wenn beide 0 sind, fällt die Zeile weg.
        for row in conn.execute("SELECT id, darlehen_sollstellung_id FROM darlehen_zahlung WHERE zins_zahlung_id=?",
                                (zid,)).fetchall():
            conn.execute("UPDATE darlehen_zahlung SET zins_zahlung_id=NULL, zins_cent=0 WHERE id=?", (row["id"],))
            log_aenderung(conn, "zahlung", zid, wer, "darlehen_verknuepfung_geloest", grund,
                          {"darlehen_sollstellung": row["darlehen_sollstellung_id"], "teil": "zins"})
        for row in conn.execute("SELECT id, darlehen_sollstellung_id FROM darlehen_zahlung WHERE tilgung_zahlung_id=?",
                                (zid,)).fetchall():
            conn.execute("UPDATE darlehen_zahlung SET tilgung_zahlung_id=NULL, tilgung_cent=0 WHERE id=?", (row["id"],))
            log_aenderung(conn, "zahlung", zid, wer, "darlehen_verknuepfung_geloest", grund,
                          {"darlehen_sollstellung": row["darlehen_sollstellung_id"], "teil": "tilgung"})
        conn.execute("DELETE FROM darlehen_zahlung WHERE zins_zahlung_id IS NULL AND tilgung_zahlung_id IS NULL "
                     "AND zins_cent=0 AND tilgung_cent=0")
        for a in conn.execute("SELECT * FROM zuordnung WHERE zahlung_id=?", (zid,)).fetchall():
            conn.execute("INSERT INTO zuordnung(zahlung_id,sollstellung_id,betrag_cent) VALUES (?,?,?)",
                         (sid, a["sollstellung_id"], -a["betrag_cent"]))
        log_aenderung(conn, "zahlung", zid, wer, "storniert", grund)
        log_aenderung(conn, "zahlung", sid, wer, "storno_angelegt", grund)
        suche.reindex_zahlung(conn, sid)
    return {"original": _zahlung_dict(zahlung_holen(conn, zid)), "storno": _zahlung_dict(zahlung_holen(conn, sid))}


def verlauf(conn, tabelle, did):
    return [dict(r) for r in conn.execute(
        "SELECT zeit,wer,aktion,grund,vorher_json FROM aenderung WHERE tabelle=? AND datensatz_id=? "
        "ORDER BY id DESC", (tabelle, did))]      # 0.13.1 (L-08): Verläufe neueste oben


def zahlungen_liste(conn, jahr=None, kategorie=None, steuerart=None, richtung=None, bezahlt=None,
                    ausgeblendet=False, limit=500, offset=0, mit_gesamt=False, weg_topf=None,
                    topf=None, von=None, bis=None):
    """0.13.0: `von`/`bis` filtern auf COALESCE(datum_zahlung, datum_rechnung, faellig) — Zeilen ohne
    Datum fallen dann raus. `topf=1` liefert die Topf-Menge (Kategorie Erhaltungsrücklage/Vorschuss
    WEG oder Häkchen weg_topf), `weg_topf=1` wie bisher nur die Häkchen-Zeilen."""
    from . import wertelisten
    w, p = [], []
    if jahr:
        w.append("z.jahr=?"); p.append(int(jahr))
    if kategorie:
        # A-124: unbekannter Text (umbenannt, alte Links/Bookmarks) → leere Liste statt Fehler
        try:
            kid = wertelisten.id_aus_text(conn, "zahlung_kategorie", kategorie)
        except Fehler:
            return {"daten": [], "gesamt": 0} if mit_gesamt else []
        w.append("z.kategorie_id=?"); p.append(kid)
    for col, v in (("z.steuerart", steuerart), ("z.richtung", richtung), ("z.bezahlt", bezahlt)):
        if v:
            w.append(f"{col}=?"); p.append(v)
    if weg_topf:      # W5: „mindert WEG-Topf“ — dieselbe Menge wie die Auswertungszahl (status='aktiv', weg_topf=1)
        w.append("z.weg_topf=1")
    if topf:          # 0.13.0: Topf-Menge für die Kachel WEG-Rücklagen (kategorie_schluessel oder Häkchen)
        w.append("(wk.schluessel IN ('erhaltungsruecklage','vorschuss_weg') OR z.weg_topf=1)")
    for feld, wert in (("von", von), ("bis", bis)):
        if wert:
            w.append(f"COALESCE(z.datum_zahlung, z.datum_rechnung, z.faellig) {'>=' if feld == 'von' else '<='} ?")
            p.append(str(wert)[:10])
    if not ausgeblendet:
        w.append("z.status='aktiv'")
    where = " WHERE " + " AND ".join(w) if w else ""
    gesamt = conn.execute("SELECT COUNT(*) FROM zahlung z JOIN werteliste wk ON wk.id=z.kategorie_id" + where,
                          p).fetchone()[0] if mit_gesamt else None
    sql = (ZAHLUNG_SEL + where + " ORDER BY z.jahr, COALESCE(z.nr,999999), z.id LIMIT ? OFFSET ?")
    daten = [_zahlung_dict(r) for r in conn.execute(sql, (*p, limit, offset)).fetchall()]
    return {"daten": daten, "gesamt": gesamt} if mit_gesamt else daten


# ---------------------------------------------------------------- Monatsvorgang Mieteingang (B2, U-29/U-32/U-33)
def _soll_zeile_dict(r, heute):
    d = dict(r)
    d["rest_cent"] = r["soll_cent"] - d["ist_cent"]
    d["offen"] = d["rest_cent"] > 0 and r["faellig"] <= heute.isoformat()
    return d


def mieteingang_monate(conn, heute: date | None = None):
    """Offene Mieteingang-Monate (B2): je (Mietverhältnis, Periode) ein Eintrag aus den vier
    Soll-Zeilen; offen = faellig ≤ heute und rest_cent > 0. Künftige zählen nicht."""
    heute = heute or config.heute()
    out = []
    for mv in conn.execute("SELECT * FROM mietverhaeltnis ORDER BY id").fetchall():
        zeilen = _soll_ist(conn, mv["id"], heute)
        monate = {}
        for z in zeilen:
            if z["rest_cent"] > 0 and z["faellig"] <= heute.isoformat():
                monate.setdefault(z["periode"], []).append(z)
        for periode, pos in sorted(monate.items()):
            out.append({
                "mietverhaeltnis_id": mv["id"], "periode": periode,
                "mieter": None, "offen_cent": sum(p["rest_cent"] for p in pos if p["faellig"] <= heute.isoformat()),
                "faellig": min(p["faellig"] for p in pos), "ueberfaellig": periode < heute.strftime("%Y-%m"),
                "positionen": pos})
    for e in out:      # Mietername nachreichen (erster Mieterkontakt)
        r = conn.execute("""SELECT k.name FROM mietverhaeltnis_person p JOIN kontakt k ON k.id=p.kontakt_id
                            WHERE p.mietverhaeltnis_id=? AND p.rolle='Mieter' ORDER BY p.sortierung, p.id LIMIT 1""",
                         (e["mietverhaeltnis_id"],)).fetchone()
        e["mieter"] = r["name"] if r else None
    return out


def mieteingang_monat(conn, mietverhaeltnis_id, periode, heute: date | None = None):
    """Eine Monatsansicht: alle vier Soll-Zeilen der Periode (auch schon bezahlte, zur Anzeige)."""
    heute = heute or config.heute()
    if not conn.execute("SELECT 1 FROM mietverhaeltnis WHERE id=?", (mietverhaeltnis_id,)).fetchone():
        raise Fehler("Mietverhältnis nicht gefunden")
    zeilen = [z for z in _soll_ist(conn, int(mietverhaeltnis_id), heute) if z["periode"] == periode]
    if not zeilen:
        # bleibt fachlich ein Fehler (API-Vertrag unverändert, Sören 25.12.); die Erfassungsmaske
        # fragt erst beim Tab-Wechsel nach und zeigt den Text als Hinweis
        raise Fehler(f"Keine Soll-Zeilen für {periode}")
    return {"mietverhaeltnis_id": int(mietverhaeltnis_id), "periode": periode, "heute": heute.isoformat(),
            "offen": any(z["rest_cent"] > 0 and z["faellig"] <= heute.isoformat() for z in zeilen),
            "positionen": zeilen}


def _monat_name(periode: str) -> str:
    namen = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
             "November", "Dezember")
    return f"{namen[int(periode[5:7]) - 1]} {periode[:4]}"


def mieteingang_bestaetigen(conn, body: dict, wer="App", heute: date | None = None):
    """Atomar (B2): je angehakter Position eine Zuordnung, eine Einnahme-Buchung über die Summe.
    Haken aus → Soll-Zeile 0 mit Grund (manuell=1); gezahlt < Soll mit „Differenz akzeptiert“ →
    Soll = gezahlt (manuell=1, Grund); ohne Haken in der Checkbox bleibt der Rest offen (Teilzahlung)."""
    heute = heute or config.heute()
    datum = _iso(body.get("datum"), "datum", pflicht=True)
    mvs = [r["id"] for r in conn.execute("SELECT id FROM mietverhaeltnis ORDER BY id")]
    mv_id = body.get("mietverhaeltnis_id") or (mvs[0] if len(mvs) == 1 else None)
    if not mv_id:
        raise Fehler("mietverhaeltnis_id fehlt")
    mv_id = int(mv_id)
    periode = str(body.get("periode") or "")[:7]
    if not re.fullmatch(r"\d{4}-\d{2}", periode):
        raise Fehler("periode: YYYY-MM")
    positionen = body.get("positionen") or []
    if not positionen:
        raise Fehler("positionen fehlen")
    grund = (body.get("grund") or "").strip() or None
    mieter = conn.execute("""SELECT k.name FROM mietverhaeltnis_person p JOIN kontakt k ON k.id=p.kontakt_id
                             WHERE p.mietverhaeltnis_id=? AND p.rolle='Mieter' ORDER BY p.sortierung, p.id LIMIT 1""",
                          (mv_id,)).fetchone()
    plan = []
    for p in positionen:
        sid = p.get("sollstellung_id")
        s = conn.execute("SELECT * FROM sollstellung WHERE id=?", (sid,)).fetchone()
        if not s or s["mietverhaeltnis_id"] != mv_id or s["periode"] != periode:
            raise Fehler("Soll-Zeile gehört nicht zu diesem Monat/Mietverhältnis")
        ist = conn.execute("SELECT COALESCE(SUM(z.betrag_cent),0) FROM zuordnung z JOIN zahlung p ON p.id=z.zahlung_id "
                           "WHERE z.sollstellung_id=? AND p.status='aktiv'", (sid,)).fetchone()[0]
        haken = _flag(p.get("haken", True), "haken")
        soll = s["soll_cent"]
        try:
            gezahlt = int(p["betrag_cent"]) if p.get("betrag_cent") is not None else (
                parse_cent(p.get("betrag")) if p.get("betrag") not in (None, "") else soll)
        except ValueError as e:
            raise Fehler(f"gezahlt: {e}")
        if haken:
            if gezahlt < 0:
                raise Fehler("gezahlt darf nicht negativ sein")
            if gezahlt < ist:
                raise Fehler(f"gezahlt kleiner als bereits zugeordnet ({fmt_cent(ist)} €)")
            if gezahlt > soll and not p.get("akzeptiert"):
                raise Fehler(f"gezahlt übersteigt das Soll ({fmt_cent(soll)} €)")
        else:
            # 0.10.4/N1: Haken weg nur auf unberührten Zeilen (wie WEG, 0.10.2)
            if ist > 0:
                raise Fehler("Haken weg nicht möglich — für diese Position ist bereits gezahlt — erst stornieren")
            if soll == 0:
                raise Fehler("Haken weg nicht möglich — Soll ist bereits 0")
        # 0.10.4/N2: „gezahlt“ ist der insgesamt gezahlte Betrag des Monats → gebucht wird die Differenz
        neu_teil = (gezahlt - ist) if haken else 0
        plan.append({"s": dict(s), "haken": haken, "gezahlt": gezahlt, "neu": neu_teil, "ist": ist,
                     "akzeptiert": bool(p.get("akzeptiert")), "grund": (p.get("grund") or "").strip() or None})
    summe = sum(p["neu"] for p in plan if p["haken"])
    if summe <= 0:
        raise Fehler("Nichts zu buchen — alle Positionen ohne Haken oder 0")
    with tx(conn):
        # W7 (0.10.4-Review): ist innerhalb der Transaktion (BEGIN IMMEDIATE) neu lesen und die
        # Prüfungen wiederholen — zwei parallele Bestätigungen dürfen dieselbe Differenz nicht doppelt buchen.
        for p in plan:
            ist = conn.execute("SELECT COALESCE(SUM(z.betrag_cent),0) FROM zuordnung z JOIN zahlung q ON q.id=z.zahlung_id "
                               "WHERE z.sollstellung_id=? AND q.status='aktiv'", (p["s"]["id"],)).fetchone()[0]
            if p["haken"]:
                if p["gezahlt"] < ist:
                    raise Fehler(f"gezahlt kleiner als bereits zugeordnet ({fmt_cent(ist)} €)")
                if p["gezahlt"] > p["s"]["soll_cent"] and not p["akzeptiert"]:
                    raise Fehler(f"gezahlt übersteigt das Soll ({fmt_cent(p['s']['soll_cent'])} €)")
                p["neu"] = p["gezahlt"] - ist
            elif ist > 0:
                raise Fehler("Haken weg nicht möglich — für diese Position ist bereits gezahlt — erst stornieren")
        summe = sum(p["neu"] for p in plan if p["haken"])
        if summe <= 0:
            raise Fehler("Nichts zu buchen — alle Positionen ohne Haken oder 0")
        for p in plan:
            s, sid = p["s"], p["s"]["id"]
            if not p["haken"]:
                # Mieter schuldet die Position nicht: Soll 0 mit Grund (manuell=1), keine Zuordnung
                g = p["grund"] or grund
                if not g:
                    raise Fehler("Haken weg braucht einen Grund (schuldet es nicht)")
                vorher = {"soll_cent": s["soll_cent"], "manuell": s["manuell"]}
                conn.execute("UPDATE sollstellung SET soll_cent=0, manuell=1, ausgeblendet=0 WHERE id=?", (sid,))
                log_aenderung(conn, "sollstellung", sid, wer, "Soll geändert (Haken weg)", g, vorher)
            elif p["akzeptiert"] and p["gezahlt"] < s["soll_cent"]:
                g = p["grund"] or grund
                if not g:
                    raise Fehler("„Differenz akzeptiert“ braucht einen Grund")
                vorher = {"soll_cent": s["soll_cent"], "manuell": s["manuell"]}
                conn.execute("UPDATE sollstellung SET soll_cent=?, manuell=1 WHERE id=?", (p["gezahlt"], sid))
                log_aenderung(conn, "sollstellung", sid, wer, "Soll geändert (Differenz akzeptiert)", g, vorher)
            elif p["akzeptiert"] and p["gezahlt"] != s["soll_cent"] and p["gezahlt"] > s["soll_cent"]:
                raise Fehler("gezahlt höher als Soll ist keine Differenz, sondern Überzahlung — Haken „Differenz akzeptiert“ entfernen")
        z = _zahlung_einfuegen(conn, {
            "richtung": "Einnahme", "kategorie_schluessel": "miete", "betrag_cent": summe,
            "verwendung": f"Mieteingang {mieter['name'] if mieter else 'Mieter'} {_monat_name(periode)}",
            "datum_zahlung": datum, "bezahlt": "ja", "empfaenger": mieter["name"] if mieter else None,
            "mietverhaeltnis_id": mv_id, "steuerart": "keine", "notiz": grund, "vorgangsbuchung": True,
        }, wer=wer, heute=heute, ohne_auto=True)
        zid = z["id"]
        allokationen = []
        for p in plan:
            if not p["haken"] or p["neu"] <= 0:
                continue
            allokationen.append({"sollstellung_id": p["s"]["id"], "betrag_cent": p["neu"]})
        if allokationen:
            zuordnen(conn, zid, allokationen, wer, grund, _intern=True)
    out = _zahlung_dict(zahlung_holen(conn, zid))
    out["zuordnungen"] = len(allokationen)
    monat = mieteingang_monat(conn, mv_id, periode, heute)
    out["offen"] = monat["offen"]
    suche.reindex_soll_mv(conn, mv_id)     # 0.13.1 (L-46): Soll-Änderungen (Haken weg/Differenz) neu indexieren
    return out
