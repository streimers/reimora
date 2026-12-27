"""Erfassung in der App: Mieteingang (Datum, Betrag, optional „von“/Notiz — Rest automatisch) und Ausgabe."""
from datetime import date

from . import core, dokumente, stammdaten, suche, vorgaenge
from .core import Fehler, _iso
from .db import log_aenderung, tx

MONATE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember")


def mieteingang(conn, d: dict, wer="App", heute: date | None = None) -> dict:
    """Pflicht: datum, betrag. Optional: von, notiz, mietverhaeltnis_id (bei genau einem Mietverhältnis automatisch).
    Verwendung, Kategorie, Steuerjahr und Zuordnung zu Soll-Zeilen setzt das Backend."""
    datum = _iso(d.get("datum"), "datum", pflicht=True)
    mvs = [r["id"] for r in conn.execute("SELECT id FROM mietverhaeltnis ORDER BY id")]
    mv_id = d.get("mietverhaeltnis_id") or (mvs[0] if len(mvs) == 1 else None)
    if not mv_id:
        raise Fehler("mietverhaeltnis_id fehlt" if mvs else "Kein Mietverhältnis angelegt (zuerst Stammdaten erfassen)")
    mv = stammdaten.detail(conn, int(mv_id))
    y, m = int(datum[:4]), int(datum[5:7])
    von = (d.get("von") or "").strip() or None
    z = core.zahlung_anlegen(conn, {
        "richtung": "Einnahme", "kategorie_schluessel": "miete", "betrag": d.get("betrag"), "betrag_cent": d.get("betrag_cent"),
        "verwendung": f"Mieteingang {mv['mieter']} {MONATE[m - 1]} {y}", "datum_zahlung": datum, "bezahlt": "ja",
        "empfaenger": von, "notiz": (d.get("notiz") or "").strip() or None, "mietverhaeltnis_id": mv["id"],
    }, wer=wer, heute=heute)
    return z


def ausgabe(conn, d: dict, wer="App", heute: date | None = None) -> dict:
    """Ausgabe erfassen. `steuerart` muss ausdrücklich mitgeschickt werden (das Formular belegt „Sofort“ vor und
    zeigt die Wahl sichtbar zur Bestätigung)."""
    if not d.get("steuerart"):
        raise Fehler("steuerart fehlt (Vorbelegung „Sofort“ im Formular sichtbar bestätigen)")
    bezahlt = d.get("bezahlt") or "nein"
    if bezahlt == "ja" and not d.get("datum_zahlung"):
        raise Fehler("bezahlt=ja braucht datum_zahlung")
    if d.get("vorgang_id"):
        vorgaenge.holen(conn, int(d["vorgang_id"]))
    felder = {k: d.get(k) for k in ("verwendung", "betrag", "betrag_cent", "kategorie", "steuerart", "datum_rechnung",
                                    "rechnungsnr", "faellig", "bezahlt", "datum_zahlung", "empfaenger", "notiz",
                                    "vorgang_id", "steuerjahr", "quelle", "weg_topf", "steueranteil_prozent")
              if d.get(k) not in (None, "")}
    felder.update(richtung="Ausgabe", bezahlt=bezahlt)
    if not felder.get("kategorie"):
        raise Fehler("kategorie fehlt")
    if not (felder.get("datum_rechnung") or felder.get("datum_zahlung")):
        raise Fehler("datum_rechnung oder datum_zahlung fehlt")
    if d.get("beleg_dokument_id"):          # vor dem Buchen prüfen, damit bei Fehler keine Buchung entsteht
        bd = conn.execute("SELECT zuordnung_typ FROM dokument WHERE id=?", (int(d["beleg_dokument_id"]),)).fetchone()
        if not bd:
            raise Fehler("Dokument nicht gefunden")
        if bd["zuordnung_typ"] or conn.execute("SELECT 1 FROM zahlung WHERE beleg_dokument_id=?", (int(d["beleg_dokument_id"]),)).fetchone():
            raise Fehler("Dokument ist bereits zugeordnet")
    z = core.zahlung_anlegen(conn, felder, wer=wer, heute=heute)
    if d.get("beleg_dokument_id"):
        beleg_setzen(conn, z["id"], int(d["beleg_dokument_id"]), wer)
        z = core._zahlung_dict(core.zahlung_holen(conn, z["id"])) | {k: z[k] for k in ("steuerjahr_hinweis",) if k in z}
    return z


def beleg_hochladen(conn, zid, fileobj, dateiname, wer="App") -> dict:
    """Datei speichern und als Beleg verknüpfen. Zuordnung steckt schon im Dokument-INSERT (eine Transaktion);
    ein Duplikat, das anderswo hängt, wird vor jeder Änderung abgelehnt."""
    core.zahlung_holen(conn, zid)
    dok = dokumente.speichern(conn, fileobj, dateiname, "zahlung", zid, wer)
    beleg_setzen(conn, zid, dok["id"], wer)
    return dok


