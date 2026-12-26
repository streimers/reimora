"""FTS5-Suche über Buchungen, Tickets (Vorgänge) und Einträge, Kontakte, Objekte und Mietverhältnisse
(Index per Python gepflegt, nie per Trigger)."""
import re


def _del(conn, typ, ref):
    conn.execute("DELETE FROM suche WHERE typ=? AND ref=?", (typ, str(ref)))


def _hat_werteliste(conn) -> bool:
    """Erst ab Migration 012 (0.11.0): Die Reindex- Funktionen laufen auch innerhalb älterer
    Migrationen (rebuild in _nach_005/_nach_006), bevor werteliste existiert — dann alte Textspalten."""
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='werteliste'").fetchone())


def reindex_zahlung(conn, zid):
    _del(conn, "zahlung", zid)
    r = conn.execute(("SELECT z.*, w.text AS kategorie FROM zahlung z "
                      "JOIN werteliste w ON w.id=z.kategorie_id" if _hat_werteliste(conn) else
                      "SELECT z.*, z.kategorie FROM zahlung z") + " WHERE z.id=?", (zid,)).fetchone()
    if not r or r["status"] != "aktiv":
        return
    text = " ".join(str(x) for x in (r["empfaenger"], r["notiz"], r["rechnungsnr"], r["quelle"], r["kategorie"]) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('zahlung',?,?,?)",
                 (str(zid), r["verwendung"], text))


def reindex_kontakt(conn, kid):
    _del(conn, "kontakt", kid)
    k = conn.execute(("SELECT k.*, w.text AS rolle FROM kontakt k "
                      "JOIN werteliste w ON w.id=k.rolle_id" if _hat_werteliste(conn) else
                      "SELECT k.*, k.rolle FROM kontakt k") + " WHERE k.id=?", (kid,)).fetchone()
    if not k or k["ausgeblendet"]:
        return
    text = " ".join(str(x) for x in (k["rolle"], k["email"], k["telefon"], k["adresse"], k["notiz"]) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('kontakt',?,?,?)",
                 (str(kid), k["name"], text))


