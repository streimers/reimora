"""WEG-Eintrag wie das Mietverhältnis (B4/B5, U-35): Stammdaten mit Einheiten, monatliche
Hausgeld-Sollstellungen (Vorschau ein Monat) und „WEG-Zahlung bestätigen“ (je Einheit zwei
Buchungen: Hausgeld ohne Rücklagenanteil und Erhaltungsrücklage positiv, 0.13.0 zweizeilig).
Ereignisse mit Wirkung (Verwalterwechsel, Wirtschaftsplan) liegen in ereignisse.py und rufen
hier nur die Setter."""
from contextlib import nullcontext

from . import config, core, suche
from .core import Fehler, _flag, _iso, _month_add, _months
from .db import log_aenderung, tx
from .money import fmt_cent, parse_cent

WEG_FELDER = ("bezeichnung", "anschrift", "iban", "bic", "kontoinhaber", "beginn", "ende", "notiz")


def _holen(conn, wid):
    r = conn.execute("SELECT * FROM weg WHERE id=?", (wid,)).fetchone()
    if not r:
        raise Fehler("WEG nicht gefunden")
    return r


def _faellig(periode, tag):
    from .core import _faellig as f
    return f(periode, tag)


def _faellig_tag_weg(conn) -> int:
    from .stammdaten import FAELLIGKEIT_STANDARD      # 0.11.0 (W0): feste Vorbelegung, keine Einstellung mehr
    return FAELLIGKEIT_STANDARD


def _einheiten_dict(r):
    d = dict(r)
    return d


def einheiten(conn, wid):
    return [_einheiten_dict(r) for r in conn.execute(
        "SELECT * FROM weg_einheit WHERE weg_id=? ORDER BY sortierung, id", (wid,))]


def detail(conn, wid):
    w = dict(_holen(conn, wid))
    w["einheiten"] = einheiten(conn, wid)
    for e in w["einheiten"]:
        e["hausgeld"] = fmt_cent(e["hausgeld_cent"])
        e["ruecklage"] = fmt_cent(e["ruecklage_cent"])
    w["ereignisse"] = [dict(r) for r in conn.execute(
        "SELECT * FROM ereignis WHERE weg_id=? ORDER BY datum DESC, id DESC", (wid,))]
    w["verlauf"] = core.verlauf(conn, "weg", wid)
    offen = soll_offen(conn, wid)
    w["offene_monate"] = [{"periode": m["periode"], "offen_cent": m["offen_cent"]} for m in offen]
    return w


def liste(conn):
    out = []
    # 1.0.0 (WP7): Verwaltungsname mitgeben (LEFT JOIN) — Suchtext der WEG-Liste statt kontoinhaber
    for r in conn.execute(
            "SELECT w.*, k.name AS verwaltung FROM weg w LEFT JOIN kontakt k ON k.id = w.verwaltung_kontakt_id "
            "ORDER BY w.id").fetchall():
        d = dict(r)
        d["einheiten"] = len(einheiten(conn, r["id"]))
        d["offene_monate"] = len(soll_offen(conn, r["id"]))
        out.append(d)
    return out


def _verwaltung_name_aufloesen(conn, body, w):
    """1.0.0 (WP7): `verwaltung_name` (getrimmt, nicht leer) → Kontakt mit Rolle „Verwalter“ finden/anelegen.
    Muss INNERHALB der Transaktion des Aufrufers laufen (tx verschachtelt nicht); gewinnt gegen die ID."""
    vname = body.get("verwaltung_name")
    if isinstance(vname, str) and vname.strip():
        from .stammdaten import _kontakt_sicherstellen
        w["verwaltung_kontakt_id"] = _kontakt_sicherstellen(conn, vname, "Verwalter")