def beleg_setzen(conn, zid, dokument_id, wer="App"):
    core.zahlung_holen(conn, zid)
    d = conn.execute("SELECT zuordnung_typ, zuordnung_id FROM dokument WHERE id=?", (dokument_id,)).fetchone()
    if not d:
        raise Fehler("Dokument nicht gefunden")
    if d["zuordnung_typ"] and (d["zuordnung_typ"], d["zuordnung_id"]) != ("zahlung", zid):
        raise Fehler("Dokument ist bereits einem anderen Datensatz zugeordnet")
    if conn.execute("SELECT 1 FROM zahlung WHERE beleg_dokument_id=? AND id<>?", (dokument_id, zid)).fetchone():
        raise Fehler("Dokument ist bereits Beleg einer anderen Buchung")
    with tx(conn):
        conn.execute("UPDATE zahlung SET beleg_dokument_id=? WHERE id=?", (dokument_id, zid))
        conn.execute("UPDATE dokument SET zuordnung_typ='zahlung', zuordnung_id=? WHERE id=? AND zuordnung_typ IS NULL",
                     (zid, dokument_id))
        log_aenderung(conn, "zahlung", zid, wer, "Beleg", str(dokument_id))
        suche.reindex_zahlung(conn, zid)


# ------------------------------------------------------------------ Vorschläge beim Buchen (A-091)
def vorschlaege(conn, limit=300) -> dict:
    """Auswahl aus bestehenden (aktiven, nicht stornierten) Buchungen: Verwendungen, Empfänger, Kategorien, Steuerarten,
    Vorlagen je Verwendung und die zuletzt gebuchte Ausgabe/Einnahme (zum Vorbelegen; Datum und Betrag ändert Sören)."""
    basis = ("FROM zahlung z JOIN werteliste wk ON wk.id=z.kategorie_id "
             "WHERE z.status='aktiv' AND z.storno_von_id IS NULL AND z.storniert_durch_id IS NULL")
    neueste = " ORDER BY COALESCE(z.datum_zahlung, z.datum_rechnung, '') DESC, z.id DESC"
    zeilen = conn.execute("SELECT z.id, z.verwendung, z.empfaenger, z.rechnungsnr, z.notiz, z.weg_topf, wk.text AS kategorie, "
                          "z.steuerart, z.richtung, z.betrag_cent, z.steueranteil_prozent " + basis + neueste).fetchall()
    verwendungen, vorlagen, empf = [], {}, {}
    for r in zeilen:
        v = (r["verwendung"] or "").strip()
        if v and v not in vorlagen and len(verwendungen) < limit:
            verwendungen.append(v)
            # 0.13.0: Vorlagen belegen alle Details vor (Betrag, Kategorie, Steuerart, Empfänger,
            # Rechnungsnr., WEG-Topf, Notiz) — nicht Datum/bezahlt/Fälligkeit/Zahlungsdatum
            vorlagen[v] = {"kategorie": r["kategorie"], "steuerart": r["steuerart"], "empfaenger": r["empfaenger"],
                           "richtung": r["richtung"], "betrag": core.fmt_cent(r["betrag_cent"]),
                           "rechnungsnr": r["rechnungsnr"], "notiz": r["notiz"], "weg_topf": bool(r["weg_topf"]),
                           "steueranteil_prozent": r["steueranteil_prozent"]}
        e = (r["empfaenger"] or "").strip()
        if e:
            empf[e] = empf.get(e, 0) + 1
    empfaenger = [e for e, _ in sorted(empf.items(), key=lambda t: (-t[1], t[0].lower()))][:limit]

    def letzte(richtung, extra="", extra_par=()):
        r = conn.execute("SELECT z.verwendung, wk.text AS kategorie, z.steuerart, z.empfaenger, z.richtung, "
                         "z.betrag_cent, z.steueranteil_prozent " + basis + " AND z.richtung=?" + extra + neueste + " LIMIT 1",
                         (richtung, *extra_par)).fetchone()
        return ({**{k: r[k] for k in ("verwendung", "kategorie", "steuerart", "empfaenger", "richtung",
                                      "steueranteil_prozent")},
                 "betrag": core.fmt_cent(r["betrag_cent"])} if r else None)

    from . import wertelisten
    miete = wertelisten.schluessel_text(conn, "zahlung_kategorie", "miete")
    # „letzte Einnahme ohne Miete“: Miete hat ihr eigenes Formular (Schlüssel miete, ggf. umbenannt)
    letzte_einnahme = letzte("Einnahme", " AND wk.text<>?", (miete,)) if miete else letzte("Einnahme")
    return {"verwendungen": verwendungen, "empfaenger": empfaenger, "vorlagen": vorlagen,
            "kategorien_ausgabe": wertelisten.kategorien_fuer_richtung(conn, "Ausgabe"),
            "kategorien_einnahme": wertelisten.kategorien_fuer_richtung(conn, "Einnahme"),
            "miete_kategorie": miete, "steuerarten": list(core.STEUERARTEN),
            "letzte": letzte("Ausgabe"), "letzte_einnahme": letzte_einnahme}