def reindex_objekt(conn, oid):
    _del(conn, "objekt", oid)
    o = conn.execute("SELECT * FROM objekt WHERE id=?", (oid,)).fetchone()
    if not o:
        return
    text = " ".join(str(x) for x in (o["einheit"], o["adresse"], o["stellplatz"], o["keller"], o["notiz"]) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('objekt',?,?,?)", (str(oid), o["bezeichnung"], text))


def reindex_mv(conn, mid):
    """Mietverhältnis: Titel = Mieter · Objekt; Text = alle Personen, Adresse, Zeitraum, Notiz."""
    _del(conn, "mietverhaeltnis", mid)
    m = conn.execute("SELECT m.*, o.bezeichnung AS objekt, o.adresse AS adresse FROM mietverhaeltnis m "
                     "JOIN objekt o ON o.id=m.objekt_id WHERE m.id=?", (mid,)).fetchone()
    if not m:
        return
    ps = conn.execute("SELECT name, rolle, verhaeltnis FROM mietverhaeltnis_person WHERE mietverhaeltnis_id=? "
                      "ORDER BY sortierung, id", (mid,)).fetchall()
    mieter = ", ".join(p["name"] for p in ps if p["rolle"] == "Mieter")
    rest = " ".join(f'{p["name"]} {p["verhaeltnis"] or ""}'.strip() for p in ps if p["rolle"] != "Mieter")
    text = " ".join(str(x) for x in (mieter, rest, m["objekt"], m["adresse"], m["beginn"], m["ende"], m["notiz"]) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('mietverhaeltnis',?,?,?)",
                 (str(mid), f"{mieter} · {m['objekt']}" if mieter else m["objekt"], text))


def reindex_ereignis(conn, eid):
    """Ereignis: Titel = Art (· Titel); Text = Titel, Notiz, Verweis, Jahr."""
    _del(conn, "ereignis", eid)
    e = conn.execute("SELECT * FROM ereignis WHERE id=?", (eid,)).fetchone()
    if not e:
        return
    titel = f'{e["art"]} · {e["titel"]}' if e["titel"] else e["art"]
    text = " ".join(str(x) for x in (e["titel"], e["notiz"], e["verweis"], e["jahr"]) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('ereignis',?,?,?)", (str(eid), titel, text))


def reindex_vertrag(conn, vid):
    """Vertrag: Titel = Bezeichnung; Text = Art, Partner-Name, Kündigungsfrist, Verweis, Notiz."""
    _del(conn, "vertrag", vid)
    v = conn.execute("SELECT v.*, k.name AS partner, wa.text AS art FROM vertrag v "
                     "LEFT JOIN kontakt k ON k.id=v.partner_kontakt_id "
                     "LEFT JOIN werteliste wa ON wa.id=v.art_id WHERE v.id=?", (vid,)).fetchone()
    if not v:
        return
    text = " ".join(str(x) for x in (v["art"], v["partner"], v["kuendigungsfrist"], v["verweis"], v["notiz"]) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('vertrag',?,?,?)", (str(vid), v["bezeichnung"], text))


def reindex_sollstellung(conn, sid):
    """0.13.1 (L-46/U-28): Soll-Zeilen durchsuchbar (Art · Periode); Treffer verlinkt auf das
    Mietverhältnis (Soll/Ist-Block). ausgeblendete Zeilen bleiben unsichtbar."""
    _del(conn, "sollstellung", sid)
    s = conn.execute("SELECT * FROM sollstellung WHERE id=?", (sid,)).fetchone()
    if not s or s["ausgeblendet"]:
        return
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('sollstellung',?,?,?)",
                 (str(sid), f"Soll {s['periode']} {s['art']}", f"{s['art']} {s['periode']}"))


def reindex_soll_mv(conn, mid):
    """Alle Soll-Zeilen eines Mietverhältnisses neu indexieren (nach Erzeugen/Ändern)."""
    for r in conn.execute("SELECT id FROM sollstellung WHERE mietverhaeltnis_id=?", (mid,)).fetchall():
        reindex_sollstellung(conn, r["id"])


def reindex_weg(conn, wid):
    """WEG: Titel = Bezeichnung; Text = Anschrift, Bankverbindung, Einheiten, Notiz (B4)."""
    _del(conn, "weg", wid)
    w = conn.execute("SELECT * FROM weg WHERE id=?", (wid,)).fetchone()
    if not w:
        return
    es = conn.execute("SELECT bezeichnung, nummer FROM weg_einheit WHERE weg_id=? ORDER BY sortierung, id", (wid,)).fetchall()
    text = " ".join(str(x) for x in (w["anschrift"], w["iban"], w["bic"], w["kontoinhaber"], w["notiz"],
                                     *[e["bezeichnung"] for e in es], *[e["nummer"] for e in es if e["nummer"]]) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('weg',?,?,?)", (str(wid), w["bezeichnung"], text))


def reindex_darlehen(conn, did):
    """0.14.0: Darlehen durchsuchbar („355K Kredit“ muss auffindbar sein). Titel = Bezeichnung;
    Text = Bank, Notiz, Darlehensbetrag, Rate (als Text)."""
    _del(conn, "darlehen", did)
    from .money import fmt_cent
    d = conn.execute("SELECT d.*, k.name AS bank FROM darlehen d "
                     "LEFT JOIN kontakt k ON k.id=d.bank_kontakt_id WHERE d.id=?", (did,)).fetchone()
    if not d:
        return
    text = " ".join(str(x) for x in (d["bank"], d["notiz"],
                                     fmt_cent(d["darlehensbetrag_cent"]), fmt_cent(d["rate_cent"])) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('darlehen',?,?,?)",
                 (str(did), d["bezeichnung"], text))


def reindex_umfeld_kontakt(conn, kid):
    """Nach Änderung eines Kontakts: Kontakt selbst, Mietverhältnisse mit diesem Kontakt, Tickets mit diesem Kontakt."""
    reindex_kontakt(conn, kid)
    for r in conn.execute("SELECT DISTINCT mietverhaeltnis_id AS m FROM mietverhaeltnis_person WHERE kontakt_id=?", (kid,)).fetchall():
        reindex_mv(conn, r["m"])
    for r in conn.execute("SELECT id FROM vorgang WHERE kontakt_id=?", (kid,)).fetchall():
        reindex_vorgang(conn, r["id"])
    for r in conn.execute("SELECT id FROM vertrag WHERE partner_kontakt_id=?", (kid,)).fetchall():
        reindex_vertrag(conn, r["id"])
    # 0.14.0 (Luna-Review Runde 1): Darlehen mit diesem Bankkontakt mit-indexieren
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='darlehen'").fetchone():
        for r in conn.execute("SELECT id FROM darlehen WHERE bank_kontakt_id=?", (kid,)).fetchall():
            reindex_darlehen(conn, r["id"])


def reindex_umfeld_objekt(conn, oid):
    reindex_objekt(conn, oid)
    for r in conn.execute("SELECT id FROM mietverhaeltnis WHERE objekt_id=?", (oid,)).fetchall():
        reindex_mv(conn, r["id"])


def rebuild(conn):
    conn.execute("DELETE FROM suche")
    for r in conn.execute("SELECT id FROM zahlung WHERE status='aktiv'").fetchall():
        reindex_zahlung(conn, r["id"])
    for r in conn.execute("SELECT id FROM vorgang").fetchall():
        reindex_vorgang(conn, r["id"])
    for r in conn.execute("SELECT id FROM kontakt WHERE ausgeblendet=0").fetchall():
        reindex_kontakt(conn, r["id"])
    for r in conn.execute("SELECT id FROM objekt").fetchall():
        reindex_objekt(conn, r["id"])
    for r in conn.execute("SELECT id FROM mietverhaeltnis").fetchall():
        reindex_mv(conn, r["id"])
    for tab, fn in (("ereignis", reindex_ereignis), ("vertrag", reindex_vertrag), ("weg", reindex_weg),
                    ("darlehen", reindex_darlehen)):
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tab,)).fetchone():   # Migration 5 läuft vor 6, weg ab 10
            for r in conn.execute(f"SELECT id FROM {tab}").fetchall():
                fn(conn, r["id"])
    # 0.13.1 (L-46/U-28): Soll-Zeilen und Verlaufs-Begründungen gehören in den Index
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sollstellung'").fetchone():
        for r in conn.execute("SELECT id FROM sollstellung WHERE ausgeblendet=0").fetchall():
            reindex_sollstellung(conn, r["id"])
    for r in conn.execute("SELECT tabelle, datensatz_id, aktion, grund FROM aenderung "
                          "WHERE grund IS NOT NULL AND TRIM(grund)<>''").fetchall():
        conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('aenderung',?,?,?)",
                     (f"{r['tabelle']}:{r['datensatz_id']}", r["aktion"], r["grund"]))