def _werte(conn, body, pflicht_beginn=True):
    w = {}
    for k in ("bezeichnung", "anschrift", "iban", "bic", "kontoinhaber", "notiz"):
        if k in body:
            v = body[k]
            w[k] = (v.strip() or None) if isinstance(v, str) else v
    if "beginn" in body or pflicht_beginn:
        w["beginn"] = _iso(body.get("beginn"), "beginn", pflicht=True)
    if "ende" in body:
        w["ende"] = _iso(body.get("ende"), "ende")
    if pflicht_beginn:
        bez = w.get("bezeichnung")
        if not isinstance(bez, str) or not bez.strip():
            raise Fehler("bezeichnung fehlt")
    # 1.0.0 (WP7): Verwaltung per Name anlegen (gewinnt gegen verwaltung_kontakt_id);
    # Auflösung über _kontakt_sicherstellen in der Transaktion von neu/aendern (tx verschachtelt nicht).
    if isinstance(body.get("verwaltung_name"), str) and body["verwaltung_name"].strip():
        return w
    kid = body.get("verwaltung_kontakt_id")
    if kid not in (None, ""):
        if not conn.execute("SELECT 1 FROM kontakt WHERE id=?", (kid,)).fetchone():
            raise Fehler("verwaltung_kontakt_id: Kontakt nicht gefunden")
        w["verwaltung_kontakt_id"] = int(kid)
    elif "verwaltung_kontakt_id" in body:
        w["verwaltung_kontakt_id"] = None
    return w


def _einheiten_pruefen(conn, body):
    """einheiten: [{bezeichnung, nummer?, anteil_tsd?, hausgeld?, ruecklage?}] — Beträge als Text."""
    from .stammdaten import _cent_feld
    out = []
    for e in body.get("einheiten") or []:
        if not isinstance(e, dict) or not (e.get("bezeichnung") or "").strip():
            raise Fehler("Einheit braucht eine Bezeichnung (z. B. „Wohnung Nr. 20“)")
        q = {"bezeichnung": e["bezeichnung"].strip(), "nummer": (e.get("nummer") or "").strip() or None,
             "anteil_tsd": None if e.get("anteil_tsd") in (None, "") else int(e["anteil_tsd"]),
             "hausgeld_cent": _cent_feld(e, "hausgeld"), "ruecklage_cent": _cent_feld(e, "ruecklage")}
        if q["ruecklage_cent"] < 0:
            raise Fehler("ruecklage darf nicht negativ sein")
        if q["ruecklage_cent"] > q["hausgeld_cent"]:
            raise Fehler("ruecklage darf nicht höher als das Hausgeld sein (ist darin enthalten)")
        out.append(q)
    return out


def neu(conn, body: dict, wer="App") -> dict:
    w = _werte(conn, body)
    es = _einheiten_pruefen(conn, body)
    if not (w.get("bezeichnung") or "").strip():
        raise Fehler("bezeichnung fehlt")
    with tx(conn):
        _verwaltung_name_aufloesen(conn, body, w)      # 1.0.0 (WP7): Kontakt-Anlage in derselben Transaktion
        cur = conn.execute(
            "INSERT INTO weg(bezeichnung,anschrift,verwaltung_kontakt_id,iban,bic,kontoinhaber,beginn,ende,notiz) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (w["bezeichnung"], w.get("anschrift"), w.get("verwaltung_kontakt_id"), w.get("iban"), w.get("bic"),
             w.get("kontoinhaber"), w["beginn"], w.get("ende"), w.get("notiz")))
        wid = cur.lastrowid
        for i, e in enumerate(es):
            conn.execute("INSERT INTO weg_einheit(weg_id,bezeichnung,nummer,anteil_tsd,hausgeld_cent,ruecklage_cent,sortierung) "
                         "VALUES (?,?,?,?,?,?,?)",
                         (wid, e["bezeichnung"], e["nummer"], e["anteil_tsd"], e["hausgeld_cent"], e["ruecklage_cent"], i))
        log_aenderung(conn, "weg", wid, wer, "angelegt")
        suche.reindex_weg(conn, wid)
        soll_erzeugen(conn, wid, wer=wer, _in_tx=True)     # 0.14.10 (A-114): Stammdaten + Soll-Zeilen in einer Transaktion
    return detail(conn, wid)


