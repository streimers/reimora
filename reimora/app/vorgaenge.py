"""Vorgänge (Tickets): Nummer JJJJ-NNN, Tags, manuelle Frist, Verlauf aus Einträgen.
Statuswechsel nie automatisch — nur per Hand (Verlauf in `aenderung`)."""
from datetime import date, datetime, timezone

from . import suche
from .core import Fehler, _iso
from . import config
from .db import log_aenderung, tx

STATUS = ("neu", "in Arbeit", "wartet auf Antwort", "erledigt", "geschlossen")
OFFEN = ("neu", "in Arbeit", "wartet auf Antwort")
RICHTUNGEN = ("ein", "aus")
# Kategorie (Ticket) und Art (Eintrag) sind pflegbare Wertelisten (A-106, 0.11.0): Prüfung gegen die
# Tabelle, Anzeige/Export bleiben Text. VORGANG_SEL/EINTRAG_SEL liefern den Text über den Join.
VORGANG_SEL = ("SELECT v.*, k.name AS kontakt, wk.text AS kategorie FROM vorgang v "
               "LEFT JOIN kontakt k ON k.id=v.kontakt_id LEFT JOIN werteliste wk ON wk.id=v.kategorie_id")
EINTRAG_SEL = ("SELECT e.*, wa.text AS art FROM eintrag e "
               "LEFT JOIN werteliste wa ON wa.id=e.art_id")
BALD_TAGE = 7
AENDERBAR = ("titel", "kategorie", "status", "frist", "fristhinweis", "kontakt_id", "objekt_id", "beschreibung",
             "richtung")   # 0.13.1 (Q-9/L-47): Ticket-Richtung ein|aus (NULL erlaubt)


def _jetzt() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalisiere_tags(tags) -> list[str]:
    """Kommagetrennter Text oder Liste → klein, getrimmt, ohne Doppelte, Reihenfolge erhalten."""
    if tags is None:
        return []
    teile = tags.split(",") if isinstance(tags, str) else list(tags)
    out = []
    for t in teile:
        t = " ".join(str(t).split()).lower()
        if t and len(t) <= 40 and t not in out:
            out.append(t)
    return out


def _pruefen(conn, felder: dict) -> dict:
    from . import wertelisten
    out = dict(felder)
    if "titel" in out:
        out["titel"] = (out["titel"] or "").strip()
        if not out["titel"]:
            raise Fehler("titel fehlt")
    if "kategorie" in out:
        if out["kategorie"] in (None, ""):
            out["kategorie_id"] = None
        else:
            out["kategorie_id"] = wertelisten.id_aus_text(conn, "vorgang_kategorie", out["kategorie"])
        del out["kategorie"]
    if "status" in out and out["status"] not in STATUS:
        raise Fehler(f"status: {STATUS}")
    if "frist" in out:
        out["frist"] = _iso(out["frist"], "frist")
    for f, tab in (("kontakt_id", "kontakt"), ("objekt_id", "objekt")):
        if f in out:
            if out[f] in (None, ""):
                out[f] = None
            else:
                out[f] = int(out[f])
                if not conn.execute(f"SELECT 1 FROM {tab} WHERE id=?", (out[f],)).fetchone():
                    raise Fehler(f"{f}: {tab} nicht gefunden")
    if "richtung" in out:      # 0.13.1 (Q-9): ein|aus oder NULL (leer löscht die Richtung)
        v = out["richtung"] or None
        if v and v not in RICHTUNGEN:
            raise Fehler(f"richtung: {RICHTUNGEN}")
        out["richtung"] = v
    return out


def _nummer(conn, jahr: int) -> str:
    r = conn.execute("SELECT MAX(CAST(SUBSTR(nummer, 6) AS INTEGER)) AS m FROM vorgang WHERE nummer LIKE ?",
                     (f"{jahr}-%",)).fetchone()
    return f"{jahr}-{(r['m'] or 0) + 1:03d}"