def sicherstellen(conn) -> bool:
    """Start-Prüfung: fehlen Kontakt-/Objekt-/Mietverhältnis-Treffer im Index (Stand vor 0.5.0), neu aufbauen."""
    soll = {"kontakt": "SELECT COUNT(*) FROM kontakt WHERE ausgeblendet=0", "objekt": "SELECT COUNT(*) FROM objekt",
            "mietverhaeltnis": "SELECT COUNT(*) FROM mietverhaeltnis",
            "ereignis": "SELECT COUNT(*) FROM ereignis", "vertrag": "SELECT COUNT(*) FROM vertrag",
            "weg": "SELECT COUNT(*) FROM weg", "darlehen": "SELECT COUNT(*) FROM darlehen"}
    for typ, sql in soll.items():
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (typ,)).fetchone():
            continue        # Migration läuft: Tabelle existiert (noch) nicht → nichts zu prüfen
        ist = conn.execute("SELECT COUNT(*) FROM suche WHERE typ=?", (typ,)).fetchone()[0]
        if ist != conn.execute(sql).fetchone()[0]:
            conn.execute("BEGIN IMMEDIATE")
            try:
                rebuild(conn)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
            return True
    return False


def suchen(conn, q: str, limit: int | None = 50, offset: int = 0, mit_gesamt: bool = False, typen: tuple | None = None):
    tokens = re.findall(r"\w+", q or "", re.UNICODE)
    if not tokens:
        return {"daten": [], "gesamt": 0} if mit_gesamt else []
    match = " ".join('"' + t.replace('"', "") + '"*' for t in tokens)
    from_sql = "FROM suche WHERE suche MATCH ?"
    par = [match]
    if typen:
        from_sql += f" AND typ IN ({','.join('?' * len(typen))})"
        par.extend(typen)
    gesamt = conn.execute("SELECT COUNT(*) " + from_sql, par).fetchone()[0] if mit_gesamt else None
    rows = conn.execute(
        "SELECT typ, ref, titel, snippet(suche, 3, '[', ']', '…', 12) AS auszug "
        + from_sql + " ORDER BY rank, typ, ref LIMIT ? OFFSET ?",
        (*par, -1 if limit is None else limit, offset)).fetchall()
    out = []
    for r in rows:
        d = {"typ": r["typ"], "id": int(r["ref"]) if r["ref"].isdigit() else None,
             "titel": r["titel"], "auszug": r["auszug"]}
        if r["typ"] == "eintrag":      # Treffer im Verlauf → Link auf den Vorgang
            e = conn.execute("SELECT vorgang_id FROM eintrag WHERE id=?", (d["id"],)).fetchone()
            d["vorgang_id"] = e["vorgang_id"] if e else None
        elif r["typ"] == "sollstellung":   # 0.13.1 (L-46): Link auf das Mietverhältnis (Soll/Ist)
            e = conn.execute("SELECT mietverhaeltnis_id FROM sollstellung WHERE id=?", (d["id"],)).fetchone()
            d["mietverhaeltnis_id"] = e["mietverhaeltnis_id"] if e else None
        elif r["typ"] == "aenderung":      # 0.13.1 (L-46): ref = "tabelle:id" → Linkziel je Tabelle
            tab, _, rid = r["ref"].partition(":")
            d["tabelle"] = tab
            if rid.isdigit():
                rid = int(rid)
                if tab == "zahlung":
                    d["zahlung_id"] = rid
                elif tab == "vorgang":
                    d["vorgang_id"] = rid
                elif tab == "mietverhaeltnis":
                    d["mietverhaeltnis_id"] = rid
                elif tab == "eintrag":
                    e = conn.execute("SELECT vorgang_id FROM eintrag WHERE id=?", (rid,)).fetchone()
                    d["vorgang_id"] = e["vorgang_id"] if e else None
                elif tab == "sollstellung":
                    e = conn.execute("SELECT mietverhaeltnis_id FROM sollstellung WHERE id=?", (rid,)).fetchone()
                    d["mietverhaeltnis_id"] = e["mietverhaeltnis_id"] if e else None
                elif tab == "kontakt":
                    d["kontakt_id"] = rid
                elif tab == "objekt":
                    d["objekt_id"] = rid
                elif tab == "weg":
                    d["weg_id"] = rid
        elif r["typ"] == "ereignis":      # Linkziel: Mietverhältnis-, Objekt- bzw. WEG-Detail (#ereignis-<id>)
            e = conn.execute("SELECT mietverhaeltnis_id, objekt_id, weg_id FROM ereignis WHERE id=?", (d["id"],)).fetchone()
            d["mietverhaeltnis_id"], d["objekt_id"], d["weg_id"] = (
                (e["mietverhaeltnis_id"], e["objekt_id"], e["weg_id"]) if e else (None, None, None))
        elif r["typ"] == "vertrag":       # Linkziel: Objekt-Detail (#vertrag-<id>)
            e = conn.execute("SELECT objekt_id FROM vertrag WHERE id=?", (d["id"],)).fetchone()
            d["objekt_id"] = e["objekt_id"] if e else None
        elif r["typ"] == "darlehen":      # 0.14.0: Linkziel: Objekt-Detail (Block Finanzierung)
            e = conn.execute("SELECT objekt_id FROM darlehen WHERE id=?", (d["id"],)).fetchone()
            d["objekt_id"] = e["objekt_id"] if e else None
        out.append(d)
    return {"daten": out, "gesamt": gesamt} if mit_gesamt else out


