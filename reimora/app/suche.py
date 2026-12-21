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
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('dokument',?,?,?)",
                 (str(did), r["titel"], f'{r["kategorie"]} {r["dateiname"]}'))


def rebuild(conn):
    conn.execute("DELETE FROM suche")
    for r in conn.execute("SELECT id FROM zahlung WHERE status='aktiv'").fetchall():
        reindex_zahlung(conn, r["id"])
    for r in conn.execute("SELECT id FROM dokument WHERE ausgeblendet=0").fetchall():
        reindex_dokument(conn, r["id"])


def suchen(conn, q: str, limit: int = 50):
    tokens = re.findall(r"\w+", q or "", re.UNICODE)
    if not tokens:
        return []
    match = " ".join('"' + t.replace('"', "") + '"*' for t in tokens)
    rows = conn.execute(
        "SELECT typ, ref, titel, snippet(suche, 3, '[', ']', '…', 12) AS auszug "
        "FROM suche WHERE suche MATCH ? ORDER BY rank LIMIT ?", (match, limit)).fetchall()
    return [{"typ": r["typ"], "id": int(r["ref"]), "titel": r["titel"], "auszug": r["auszug"]} for r in rows]
