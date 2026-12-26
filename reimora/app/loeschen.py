"""Löschen mit Schranke (KONZEPT „Fixpaket Usability“, Sören 23.12.2026): alles ist löschbar.

Grund ist Pflicht und landet je gelöschter Zeile in `aenderung` (mit `vorher_json`). Was zum
Datensatz gehört, wird kaskadiert mitgelöscht; Verweise auf lebende Datensätze werden gelöst
(NULL) und im Verlauf vermerkt. Die Vorschau (`vorschau`) liefert die Kaskadenliste für den
Bestätigungsdialog, ohne zu ändern.
"""
from collections import Counter

from . import suche
from .core import Fehler
from .db import log_aenderung, tx

TABELLEN = {
    "kontakt": "Kontakt", "objekt": "Objekt", "mietverhaeltnis": "Mietverhältnis",
    "mietverhaeltnis_person": "Person", "mietanpassung": "Mietanpassung", "sollstellung": "Sollstellung",
    "vorgang": "Ticket", "eintrag": "Eintrag", "zahlung": "Buchung", "zuordnung": "Zuordnung",
    "zaehler": "Zähler", "zaehlerstand": "Zählerstand", "vertrag": "Vertrag", "ereignis": "Ereignis",
    "vorgang_tag": "Ticket-Tag", "eintrag_anhang": "Anhangsverknüpfung",
    "weg": "WEG", "weg_einheit": "WEG-Einheit", "weg_sollstellung": "WEG-Sollstellung",
    "darlehen": "Darlehen", "darlehen_sollstellung": "Darlehen-Sollstellung",
}
_MEHRZAHL = {
    "kontakt": "Kontakte", "objekt": "Objekte", "mietverhaeltnis": "Mietverhältnisse",
    "mietverhaeltnis_person": "Personen", "mietanpassung": "Mietanpassungen", "sollstellung": "Sollstellungen",
    "vorgang": "Tickets", "eintrag": "Einträge", "zahlung": "Buchungen", "zuordnung": "Zuordnungen",
    "zaehler": "Zähler", "zaehlerstand": "Zählerstände", "vertrag": "Verträge", "ereignis": "Ereignisse",
    "vorgang_tag": "Ticket-Tags", "eintrag_anhang": "Anhangsverknüpfungen",
    "weg": "WEGs", "weg_einheit": "WEG-Einheiten", "weg_sollstellung": "WEG-Sollstellungen",
    "darlehen": "Darlehen", "darlehen_sollstellung": "Darlehen-Sollstellungen",
}
LOESBAR = ("kontakt", "objekt", "mietverhaeltnis", "mietanpassung", "sollstellung", "vorgang", "eintrag",
           "zahlung", "zaehler", "zaehlerstand", "vertrag", "ereignis", "weg", "weg_einheit", "darlehen")
# Reihenfolge der DELETE-Anweisungen: Kind vor Elter (Foreign Keys in SQLite sind sofort gültig)
_REIHENFOLGE = ("zuordnung", "eintrag_anhang", "vorgang_tag", "eintrag", "zaehlerstand", "mietverhaeltnis_person",
                "sollstellung", "mietanpassung", "zahlung", "ereignis", "vertrag", "zaehler", "vorgang",
                "weg_sollstellung", "weg_einheit", "darlehen_sollstellung", "darlehen",
                "mietverhaeltnis", "kontakt", "objekt", "weg")


def _ids(conn, sql, par=()):
    return [r[0] for r in conn.execute(sql, par).fetchall()]


def _add(plan, tab, ids):
    lst = plan.setdefault(tab, [])
    for i in ids:
        if i not in lst:
            lst.append(i)


def _storno_closure(conn, zids):
    """Storno-Paare: wer storniert wurde oder eine Gegenbuchung hat, geht mit."""
    out, offen = [], list(zids)
    while offen:
        zid = offen.pop()
        if zid in out:
            continue
        r = conn.execute("SELECT storno_von_id, storniert_durch_id FROM zahlung WHERE id=?", (zid,)).fetchone()
        if not r:
            continue
        out.append(zid)
        for x in (r["storno_von_id"], r["storniert_durch_id"]):
            if x and x not in out:
                offen.append(x)
    return out