def _tags_setzen(conn, vid, tags):
    conn.execute("DELETE FROM vorgang_tag WHERE vorgang_id=?", (vid,))
    for t in tags:
        conn.execute("INSERT INTO vorgang_tag(vorgang_id, tag) VALUES (?,?)", (vid, t))


def holen(conn, vid):
    r = conn.execute("SELECT * FROM vorgang WHERE id=?", (vid,)).fetchone()
    if not r:
        raise Fehler("Ticket nicht gefunden")
    return r


def _anlegen_pruefen(conn, d: dict):
    f = _pruefen(conn, {k: d.get(k) for k in ("titel", "kategorie", "frist", "fristhinweis", "kontakt_id",
                                                "objekt_id", "beschreibung", "richtung") if k in d})
    if "titel" not in f:
        raise Fehler("titel fehlt")
    status = d.get("status") or "neu"
    if status not in STATUS:
        raise Fehler(f"status: {STATUS}")
    return f, status, normalisiere_tags(d.get("tags"))


def anlegen(conn, d: dict, wer="App", heute: date | None = None, dokument_ids=None, jetzt: datetime | None = None) -> dict:
    """Ticket anlegen. Mit `dokument_ids` entsteht in derselben Transaktion ein erster Eintrag mit diesen Anhängen."""
    heute = heute or config.heute()
    f, status, tags = _anlegen_pruefen(conn, d)
    dok_ids = [int(x) for x in (dokument_ids or [])]
    for did in dok_ids:
        if not conn.execute("SELECT 1 FROM dokument WHERE id=?", (did,)).fetchone():
            raise Fehler("Dokument nicht gefunden")
    with tx(conn):
        cols = {**f, "status": status, "nummer": _nummer(conn, heute.year), "erstellt_von": wer,
                "geaendert": _jetzt()}
        cur = conn.execute(f"INSERT INTO vorgang({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                           tuple(cols.values()))
        vid = cur.lastrowid
        _tags_setzen(conn, vid, tags)
        log_aenderung(conn, "vorgang", vid, wer, "angelegt")
        if dok_ids:
            jetzt = jetzt or config.jetzt()
            from . import wertelisten
            e = conn.execute("INSERT INTO eintrag(vorgang_id,datum,zeit,art_id,richtung,text,erstellt) VALUES (?,?,?,?,?,?,?)",
                             (vid, heute.isoformat(), jetzt.strftime("%H:%M"),
                              wertelisten.id_aus_text(conn, "eintrag_art", "Notiz"), None,
                              "Anhang beim Anlegen", _jetzt())).lastrowid
            for did in dok_ids:
                conn.execute("INSERT OR IGNORE INTO eintrag_anhang(eintrag_id,dokument_id) VALUES (?,?)", (e, did))
                conn.execute("UPDATE dokument SET zuordnung_typ='vorgang', zuordnung_id=? WHERE id=? AND zuordnung_typ IS NULL",
                             (vid, did))
            log_aenderung(conn, "eintrag", e, wer, "angelegt", None)
        suche.reindex_vorgang(conn, vid)
    return detail(conn, vid, heute)


def anlegen_mit_dateien(conn, d: dict, dateien, wer="App", heute: date | None = None) -> dict:
    """Ticket und Anhänge in einem Schritt (A-094). `dateien`: Liste von (fileobj, dateiname).
    Erst prüfen, dann Dateien speichern, dann Ticket + Eintrag + Verknüpfung in einer Transaktion;
    scheitert ein Schritt, werden neu gespeicherte Dateien wieder entfernt (kein Rest ohne Ticket)."""
    from . import dokumente
    _anlegen_pruefen(conn, d)
    neu, ids = [], []
    try:
        for fo, name in dateien:
            dok = dokumente.speichern(conn, fo, name, None, None, wer)
            ids.append(dok["id"])
            if not dok.get("duplikat"):
                neu.append(dok["id"])
        return anlegen(conn, d, wer=wer, heute=heute, dokument_ids=ids)
    except BaseException:
        for did in neu:
            try:
                dokumente.loeschen(conn, did, "Abbruch beim Anlegen des Tickets", wer)
            except Exception:                                  # noqa: BLE001 — Aufräumen darf den Fehler nicht überdecken
                pass
        raise


def aendern(conn, vid, felder: dict, wer="App", grund=None, heute: date | None = None) -> dict:
    alt = holen(conn, vid)
    unbekannt = [k for k in felder if k not in AENDERBAR and k not in ("tags", "grund")]
    if unbekannt:
        raise Fehler(f"Feld {unbekannt[0]!r} ist nicht änderbar")
    neu = _pruefen(conn, {k: v for k, v in felder.items() if k in AENDERBAR})
    vorher = {k: alt[k] for k in neu if alt[k] != neu[k]}
    neu = {k: neu[k] for k in vorher}
    tags = normalisiere_tags(felder["tags"]) if "tags" in felder else None
    alte_tags = [r["tag"] for r in conn.execute("SELECT tag FROM vorgang_tag WHERE vorgang_id=? ORDER BY tag", (vid,))]
    tags_geaendert = tags is not None and sorted(tags) != alte_tags
    if tags_geaendert:
        vorher["tags"] = alte_tags
    if not vorher:
        return detail(conn, vid, heute)
    with tx(conn):
        if neu:
            conn.execute(f"UPDATE vorgang SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), vid))
        if tags_geaendert:
            _tags_setzen(conn, vid, tags)
        conn.execute("UPDATE vorgang SET geaendert=? WHERE id=?", (_jetzt(), vid))
        log_aenderung(conn, "vorgang", vid, wer, "Status geändert" if "status" in neu else "geändert",
                      grund or felder.get("grund"), vorher)
        suche.reindex_vorgang(conn, vid)
    return detail(conn, vid, heute)


# ------------------------------------------------------------------ Einträge
def eintrag_anlegen(conn, vid, d: dict, wer="App", heute: date | None = None, jetzt: datetime | None = None) -> dict:
    from . import wertelisten
    holen(conn, vid)
    jetzt = jetzt or config.jetzt()
    art = d.get("art") or "Notiz"
    art_id = wertelisten.id_aus_text(conn, "eintrag_art", art)
    richtung = d.get("richtung") or None
    if richtung and richtung not in RICHTUNGEN:
        raise Fehler(f"richtung: {RICHTUNGEN}")
    text = (d.get("text") or "").strip()
    dok_ids = [int(x) for x in (d.get("dokument_ids") or [])]
    if not text and not dok_ids:
        raise Fehler("text oder Anhang fehlt")
    datum = _iso(d.get("datum"), "datum") or (heute or config.heute()).isoformat()
    zeit = (d.get("zeit") or jetzt.strftime("%H:%M"))[:5]
    for did in dok_ids:
        if not conn.execute("SELECT 1 FROM dokument WHERE id=?", (did,)).fetchone():
            raise Fehler("Dokument nicht gefunden")
    with tx(conn):
        cur = conn.execute("INSERT INTO eintrag(vorgang_id,datum,zeit,art_id,richtung,text,erstellt) VALUES (?,?,?,?,?,?,?)",
                           (vid, datum, zeit, art_id, richtung, text, _jetzt()))
        eid = cur.lastrowid
        for did in dok_ids:
            conn.execute("INSERT OR IGNORE INTO eintrag_anhang(eintrag_id,dokument_id) VALUES (?,?)", (eid, did))
        conn.execute("UPDATE vorgang SET geaendert=? WHERE id=?", (_jetzt(), vid))
        log_aenderung(conn, "eintrag", eid, wer, "angelegt", None)
        suche.reindex_vorgang(conn, vid)
    return eintrag_holen(conn, eid)


def eintrag_holen(conn, eid) -> dict:
    r = conn.execute(EINTRAG_SEL + " WHERE e.id=?", (eid,)).fetchone()
    if not r:
        raise Fehler("Eintrag nicht gefunden")
    d = dict(r)
    d["anhaenge"] = [dict(a) for a in conn.execute(
        "SELECT d.id, d.titel, d.dateiname, d.mime, d.groesse FROM eintrag_anhang ea "
        "JOIN dokument d ON d.id=ea.dokument_id WHERE ea.eintrag_id=? ORDER BY d.id", (eid,))]
    return d


def eintrag_aendern(conn, eid, felder: dict, wer="App") -> dict:
    from . import wertelisten
    alt = eintrag_holen(conn, eid)
    neu = {}
    for k in ("datum", "zeit", "art", "richtung", "text"):
        if k not in felder:
            continue
        v = felder[k]
        if k == "datum":
            v = _iso(v, "datum", pflicht=True)
        if k == "art":
            neu["art_id"] = wertelisten.id_aus_text(conn, "eintrag_art", v)
            continue
        if k == "richtung":
            v = v or None
            if v and v not in RICHTUNGEN:
                raise Fehler(f"richtung: {RICHTUNGEN}")
        if k == "text":
            v = (v or "").strip()
            if not v and not alt["anhaenge"]:
                raise Fehler("text oder Anhang fehlt")
        neu[k] = v
    vorher = {}
    for kk, v in neu.items():
        if alt[kk] != v:
            vorher["art" if kk == "art_id" else kk] = alt[kk]
    neu = {kk: v for kk, v in neu.items() if alt[kk] != v}
    if not neu:
        return alt
    with tx(conn):
        conn.execute(f"UPDATE eintrag SET {', '.join(k + '=?' for k in neu)} WHERE id=?", (*neu.values(), eid))
        conn.execute("UPDATE vorgang SET geaendert=? WHERE id=?", (_jetzt(), alt["vorgang_id"]))
        log_aenderung(conn, "eintrag", eid, wer, "geändert", felder.get("grund"), vorher)
        suche.reindex_vorgang(conn, alt["vorgang_id"])
    return eintrag_holen(conn, eid)


def anhang_zuordnen(conn, eid, dokument_id, wer="App"):
    eintrag_holen(conn, eid)
    if not conn.execute("SELECT 1 FROM dokument WHERE id=?", (dokument_id,)).fetchone():
        raise Fehler("Dokument nicht gefunden")
    with tx(conn):
        conn.execute("INSERT OR IGNORE INTO eintrag_anhang(eintrag_id,dokument_id) VALUES (?,?)", (eid, dokument_id))
        log_aenderung(conn, "eintrag", eid, wer, "Anhang", str(dokument_id))
    return eintrag_holen(conn, eid)


# ------------------------------------------------------------------ Anzeige
def _frist_status(frist, status, heute: date):
    if not frist or status not in OFFEN:
        return None
    tage = (date.fromisoformat(frist) - heute).days
    if tage < 0:
        return "überfällig"
    return "bald fällig" if tage <= BALD_TAGE else "offen"


def _zeile(conn, r, heute: date) -> dict:
    d = dict(r)
    d["tags"] = [t["tag"] for t in conn.execute("SELECT tag FROM vorgang_tag WHERE vorgang_id=? ORDER BY tag", (r["id"],))]
    d["frist_status"] = _frist_status(r["frist"], r["status"], heute)
    d["frist_tage"] = (date.fromisoformat(r["frist"]) - heute).days if r["frist"] else None
    return d


def detail(conn, vid, heute: date | None = None) -> dict:
    heute = heute or config.heute()
    r = conn.execute(VORGANG_SEL + " WHERE v.id=?", (vid,)).fetchone()
    if not r:
        raise Fehler("Ticket nicht gefunden")
    d = _zeile(conn, r, heute)
    d["eintraege"] = [eintrag_holen(conn, e["id"]) for e in conn.execute(
        "SELECT id FROM eintrag WHERE vorgang_id=? ORDER BY datum DESC, zeit DESC, id DESC", (vid,))]   # L-08: neueste oben
    d["verlauf"] = [dict(a) for a in conn.execute(
        "SELECT zeit, wer, aktion, grund, vorher_json FROM aenderung WHERE tabelle='vorgang' AND datensatz_id=? "
        "ORDER BY id DESC", (vid,))]
    d["dokumente"] = [dict(x) for x in conn.execute(
        "SELECT id, titel, dateiname, mime FROM dokument WHERE zuordnung_typ='vorgang' AND zuordnung_id=? "
        "AND ausgeblendet=0 ORDER BY id", (vid,))]
    return d


def liste(conn, status=None, kategorie=None, kontakt_id=None, tag=None, q=None, offen=None,
          heute: date | None = None, limit=500, offset=0, mit_gesamt=False) -> list[dict] | dict:
    heute = heute or config.heute()
    w, p = [], []
    if status:
        w.append("v.status=?"); p.append(status)
    if offen is True:
        w.append(f"v.status IN ({','.join('?' * len(OFFEN))})"); p.extend(OFFEN)
    elif offen is False:
        w.append(f"v.status NOT IN ({','.join('?' * len(OFFEN))})"); p.extend(OFFEN)
    if kategorie:
        w.append("wk.text=?"); p.append(kategorie)      # 0.13.3: v.kategorie gibt es seit 0.11 nicht mehr (kategorie_id → werteliste)
    if kontakt_id == 0:
        w.append("v.kontakt_id IS NULL")
    elif kontakt_id:
        w.append("v.kontakt_id=?"); p.append(kontakt_id)
    if tag:
        w.append("EXISTS (SELECT 1 FROM vorgang_tag t WHERE t.vorgang_id=v.id AND t.tag=?)"); p.append(tag.strip().lower())
    if q and q.strip():
        treffer = {t["vorgang_id"] if t["typ"] == "eintrag" else t["id"]
                   for t in suche.suchen(conn, q, limit=None, typen=("vorgang", "eintrag"))}
        treffer.discard(None)
        if not treffer:
            return {"daten": [], "gesamt": 0} if mit_gesamt else []
        w.append(f"v.id IN ({','.join('?' * len(treffer))})"); p.extend(sorted(treffer))
    from_sql = ("FROM vorgang v LEFT JOIN kontakt k ON k.id=v.kontakt_id "
                "LEFT JOIN werteliste wk ON wk.id=v.kategorie_id" + (" WHERE " + " AND ".join(w) if w else ""))
    gesamt = conn.execute("SELECT COUNT(*) " + from_sql, p).fetchone()[0] if mit_gesamt else None
    sql = ("SELECT v.*, k.name AS kontakt, wk.text AS kategorie " + from_sql
           + " ORDER BY CASE WHEN v.status IN ('erledigt','geschlossen') THEN 1 ELSE 0 END, "
             "COALESCE(v.frist,'9999-12-31'), v.id DESC LIMIT ? OFFSET ?")
    daten = [_zeile(conn, r, heute) for r in conn.execute(sql, (*p, limit, offset))]
    return {"daten": daten, "gesamt": gesamt} if mit_gesamt else daten


def tags_alle(conn) -> list[dict]:
    return [{"tag": r["tag"], "anzahl": r["n"]} for r in conn.execute(
        "SELECT tag, COUNT(*) AS n FROM vorgang_tag GROUP BY tag ORDER BY n DESC, tag")]


def fristen(conn, heute: date | None = None) -> dict:
    """Startseite: offene Vorgänge nach Frist (überfällig / bald fällig ≤ 7 Tage / später / ohne Frist)."""
    heute = heute or config.heute()
    offene = liste(conn, offen=True, heute=heute)
    out = {"ueberfaellig": [], "bald": [], "spaeter": [], "ohne_frist": [], "offen_gesamt": len(offene)}
    for v in offene:
        key = {"überfällig": "ueberfaellig", "bald fällig": "bald", "offen": "spaeter"}.get(v["frist_status"], "ohne_frist")
        out[key].append(v)
    return out