def aendern(conn, wid, body: dict, wer="App") -> dict:
    """Grund optional (0.13.0: Begründung im Bearbeiten optional); landet, wenn gegeben, im Verlauf.
    Einheiten werden einzeln über einheit_neu/einheit_aendern gepflegt."""
    grund = (body.get("grund") or "").strip()
    alt = _holen(conn, wid)
    w = _werte(conn, body, pflicht_beginn=False)
    if "bezeichnung" in w and not (w.get("bezeichnung") or "").strip():
        raise Fehler("bezeichnung fehlt")
    with tx(conn):                                        # 0.14.10 (A-114): Änderung + Soll-Erzeugung in einer Transaktion
        _verwaltung_name_aufloesen(conn, body, w)         # 1.0.0 (WP7): Kontakt-Auflösung vor dem Diff
        neu_ = {k: v for k, v in w.items() if alt[k] != v}
        if neu_:
            conn.execute(f"UPDATE weg SET {', '.join(k + '=?' for k in neu_)}, "
                         "geaendert=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?", (*neu_.values(), wid))
            log_aenderung(conn, "weg", wid, wer, "geändert", grund, {k: alt[k] for k in neu_})
            suche.reindex_weg(conn, wid)
        soll_erzeugen(conn, wid, wer=wer, _in_tx=True)
    return detail(conn, wid)



def einheit_neu(conn, wid, body: dict, wer="App") -> dict:
    _holen(conn, wid)
    e = _einheiten_pruefen(conn, {"einheiten": [body]})[0]
    n = conn.execute("SELECT COALESCE(MAX(sortierung),-1)+1 FROM weg_einheit WHERE weg_id=?", (wid,)).fetchone()[0]
    with tx(conn):
        cur = conn.execute("INSERT INTO weg_einheit(weg_id,bezeichnung,nummer,anteil_tsd,hausgeld_cent,ruecklage_cent,sortierung) "
                           "VALUES (?,?,?,?,?,?,?)",
                           (wid, e["bezeichnung"], e["nummer"], e["anteil_tsd"], e["hausgeld_cent"], e["ruecklage_cent"], n))
        log_aenderung(conn, "weg", wid, wer, "Einheit hinzugefügt", (body.get("grund") or e["bezeichnung"]),
                      {"bezeichnung": e["bezeichnung"], "hausgeld_cent": e["hausgeld_cent"], "ruecklage_cent": e["ruecklage_cent"]})
        suche.reindex_weg(conn, wid)
        soll_erzeugen(conn, wid, wer=wer, _in_tx=True)     # 0.14.10 (A-114): eine Transaktion
    return detail(conn, wid)


def einheit_aendern(conn, eid, body: dict, wer="App") -> dict:
    from .stammdaten import _cent_feld
    e = conn.execute("SELECT * FROM weg_einheit WHERE id=?", (eid,)).fetchone()
    if not e:
        raise Fehler("Einheit nicht gefunden")
    grund = (body.get("grund") or "").strip()   # 0.13.0: Begründung optional
    neu_ = {}
    if "bezeichnung" in body:
        v = (body["bezeichnung"] or "").strip()
        if not v:
            raise Fehler("bezeichnung fehlt")
        neu_["bezeichnung"] = v
    if "nummer" in body:
        neu_["nummer"] = (body["nummer"] or "").strip() or None
    if "anteil_tsd" in body:
        neu_["anteil_tsd"] = None if body["anteil_tsd"] in (None, "") else int(body["anteil_tsd"])
    for f in ("hausgeld", "ruecklage"):
        if f in body and body[f] not in (None, ""):
            neu_[f"{f}_cent"] = _cent_feld(body, f)
    if "ruecklage_cent" in neu_ and neu_["ruecklage_cent"] < 0:
        raise Fehler("ruecklage darf nicht negativ sein")
    hg = neu_.get("hausgeld_cent", e["hausgeld_cent"])
    rl = neu_.get("ruecklage_cent", e["ruecklage_cent"])
    if rl > hg:
        raise Fehler("ruecklage darf nicht höher als das Hausgeld sein (ist darin enthalten)")
    neu_ = {k: v for k, v in neu_.items() if e[k] != v}
    with tx(conn):                                         # 0.14.10 (A-114): Änderung + Soll-Erzeugung in einer Transaktion
        if neu_:
            conn.execute(f"UPDATE weg_einheit SET {', '.join(k + '=?' for k in neu_)} WHERE id=?", (*neu_.values(), eid))
            log_aenderung(conn, "weg", e["weg_id"], wer, "Einheit geändert", grund, {k: e[k] for k in neu_})
            suche.reindex_weg(conn, e["weg_id"])
        soll_erzeugen(conn, e["weg_id"], wer=wer, _in_tx=True)
    return detail(conn, e["weg_id"])