def _plan_tabelle(conn, tab, rid, plan):
    if tab not in LOESBAR:
        raise Fehler(f"Tabelle {tab!r} lässt sich nicht direkt löschen")
    if conn.execute(f"SELECT 1 FROM {tab} WHERE id=?", (rid,)).fetchone() is None:
        raise Fehler(f"{TABELLEN[tab]} nicht gefunden")
    if tab == "mietverhaeltnis":
        _add(plan, "mietverhaeltnis", [rid])
        _add(plan, "mietverhaeltnis_person", _ids(conn, "SELECT id FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=?", (rid,)))
        _add(plan, "mietanpassung", _ids(conn, "SELECT id FROM mietanpassung WHERE mietverhaeltnis_id=?", (rid,)))
        _add(plan, "sollstellung", _ids(conn, "SELECT id FROM sollstellung WHERE mietverhaeltnis_id=?", (rid,)))
        _add(plan, "zaehlerstand", _ids(conn, "SELECT id FROM zaehlerstand WHERE mietverhaeltnis_id=?", (rid,)))
        _add(plan, "ereignis", _ids(conn, "SELECT id FROM ereignis WHERE mietverhaeltnis_id=?", (rid,)))
        _add(plan, "zuordnung", _ids(conn, "SELECT id FROM zuordnung WHERE sollstellung_id IN "
                                                   "(SELECT id FROM sollstellung WHERE mietverhaeltnis_id=?)", (rid,)))
        zids = _storno_closure(conn, _ids(conn, "SELECT id FROM zahlung WHERE mietverhaeltnis_id=?", (rid,)))
        _add(plan, "zahlung", zids)
        if zids:
            q = ",".join("?" * len(zids))
            _add(plan, "zuordnung", _ids(conn, f"SELECT id FROM zuordnung WHERE zahlung_id IN ({q})", zids))
    elif tab == "objekt":
        _add(plan, "objekt", [rid])
        for mid in _ids(conn, "SELECT id FROM mietverhaeltnis WHERE objekt_id=? ORDER BY id", (rid,)):
            _plan_tabelle(conn, "mietverhaeltnis", mid, plan)
        for zid in _ids(conn, "SELECT id FROM zaehler WHERE objekt_id=? ORDER BY id", (rid,)):
            _plan_tabelle(conn, "zaehler", zid, plan)
        for did in _ids(conn, "SELECT id FROM darlehen WHERE objekt_id=? ORDER BY id", (rid,)):
            _plan_tabelle(conn, "darlehen", did, plan)
        _add(plan, "vertrag", _ids(conn, "SELECT id FROM vertrag WHERE objekt_id=? ORDER BY id", (rid,)))
        _add(plan, "ereignis", _ids(conn, "SELECT id FROM ereignis WHERE objekt_id=? ORDER BY id", (rid,)))
    elif tab == "kontakt":
        _add(plan, "kontakt", [rid])
        mvs = _ids(conn, "SELECT id FROM mietverhaeltnis WHERE mieter_kontakt_id=? "
                         "OR EXISTS (SELECT 1 FROM mietverhaeltnis_person p WHERE p.mietverhaeltnis_id=mietverhaeltnis.id "
                         "AND p.rolle='Mieter' AND p.kontakt_id=?) ORDER BY id", (rid, rid))
        for mid in mvs:
            _plan_tabelle(conn, "mietverhaeltnis", mid, plan)
    elif tab == "vorgang":
        _add(plan, "vorgang", [rid])
        eids = _ids(conn, "SELECT id FROM eintrag WHERE vorgang_id=? ORDER BY id", (rid,))
        _add(plan, "eintrag", eids)
        _add(plan, "vorgang_tag", _ids(conn, "SELECT vorgang_id FROM vorgang_tag WHERE vorgang_id=?", (rid,)))
        _add(plan, "eintrag_anhang", _ids(conn, "SELECT eintrag_id FROM eintrag_anhang WHERE eintrag_id IN "
                                                "(SELECT id FROM eintrag WHERE vorgang_id=?)", (rid,)))
    elif tab == "eintrag":
        _add(plan, "eintrag", [rid])
        _add(plan, "eintrag_anhang", _ids(conn, "SELECT eintrag_id FROM eintrag_anhang WHERE eintrag_id=?", (rid,)))
    elif tab == "zahlung":
        _add(plan, "zahlung", _storno_closure(conn, [rid]))
        zids = plan["zahlung"]
        q = ",".join("?" * len(zids))
        _add(plan, "zuordnung", _ids(conn, f"SELECT id FROM zuordnung WHERE zahlung_id IN ({q})", zids))
    elif tab == "sollstellung":
        _add(plan, "sollstellung", [rid])
        _add(plan, "zuordnung", _ids(conn, "SELECT id FROM zuordnung WHERE sollstellung_id=?", (rid,)))
    elif tab == "zaehler":
        _add(plan, "zaehler", [rid])
        _add(plan, "zaehlerstand", _ids(conn, "SELECT id FROM zaehlerstand WHERE zaehler_id=? ORDER BY id", (rid,)))
    elif tab == "weg":
        _add(plan, "weg", [rid])
        eids = _ids(conn, "SELECT id FROM weg_einheit WHERE weg_id=? ORDER BY sortierung, id", (rid,))
        _add(plan, "weg_einheit", eids)
        if eids:
            q = ",".join("?" * len(eids))
            _add(plan, "weg_sollstellung", _ids(conn, f"SELECT id FROM weg_sollstellung WHERE weg_einheit_id IN ({q})", eids))
        _add(plan, "ereignis", _ids(conn, "SELECT id FROM ereignis WHERE weg_id=?", (rid,)))
    elif tab == "weg_einheit":
        _add(plan, "weg_einheit", [rid])
        _add(plan, "weg_sollstellung", _ids(conn, "SELECT id FROM weg_sollstellung WHERE weg_einheit_id=?", (rid,)))
    elif tab == "darlehen":
        _add(plan, "darlehen", [rid])
        _add(plan, "darlehen_sollstellung", _ids(conn, "SELECT id FROM darlehen_sollstellung WHERE darlehen_id=?", (rid,)))
    else:
        _add(plan, tab, [rid])
    return plan


