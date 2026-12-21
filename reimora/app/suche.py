"""FTS5-Suche über Zahlungstext und Dokument-Titel/Kategorie (Index per Python gepflegt)."""
import re


def _del(conn, typ, ref):
    conn.execute("DELETE FROM suche WHERE typ=? AND ref=?", (typ, str(ref)))


def reindex_zahlung(conn, zid):
    _del(conn, "zahlung", zid)
    r = conn.execute("SELECT * FROM zahlung WHERE id=?", (zid,)).fetchone()
    if not r or r["status"] != "aktiv":
        return
    text = " ".join(str(x) for x in (r["empfaenger"], r["notiz"], r["rechnungsnr"], r["quelle"], r["kategorie"]) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('zahlung',?,?,?)",
                 (str(zid), r["verwendung"], text))


def reindex_dokument(conn, did):
    _del(conn, "dokument", did)
    r = conn.execute("SELECT * FROM dokument WHERE id=?", (did,)).fetchone()
    if not r or r["ausgeblendet"]:
        return
    from . import fakten            # Volltext (PDF-Textebene) lokal in den Index, kein Modell
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('dokument',?,?,?)",
                 (str(did), r["titel"], f'{r["kategorie"]} {r["dateiname"]} {fakten.fts_text(r)}'.strip()))


def rebuild(conn):
    conn.execute("DELETE FROM suche")
    for r in conn.execute("SELECT id FROM zahlung WHERE status='aktiv'").fetchall():
        reindex_zahlung(conn, r["id"])
    for r in conn.execute("SELECT id FROM dokument WHERE ausgeblendet=0").fetchall():
        reindex_dokument(conn, r["id"])
    for r in conn.execute("SELECT id FROM vorgang").fetchall():
        reindex_vorgang(conn, r["id"])


def suchen(conn, q: str, limit: int | None = 50, offset: int = 0, mit_gesamt: bool = False):
    tokens = re.findall(r"\w+", q or "", re.UNICODE)
    if not tokens:
        return {"daten": [], "gesamt": 0} if mit_gesamt else []
    match = " ".join('"' + t.replace('"', "") + '"*' for t in tokens)
    from_sql = "FROM suche WHERE suche MATCH ?"
    gesamt = conn.execute("SELECT COUNT(*) " + from_sql, (match,)).fetchone()[0] if mit_gesamt else None
    rows = conn.execute(
        "SELECT typ, ref, titel, snippet(suche, 3, '[', ']', '…', 12) AS auszug "
        + from_sql + " ORDER BY rank, typ, ref LIMIT ? OFFSET ?",
        (match, -1 if limit is None else limit, offset)).fetchall()
    out = []
    for r in rows:
        d = {"typ": r["typ"], "id": int(r["ref"]), "titel": r["titel"], "auszug": r["auszug"]}
        if r["typ"] == "eintrag":      # Treffer im Verlauf → Link auf den Vorgang
            e = conn.execute("SELECT vorgang_id FROM eintrag WHERE id=?", (d["id"],)).fetchone()
            d["vorgang_id"] = e["vorgang_id"] if e else None
        out.append(d)
    return {"daten": out, "gesamt": gesamt} if mit_gesamt else out


def reindex_vorgang(conn, vid):
    """Vorgang (Titel, Beschreibung, Kategorie, Tags, Kontakt) und alle seine Einträge neu indexieren."""
    _del(conn, "vorgang", vid)
    for e in conn.execute("SELECT id FROM eintrag WHERE vorgang_id=?", (vid,)).fetchall():
        _del(conn, "eintrag", e["id"])
    v = conn.execute("SELECT v.*, k.name AS kontakt FROM vorgang v LEFT JOIN kontakt k ON k.id=v.kontakt_id "
                     "WHERE v.id=?", (vid,)).fetchone()
    if not v:
        return
    tags = " ".join(r["tag"] for r in conn.execute("SELECT tag FROM vorgang_tag WHERE vorgang_id=?", (vid,)))
    text = " ".join(str(x) for x in (v["nummer"], v["beschreibung"], v["kategorie"], v["kontakt"], tags) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('vorgang',?,?,?)", (str(vid), v["titel"], text))
    for e in conn.execute("SELECT id, text, art FROM eintrag WHERE vorgang_id=?", (vid,)).fetchall():
        conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('eintrag',?,?,?)",
                     (str(e["id"]), f'{v["nummer"] or ""} {v["titel"]}'.strip(), f'{e["art"] or ""} {e["text"] or ""}'))