def loeschen(conn, wid, grund, wer="App"):
    from . import loeschen as _l
    return _l.loeschen(conn, "weg", wid, grund, wer)


# ---------------------------------------------------------------- Soll-Erzeugung (B4, wie B1)
def soll_erzeugen(conn, wid, heute=None, wer="App", _in_tx=False):
    """Idempotent: je Einheit Soll-Zeilen ab Beginn bis heute+1 Monat (respektiert ende);
    unbezahlte, nicht manuelle Zeilen bekommen aktuelle Einheiten-Werte.
    `_in_tx=True` (0.14.10, A-114): in der Transaktion des Aufrufers laufen (kein eigenes BEGIN)."""
    heute = heute or config.heute()
    w = _holen(conn, wid)
    von = w["beginn"][:7]
    ziel = _month_add(heute.strftime("%Y-%m"), 1)
    if w["ende"] and w["ende"][:7] < ziel:
        ziel = w["ende"][:7]
    tag = _faellig_tag_weg(conn)
    res = {"neu": 0, "angepasst": 0, "abweichung": [], "ausgeblendet": 0}
    horizon = _month_add(heute.strftime("%Y-%m"), 1)
    with (nullcontext() if _in_tx else tx(conn)):
        for e in einheiten(conn, wid):
            for per in _months(von, ziel):
                row = conn.execute("SELECT * FROM weg_sollstellung WHERE weg_einheit_id=? AND periode=?",
                                   (e["id"], per)).fetchone()
                if row is None:
                    if e["hausgeld_cent"] or e["ruecklage_cent"]:
                        conn.execute("INSERT INTO weg_sollstellung(weg_einheit_id,periode,hausgeld_cent,ruecklage_cent,faellig) "
                                     "VALUES (?,?,?,?,?)", (e["id"], per, e["hausgeld_cent"], e["ruecklage_cent"], _faellig(per, tag)))
                        res["neu"] += 1
                elif row["manuell"]:
                    continue
                elif row["hausgeld_cent"] != e["hausgeld_cent"] or row["ruecklage_cent"] != e["ruecklage_cent"] or row["ausgeblendet"] \
                        or row["faellig"] != _faellig(per, tag):   # 0.14.10 (A-138): Fälligkeitstag-Änderung zieht nach
                    if not conn.execute("SELECT 1 FROM weg_zahlung WHERE weg_sollstellung_id=?", (row["id"],)).fetchone():
                        conn.execute("UPDATE weg_sollstellung SET hausgeld_cent=?, ruecklage_cent=?, ausgeblendet=0, faellig=? WHERE id=?",
                                     (e["hausgeld_cent"], e["ruecklage_cent"], _faellig(per, tag), row["id"]))
                        res["angepasst"] += 1
                    elif row["hausgeld_cent"] != e["hausgeld_cent"] or row["ruecklage_cent"] != e["ruecklage_cent"]:
                        # 0.14.10 (A-138): nur ein geänderter Fälligkeitstag ist keine Betragsabweichung
                        res["abweichung"].append({"einheit": e["bezeichnung"], "periode": per,
                                                   "alt": [row["hausgeld_cent"], row["ruecklage_cent"]],
                                                   "neu": [e["hausgeld_cent"], e["ruecklage_cent"]]})
        # überzählige künftige Zeilen ausblenden (frühere Horizonte); Zeilen mit Zahlungen und manuelle bleiben
        for r in conn.execute(
                """SELECT w.id FROM weg_sollstellung w JOIN weg_einheit e ON e.id=w.weg_einheit_id
                   WHERE e.weg_id=? AND w.periode>? AND w.manuell=0 AND w.ausgeblendet=0
                     AND NOT EXISTS (SELECT 1 FROM weg_zahlung z WHERE z.weg_sollstellung_id=w.id)""", (wid, horizon)).fetchall():
            conn.execute("UPDATE weg_sollstellung SET ausgeblendet=1 WHERE id=?", (r["id"],))
            res["ausgeblendet"] += 1
        if w["ende"]:
            for r in conn.execute(
                    """SELECT w.id FROM weg_sollstellung w JOIN weg_einheit e ON e.id=w.weg_einheit_id
                       WHERE e.weg_id=? AND w.periode>? AND w.ausgeblendet=0
                         AND NOT EXISTS (SELECT 1 FROM weg_zahlung z WHERE z.weg_sollstellung_id=w.id)""",
                    (wid, w["ende"][:7])).fetchall():
                conn.execute("UPDATE weg_sollstellung SET ausgeblendet=1 WHERE id=?", (r["id"],))
                res["ausgeblendet"] += 1
        log_aenderung(conn, "weg", wid, wer, "weg_sollstellungen_erzeugt", vorher=res)
    return res