def plan(conn, tab, rid) -> dict:
    return _plan_tabelle(conn, tab, rid, {})


def vorschau(conn, tab, rid) -> dict:
    """Was würde mitgelöscht? Für den Bestätigungsdialog (ändert nichts)."""
    p = plan(conn, tab, rid)
    kaskade = []
    for t, ids in p.items():
        if t == tab and ids == [rid]:
            continue
        if t in ("vorgang_tag", "eintrag_anhang") and ids:
            spalte = "vorgang_id" if t == "vorgang_tag" else "eintrag_id"
            n = conn.execute(f"SELECT COUNT(*) FROM {t} WHERE {spalte} IN ({','.join('?' * len(ids))})", ids).fetchone()[0]
        else:
            n = len(ids)
        kaskade.append({"tabelle": t, "label": TABELLEN.get(t, t), "label_plural": _MEHRZAHL.get(t, t), "anzahl": n,
                        "ids": ids[:50]})
    kaskade.sort(key=lambda x: -x["anzahl"])
    return {"tabelle": tab, "id": rid, "kaskade": kaskade}


def loeschen(conn, tab, rid, grund, wer="App") -> dict:
    """0.13.1 (Q-4): Begründung optional — MCP verlangt sie weiter über das Werkzeug-Schema."""
    if tab not in LOESBAR:
        raise Fehler(f"Tabelle {tab!r} lässt sich nicht direkt löschen")
    grund = (grund or "").strip()
    p = plan(conn, tab, rid)
    # Vorfahren-Label für den Verlauf der kaskadierten Zeilen (z. B. „(mit Ticket 2 gelöscht)")
    kaskade_grund = f"{grund} (mit {TABELLEN.get(tab, tab)} {rid} gelöscht)"
    counts = Counter()
    with tx(conn):
        # Verweise auf gelöschte Datensätze zuerst lösen (NULL) — auch in Zeilen, die danach
        # selbst dran sind; sonst blockieren die Foreign Keys das DELETE.
        def _loesen(zieltabelle, spalte, quelle, ids):
            if not ids:
                return
            q = ",".join("?" * len(ids))
            rows = [dict(r) for r in conn.execute(f"SELECT * FROM {zieltabelle} WHERE {spalte} IN ({q})", list(ids))]
            if not rows:
                return
            conn.execute(f"UPDATE {zieltabelle} SET {spalte}=NULL WHERE {spalte} IN ({q})", list(ids))
            for r in rows:
                log_aenderung(conn, zieltabelle, r["id"], wer, "verweis_geloest", grund,
                              {spalte: r[spalte], "von": quelle})

        def _loesen_dok(typ, ids):
            if not ids:
                return
            q = ",".join("?" * len(ids))
            rows = [dict(r) for r in conn.execute(
                f"SELECT id, zuordnung_typ, zuordnung_id FROM dokument WHERE zuordnung_typ=? AND zuordnung_id IN ({q})",
                [typ, *ids])]
            if not rows:
                return
            conn.execute(f"UPDATE dokument SET zuordnung_typ=NULL, zuordnung_id=NULL WHERE zuordnung_typ=? "
                         f"AND zuordnung_id IN ({q})", [typ, *ids])
            for r in rows:
                log_aenderung(conn, "dokument", r["id"], wer, "verweis_geloest", grund,
                              {"zuordnung_typ": r["zuordnung_typ"], "zuordnung_id": r["zuordnung_id"], "von": typ})

        _loesen("ereignis", "zahlung_id", "zahlung", p.get("zahlung") or [])
        _loesen("ereignis", "mietanpassung_id", "mietanpassung", p.get("mietanpassung") or [])
        _loesen("vorgang", "kontakt_id", "kontakt", p.get("kontakt") or [])
        _loesen("vorgang", "objekt_id", "objekt", p.get("objekt") or [])
        _loesen("vertrag", "partner_kontakt_id", "kontakt", p.get("kontakt") or [])
        _loesen("mietverhaeltnis_person", "kontakt_id", "kontakt", p.get("kontakt") or [])
        _loesen("zahlung", "vorgang_id", "vorgang", p.get("vorgang") or [])
        _loesen("weg", "verwaltung_kontakt_id", "kontakt", p.get("kontakt") or [])
        _loesen("darlehen", "bank_kontakt_id", "kontakt", p.get("kontakt") or [])
        for typ in ("vorgang", "objekt", "zahlung", "mietverhaeltnis", "vertrag"):
            _loesen_dok(typ, p.get(typ) or [])

        for t in _REIHENFOLGE:
            ids = p.get(t)
            if not ids:
                continue
            if t == "vorgang_tag":
                rows = [dict(r) for r in conn.execute("SELECT * FROM vorgang_tag WHERE vorgang_id IN (%s)"
                                                      % ",".join("?" * len(ids)), ids)]
                for row in rows:
                    log_aenderung(conn, "vorgang_tag", row["vorgang_id"], wer, "gelöscht", kaskade_grund, row)
                conn.execute("DELETE FROM vorgang_tag WHERE vorgang_id IN (%s)" % ",".join("?" * len(ids)), ids)
                counts[t] += len(rows)
                continue
            if t == "eintrag_anhang":
                rows = [dict(r) for r in conn.execute("SELECT * FROM eintrag_anhang WHERE eintrag_id IN (%s)"
                                                      % ",".join("?" * len(ids)), ids)]
                for row in rows:
                    log_aenderung(conn, "eintrag_anhang", row["eintrag_id"], wer, "gelöscht", kaskade_grund, row)
                conn.execute("DELETE FROM eintrag_anhang WHERE eintrag_id IN (%s)" % ",".join("?" * len(ids)), ids)
                counts[t] += len(rows)
                continue
            q = ",".join("?" * len(ids))
            rows = [dict(r) for r in conn.execute(f"SELECT * FROM {t} WHERE id IN ({q})", ids)]
            for row in rows:
                aenderung_grund = grund if (t == tab and row["id"] == rid) else kaskade_grund
                log_aenderung(conn, t, row["id"], wer, "gelöscht", aenderung_grund, row)
            cur = conn.execute(f"DELETE FROM {t} WHERE id IN ({q})", ids)
            counts[t] += cur.rowcount
        suche.rebuild(conn)
    return {"ok": True, "id": rid, "geloescht": dict(counts)}