def reindex_vorgang(conn, vid):
    """Vorgang (Titel, Beschreibung, Kategorie, Tags, Kontakt) und alle seine Einträge neu indexieren."""
    _del(conn, "vorgang", vid)
    for e in conn.execute("SELECT id FROM eintrag WHERE vorgang_id=?", (vid,)).fetchall():
        _del(conn, "eintrag", e["id"])
    hat_wl = _hat_werteliste(conn)
    v = conn.execute(("SELECT v.*, k.name AS kontakt, wk.text AS kategorie FROM vorgang v "
                      "LEFT JOIN kontakt k ON k.id=v.kontakt_id LEFT JOIN werteliste wk ON wk.id=v.kategorie_id" if hat_wl else
                      "SELECT v.*, k.name AS kontakt, v.kategorie FROM vorgang v "
                      "LEFT JOIN kontakt k ON k.id=v.kontakt_id") + " WHERE v.id=?", (vid,)).fetchone()
    if not v:
        return
    tags = " ".join(r["tag"] for r in conn.execute("SELECT tag FROM vorgang_tag WHERE vorgang_id=?", (vid,)))
    text = " ".join(str(x) for x in (v["nummer"], v["beschreibung"], v["kategorie"], v["kontakt"], tags) if x)
    conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('vorgang',?,?,?)", (str(vid), v["titel"], text))
    for e in conn.execute(("SELECT e.id, e.text, wa.text AS art FROM eintrag e "
                           "LEFT JOIN werteliste wa ON wa.id=e.art_id" if hat_wl else
                           "SELECT e.id, e.text, e.art FROM eintrag e") + " WHERE e.vorgang_id=?", (vid,)).fetchall():
        conn.execute("INSERT INTO suche(typ,ref,titel,text) VALUES ('eintrag',?,?,?)",
                     (str(e["id"]), f'{v["nummer"] or ""} {v["titel"]}'.strip(), f'{e["art"] or ""} {e["text"] or ""}'))