# ---------------------------------------------------------------- Offen / Bestätigen (B5)
def _soll_zeilen(conn, wid, heute=None):
    """Je WEG-Sollstellung: gezahlt = Summe der weg_zahlung-Zeilen (Teilzahlungen summieren sich);
    bezahlt = Hausgeld und Rücklage gedeckt; offen = nicht bezahlt und fällig ≤ heute."""
    heute = heute or config.heute()
    rows = conn.execute(
        """SELECT w.*, e.bezeichnung AS einheit, e.nummer, e.weg_id,
               COALESCE(gz.hausgeld, 0) AS gezahlt_hausgeld_cent, COALESCE(gz.ruecklage, 0) AS gezahlt_ruecklage_cent
           FROM weg_sollstellung w
           JOIN weg_einheit e ON e.id=w.weg_einheit_id
           LEFT JOIN (SELECT weg_sollstellung_id, SUM(hausgeld_cent) AS hausgeld, SUM(ruecklage_cent) AS ruecklage
                      FROM weg_zahlung GROUP BY weg_sollstellung_id) gz ON gz.weg_sollstellung_id=w.id
           WHERE e.weg_id=? AND w.ausgeblendet=0
           ORDER BY w.periode, e.sortierung, w.id""", (wid,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["rest_hausgeld_cent"] = r["hausgeld_cent"] - d["gezahlt_hausgeld_cent"]
        d["rest_ruecklage_cent"] = r["ruecklage_cent"] - d["gezahlt_ruecklage_cent"]
        d["bezahlt"] = d["rest_hausgeld_cent"] <= 0 and d["rest_ruecklage_cent"] <= 0
        d["offen"] = not d["bezahlt"] and r["faellig"] <= heute.isoformat()
        d["offen_cent"] = max(d["rest_hausgeld_cent"], 0)
        d["hausgeld"] = fmt_cent(r["hausgeld_cent"])
        d["ruecklage"] = fmt_cent(r["ruecklage_cent"])
        out.append(d)
    return out


def soll_offen(conn, wid, heute=None):
    heute = heute or config.heute()
    zeilen = _soll_zeilen(conn, wid, heute)
    monate = {}
    for z in zeilen:
        if z["offen"]:
            monate.setdefault(z["periode"], 0)
            monate[z["periode"]] += z["offen_cent"]
    return [{"periode": p, "offen_cent": c} for p, c in sorted(monate.items())]


def soll_monat(conn, wid, periode, heute=None):
    """Monatsansicht für „WEG-Zahlung bestätigen“: je Einheit eine Zeile (auch bezahlte, zur Anzeige)."""
    if not conn.execute("SELECT 1 FROM weg_sollstellung w JOIN weg_einheit e ON e.id=w.weg_einheit_id "
                        "WHERE e.weg_id=? AND w.periode=?", (wid, periode)).fetchone():
        raise Fehler(f"Keine WEG-Soll-Zeilen für {periode}")
    return {"weg_id": wid, "periode": periode,
            "einheiten": [z for z in _soll_zeilen(conn, wid, heute) if z["periode"] == periode]}


def weg_monate(conn, heute=None):
    """Offene WEG-Monate über alle WEGs (Eintrag in „Offen“, Kachel-Zähler)."""
    heute = heute or config.heute()
    out = []
    for w in conn.execute("SELECT * FROM weg ORDER BY id").fetchall():
        for m in soll_offen(conn, w["id"], heute):
            out.append({"weg_id": w["id"], "bezeichnung": w["bezeichnung"], **m})
    return out


def zahlung_bestaetigen(conn, body: dict, wer="App", heute=None):
    """B5, atomar (0.13.0 zweizeilig): je angehakter Einheit zwei Buchungen —
    „Hausgeld {Einheit} {Monat}“ (Hausgeld ohne Rücklagenanteil, Sofort) und
    „Erhaltungsrücklage {Einheit} {Monat}“ (positiv, steuerart 'keine') — plus eine weg_zahlung-Zeile.
    Ohne „Differenz akzeptiert“ ist ein Rest eine Teilzahlung — der Monat bleibt offen (Soll − Σ gezahlt);
    erst wenn Soll gedeckt ist, ist er bezahlt. „Differenz akzeptiert“ setzt Soll = Summe gezahlt (manuell=1)."""
    heute = heute or config.heute()
    wid = int(body.get("weg_id"))
    w = _holen(conn, wid)
    periode = str(body.get("periode") or "")[:7]
    datum = _iso(body.get("datum"), "datum", pflicht=True)
    grund = (body.get("grund") or "").strip() or None
    # 1.0.0 (WP7): Empfänger der WEG-Zahlung ist die WEG-Bezeichnung (nicht mehr Verwalter/Kontoinhaber)
    empfaenger = w["bezeichnung"]
    monat = core._monat_name(periode)
    rechnungsnr = f"Wirtschaftsplan {periode[:4]}"
    quelle = body.get("quelle")
    out = {"weg_id": wid, "periode": periode, "buchungen": []}
    with tx(conn):
        for e in body.get("einheiten") or []:
            eid = e.get("einheit_id")
            row = (conn.execute("SELECT * FROM weg_sollstellung WHERE weg_einheit_id=? AND periode=?",
                                (eid, periode)).fetchone() if eid is not None else None)
            if not row or conn.execute("SELECT weg_id FROM weg_einheit WHERE id=?", (row["weg_einheit_id"],)).fetchone()["weg_id"] != wid:
                raise Fehler("WEG-Soll-Zeile gehört nicht zu diesem WEG/Monat")
            vor = conn.execute("SELECT COALESCE(SUM(hausgeld_cent),0), COALESCE(SUM(ruecklage_cent),0) "
                               "FROM weg_zahlung WHERE weg_sollstellung_id=?", (row["id"],)).fetchone()
            vor_hg, vor_rl = vor[0], vor[1]
            haken = _flag(e.get("haken", True), "haken")
            if not haken:
                # 0.10.2/N1: Haken weg nur auf unberührten Zeilen — sonst liefe gezahltes Geld
                # gegen ein still auf 0 gesetztes Soll (Überzahlung im Export). Storno macht frei.
                if conn.execute("SELECT 1 FROM weg_zahlung WHERE weg_sollstellung_id=?", (row["id"],)).fetchone():
                    raise Fehler("Haken weg nicht möglich — für diese Einheit ist bereits gezahlt "
                                 "(Storno macht die Zeile wieder offen)")
                if row["hausgeld_cent"] == 0 and row["ruecklage_cent"] == 0:
                    raise Fehler("Haken weg nicht möglich — Soll ist bereits 0")
                g = (e.get("grund") or "").strip() or grund
                if not g:
                    raise Fehler("Haken weg braucht einen Grund (Schuldet nichts an die WEG)")
                conn.execute("UPDATE weg_sollstellung SET hausgeld_cent=0, ruecklage_cent=0, manuell=1 WHERE id=?", (row["id"],))
                log_aenderung(conn, "weg_sollstellung", row["id"], wer, "Soll geändert (Haken weg)", g,
                              {"hausgeld_cent": row["hausgeld_cent"], "ruecklage_cent": row["ruecklage_cent"]})
                out["buchungen"].append({"einheit_id": row["weg_einheit_id"], "keine_buchung": "Haken weg"})
                continue
            hg = int(e["hausgeld_cent"]) if e.get("hausgeld_cent") is not None else (
                parse_cent(e.get("hausgeld")) if e.get("hausgeld") not in (None, "") else row["hausgeld_cent"] - vor_hg)
            rl = int(e["ruecklage_cent"]) if e.get("ruecklage_cent") is not None else (
                parse_cent(e.get("ruecklage")) if e.get("ruecklage") not in (None, "") else row["ruecklage_cent"] - vor_rl)
            if hg < 0 or rl < 0:
                raise Fehler("gezahlt darf nicht negativ sein")
            if rl > hg:
                raise Fehler("gezahlt Rücklage darf nicht höher als das gezahlte Hausgeld sein")
            # Überzahlung bleibt ein Fehler — auch mit „Differenz akzeptiert“ (Summe je Komponente ≤ Soll)
            if hg + vor_hg > row["hausgeld_cent"] or rl + vor_rl > row["ruecklage_cent"]:
                raise Fehler(f"gezahlt übersteigt das Soll der Einheit ({fmt_cent(row['hausgeld_cent'] - vor_hg)} € Hausgeld offen) — "
                             "„Differenz akzeptiert“ ist nur für weniger gezahlt")
            if e.get("akzeptiert") and (hg + vor_hg != row["hausgeld_cent"] or rl + vor_rl != row["ruecklage_cent"]):
                g = (e.get("grund") or "").strip() or grund
                if not g:
                    raise Fehler("„Differenz akzeptiert“ braucht einen Grund")
                conn.execute("UPDATE weg_sollstellung SET hausgeld_cent=?, ruecklage_cent=?, manuell=1 WHERE id=?",
                             (hg + vor_hg, rl + vor_rl, row["id"]))
                log_aenderung(conn, "weg_sollstellung", row["id"], wer, "Soll geändert (Differenz akzeptiert)", g,
                              {"hausgeld_cent": row["hausgeld_cent"], "ruecklage_cent": row["ruecklage_cent"]})
            einheit = conn.execute("SELECT * FROM weg_einheit WHERE id=?", (row["weg_einheit_id"],)).fetchone()
            bezeichnung = einheit["bezeichnung"]
            # 0.13.0 (A3): zweizeilig — Hausgeld ohne Rücklagenanteil (Sofort), Rücklage positiv/'keine'
            if hg - rl > 0:
                z1 = core._zahlung_einfuegen(conn, {
                    "richtung": "Ausgabe", "kategorie_schluessel": "hausgeld", "steuerart": "Sofort",
                    "betrag_cent": hg - rl,
                    "verwendung": f"Hausgeld {bezeichnung} {monat}", "bezahlt": "ja", "datum_zahlung": datum,
                    "empfaenger": empfaenger, "rechnungsnr": rechnungsnr, "quelle": quelle, "notiz": grund,
                    "vorgangsbuchung": True,
                }, wer=wer, heute=heute)
                out["buchungen"].append({"einheit_id": row["weg_einheit_id"], "art": "Hausgeld", "id": z1["id"], "betrag": z1["betrag"]})
            else:
                z1 = None
            if rl > 0:
                z2 = core._zahlung_einfuegen(conn, {
                    "richtung": "Ausgabe", "kategorie_schluessel": "erhaltungsruecklage", "steuerart": "keine",
                    "betrag_cent": rl,          # positive Zuführung in den (einen) WEG-Topf
                    "verwendung": f"Erhaltungsrücklage {bezeichnung} {monat}", "bezahlt": "ja",
                    "datum_zahlung": datum, "empfaenger": empfaenger, "rechnungsnr": rechnungsnr, "quelle": quelle,
                    "notiz": grund, "vorgangsbuchung": True,
                }, wer=wer, heute=heute)
                out["buchungen"].append({"einheit_id": row["weg_einheit_id"], "art": "Erhaltungsrücklage", "id": z2["id"],
                                         "betrag": z2["betrag"]})
            else:
                z2 = None
            if z1 is None and z2 is None:
                raise Fehler("Nichts zu buchen — Hausgeld 0 (Haken weg statt 0 eingeben)")
            conn.execute("INSERT INTO weg_zahlung(weg_sollstellung_id, hausgeld_zahlung_id, ruecklage_zahlung_id, "
                         "hausgeld_cent, ruecklage_cent) VALUES (?,?,?,?,?)",
                         (row["id"], z1["id"] if z1 else None, z2["id"] if z2 else None, hg, rl))
        log_aenderung(conn, "weg", wid, wer, "weg_zahlung_bestaetigt", grund,
                      {"periode": periode, "datum": datum, "buchungen": len(out["buchungen"])})
    out["offene_monate"] = soll_offen(conn, wid, heute)
    return out
