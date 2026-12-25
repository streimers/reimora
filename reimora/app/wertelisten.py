"""Pflegbare Wertelisten (A-106/U-17, Sören 24.12.2026): sieben freie Auswahllisten in der Tabelle
`werteliste`, Speicherung als id, Anzeige/API/Export bleiben Text. Kein Schutz einzelner Werte —
Umbenennen ist immer erlaubt (auch benutzte), Löschen nur unbenutzte; der letzte Eintrag einer Liste
bleibt. `schluessel` setzt nur der Seed (Werte, die der Code braucht); die Pflege schreibt nie einen
Schlüssel und löscht/ändert ihn nicht."""
import sqlite3

from .core import Fehler
from .db import log_aenderung, tx

LISTEN = ("kontakt_rolle", "vorgang_kategorie", "eintrag_art", "vertrag_art",
          "zaehler_einheit", "zahlung_kategorie")
LABELS = {"kontakt_rolle": "Kontakt-Rolle", "vorgang_kategorie": "Ticket-Kategorie",
          "eintrag_art": "Eintrag-Art", "vertrag_art": "Vertragsart", "zaehler_einheit": "Zähler-Einheit",
          "zahlung_kategorie": "Buchungskategorie"}
_GILT = ("ausgabe", "einnahme", "beide")

# Seed je Liste: (text, schluessel, gilt_fuer) — schluessel/gilt_fuer nur, wo der Code sie braucht.
_SEED = {
    "kontakt_rolle": [("Mieter", "mieter", None), ("Verwalter", None, None), ("Bauträger", None, None),
                      ("Handwerker", "handwerker", None), ("Behörde", None, None), ("Bank", None, None),
                      ("Versicherung", None, None), ("Sonstiges", None, None)],
    "vorgang_kategorie": [("Reklamation", None, None), ("Schaden", None, None), ("Nebenkosten", None, None),
                           ("Vertrag", None, None), ("Zahlung", None, None), ("Übergabe/Auszug", None, None),
                           ("WEG", None, None), ("Behörde/Steuer", None, None), ("Sonstiges", None, None)],
    "eintrag_art": [("E-Mail", None, None), ("Telefon", None, None), ("WhatsApp", None, None),
                    ("Brief", None, None), ("vor Ort", None, None), ("Notiz", None, None),
                    ("Zahlung", None, None), ("Dokument", None, None)],
    "vertrag_art": [("Versicherung", None, None), ("Finanzierung", None, None), ("Energie", None, None),
                    ("Hausverwaltung", None, None), ("Sonstiges", None, None)],
    "zaehler_einheit": [("kWh", None, None), ("m³", None, None), ("MWh", None, None)],
    # 0.13.0: ruecklage_art entfällt (Tabelle/Werteliste weg) — dieser Seed-Eintrag bleibt nur für
    # db._nach_012 (frische DBs: Migration 012 befüllt art_id, Migration 014 droppt die Tabelle).
    "ruecklage_art": [("Anfangsbestand", None, None), ("Einzahlung", None, None),
                      ("Entnahme", None, None), ("Zins", None, None)],
    "zahlung_kategorie": [
        ("Miete", "miete", "einnahme"), ("Stellplatz", "stellplatz", "einnahme"), ("Küche", "kueche", "beide"),
        ("Nebenkosten", "nebenkosten", "einnahme"), ("Hausgeld", "hausgeld", "ausgabe"),
        ("Erhaltungsrücklage", "erhaltungsruecklage", "ausgabe"), ("Zinsen", "zinsen", "ausgabe"),
        ("Tilgung", "tilgung", "ausgabe"), ("Kaufpreis", None, "ausgabe"),
        ("Erwerbsnebenkosten", None, "ausgabe"), ("Vermietungskosten", None, "ausgabe"),
        ("Darlehensrückfluss", "darlehensrueckfluss", "einnahme"), ("Reparatur", "reparatur", "ausgabe"),
        ("Versicherung", "versicherung", "ausgabe"), ("Vorschuss WEG", "vorschuss_weg", "beide"),
        ("Sonstiges", "sonstiges", "beide"),
        ("Erhaltungsrücklage verbraucht", "ruecklage_verbraucht", "ausgabe")],
}

# Tabelle/Spalte, die eine Liste verwendet (verwendet-Zähler, Löschsperre, Backfill)
_VERWENDUNG = {"kontakt_rolle": ("kontakt", "rolle_id"), "vorgang_kategorie": ("vorgang", "kategorie_id"),
               "eintrag_art": ("eintrag", "art_id"), "vertrag_art": ("vertrag", "art_id"),
               "zaehler_einheit": ("zaehler", "einheit_id"), "zahlung_kategorie": ("zahlung", "kategorie_id")}
# Alte Textspalte je Liste (Backfill in der Migration, danach weg) — ruecklage_art bleibt für db._nach_012
_ALTE_SPALTE = {"kontakt_rolle": ("kontakt", "rolle"), "vorgang_kategorie": ("vorgang", "kategorie"),
                "eintrag_art": ("eintrag", "art"), "vertrag_art": ("vertrag", "art"),
                "zaehler_einheit": ("zaehler", "einheit"), "zahlung_kategorie": ("zahlung", "kategorie"),
                "ruecklage_art": ("ruecklage_bewegung", "art")}


def seed(conn) -> None:
    """Nur Migration 012: Code-Werte plus alle Bestandstexte (leere/NULL überspringen). Bestandstexte
    zu `zahlung_kategorie`, die der Seed nicht kennt, werden „beide“ (überall wählbar, kein Datenverlust)."""
    for liste in LISTEN:
        for text, schluessel, gilt in _SEED[liste]:
            conn.execute("INSERT OR IGNORE INTO werteliste(liste,text,schluessel,gilt_fuer) VALUES (?,?,?,?)",
                         (liste, text, schluessel, gilt))
        tab, col = _ALTE_SPALTE[liste]
        for r in conn.execute(f"SELECT DISTINCT {col} AS t FROM {tab} WHERE {col} IS NOT NULL AND TRIM({col})<>''"):
            conn.execute("INSERT OR IGNORE INTO werteliste(liste,text,gilt_fuer) VALUES (?,?,?)",
                         (liste, str(r["t"]).strip(), "beide" if liste == "zahlung_kategorie" else None))


def _holen(conn, wid):
    r = conn.execute("SELECT * FROM werteliste WHERE id=?", (wid,)).fetchone()
    if not r:
        raise Fehler("Wertelisten-Eintrag nicht gefunden")
    return r


def _text_pruefen(text) -> str:
    t = str(text or "").strip()
    if not t:
        raise Fehler("text fehlt")
    if len(t) > 60:
        raise Fehler("text: höchstens 60 Zeichen")
    return t


def _gilt_pruefen(liste, gilt_fuer) -> str | None:
    if liste != "zahlung_kategorie":
        return None
    if gilt_fuer in (None, ""):
        raise Fehler("gilt_fuer fehlt (Buchungskategorie): ausgabe|einnahme|beide")
    if gilt_fuer not in _GILT:
        raise Fehler("gilt_fuer: ausgabe|einnahme|beide")
    return gilt_fuer


def alle(conn) -> dict:
    """{liste: [{id, text, schluessel, gilt_fuer, steuerrelevant, verwendet}]}, alphabetisch nach Text."""
    out = {}
    for liste in LISTEN:
        tab, col = _VERWENDUNG[liste]
        rows = conn.execute(
            f"""SELECT w.id, w.text, w.schluessel, w.gilt_fuer, w.steuerrelevant,
                       (SELECT COUNT(*) FROM {tab} t WHERE t.{col}=w.id) AS verwendet
                FROM werteliste w WHERE w.liste=? ORDER BY w.text""", (liste,)).fetchall()
        out[liste] = [dict(r) for r in rows]
    return out


def _steuer_pruefen(liste, steuerrelevant):
    """0.13.0: Flag nur an der Buchungskategorie (wirkt auf Einnahmen)."""
    if liste != "zahlung_kategorie" or steuerrelevant in (None, ""):
        return None
    if steuerrelevant in (0, "0", False, "nein", "nein "):
        return 0
    if steuerrelevant in (1, "1", True, "ja"):
        return 1
    raise Fehler("steuerrelevant: 0/1 (ja/nein) erwartet")


def neu(conn, liste, text, gilt_fuer=None, steuerrelevant=None, wer="App", grund=None) -> dict:
    if liste not in LISTEN:
        raise Fehler(f"liste: {', '.join(LABELS[l] for l in LISTEN)}")
    text = _text_pruefen(text)
    gilt = _gilt_pruefen(liste, gilt_fuer)
    st = _steuer_pruefen(liste, steuerrelevant)
    if st is None:
        st = 1   # Spalten-Default (NOT NULL); nur zahlung_kategorie kann 0 bekommen.
        #          Ohne diesen Fallback schlägt der INSERT für alle anderen Listen fehl (0.13.0-Fix 3).
    with tx(conn):
        try:
            cur = conn.execute("INSERT INTO werteliste(liste,text,gilt_fuer,steuerrelevant) VALUES (?,?,?,?)",
                               (liste, text, gilt, st))
        except sqlite3.IntegrityError:
            raise Fehler(f"„{text}“ gibt es in {LABELS[liste]} schon")
        log_aenderung(conn, "werteliste", cur.lastrowid, wer, "angelegt", grund)   # 0.13.1 (L-12): Begründung optional
    return dict(_holen(conn, cur.lastrowid))


def umbenennen(conn, wid, text, gilt_fuer=None, steuerrelevant=None, wer="App", grund=None) -> dict:
    """Auch benutzte Werte; die Anzeige ändert sich überall (alles joint über die id)."""
    r = _holen(conn, wid)
    text = _text_pruefen(text)
    gilt = r["gilt_fuer"]
    st = r["steuerrelevant"] if "steuerrelevant" in r.keys() else None
    if r["liste"] == "zahlung_kategorie":
        if gilt_fuer not in (None, ""):
            if gilt_fuer not in _GILT:
                raise Fehler("gilt_fuer: ausgabe|einnahme|beide")
            gilt = gilt_fuer
        if steuerrelevant not in (None, ""):
            st = _steuer_pruefen("zahlung_kategorie", steuerrelevant)
    with tx(conn):
        try:
            conn.execute("UPDATE werteliste SET text=?, gilt_fuer=?, steuerrelevant=? WHERE id=?",
                         (text, gilt, st, wid))
        except sqlite3.IntegrityError:
            raise Fehler(f"„{text}“ gibt es in {LABELS[r['liste']]} schon")
        log_aenderung(conn, "werteliste", wid, wer, "geändert", grund,
                      {"text": r["text"], "gilt_fuer": r["gilt_fuer"], "steuerrelevant": st})
    return dict(_holen(conn, wid))


def loeschen(conn, wid, wer="App", grund=None) -> dict:
    r = _holen(conn, wid)
    tab, col = _VERWENDUNG[r["liste"]]
    n = conn.execute(f"SELECT COUNT(*) FROM {tab} WHERE {col}=?", (wid,)).fetchone()[0]
    if n:
        raise Fehler(f"in Benutzung ({n} {'Eintrag' if n == 1 else 'Einträge'}) – erst Verwendung umstellen")
    if conn.execute("SELECT COUNT(*) FROM werteliste WHERE liste=?", (r["liste"],)).fetchone()[0] <= 1:
        raise Fehler("letzter Eintrag – Liste darf nicht leer werden")
    with tx(conn):
        conn.execute("DELETE FROM werteliste WHERE id=?", (wid,))
        log_aenderung(conn, "werteliste", wid, wer, "gelöscht", grund, dict(r))
    return {"ok": True, "id": wid}


def id_aus_text(conn, liste, text) -> int:
    """API/MCP-Eingaben (rolle, kategorie, art, …): Text → id, Groß/Klein egal; unbekannt → Fehler."""
    if text in (None, ""):
        raise Fehler(f"{LABELS.get(liste, liste)}: Wert fehlt")
    r = conn.execute("SELECT id, text FROM werteliste WHERE liste=? AND text=?", (liste, str(text).strip())).fetchone()
    if not r:
        erlaubt = [x["text"] for x in alle(conn)[liste]]
        raise Fehler(f"{LABELS.get(liste, liste)}: {' | '.join(erlaubt)}")
    return r["id"]


def standard(conn, liste, schluessel) -> int:
    """Vorbelegung über den Schlüssel; fehlt der Schlüsselwert (gelöscht/umbenannt), der erste Eintrag
    alphabetisch — es gibt keinen Schutz (Sören 24.12.)."""
    r = conn.execute("SELECT id FROM werteliste WHERE liste=? AND schluessel=?", (liste, schluessel)).fetchone()
    if not r:
        r = conn.execute("SELECT id FROM werteliste WHERE liste=? ORDER BY text LIMIT 1", (liste,)).fetchone()
    if not r:
        raise Fehler(f"Werteliste {LABELS.get(liste, liste)} ist leer")
    return r["id"]


def aus_text_oder_standard(conn, liste, text, schluessel=None) -> int:
    """Text wie eingegeben; ist er (nach Umbenennung/Löschen) unbekannt, die Standard-Vorbelegung."""
    if text not in (None, ""):
        r = conn.execute("SELECT id FROM werteliste WHERE liste=? AND text=?", (liste, str(text).strip())).fetchone()
        if r:
            return r["id"]
    return standard(conn, liste, schluessel) if schluessel else _erster(conn, liste)


def _erster(conn, liste) -> int:
    r = conn.execute("SELECT id FROM werteliste WHERE liste=? ORDER BY text LIMIT 1", (liste,)).fetchone()
    if not r:
        raise Fehler(f"Werteliste {LABELS.get(liste, liste)} ist leer")
    return r["id"]


def kategorien_fuer_richtung(conn, richtung) -> list[str]:
    """Buchungskategorien je Richtung: Formular Ausgabe zeigt ausgabe+beide, Einnahme einnahme+beide."""
    g = "einnahme" if richtung == "Einnahme" else "ausgabe"
    return [r["text"] for r in conn.execute(
        "SELECT text FROM werteliste WHERE liste='zahlung_kategorie' AND gilt_fuer IN (?,'beide') ORDER BY text",
        (g,))]


def schluessel_text(conn, liste, schluessel):
    """Text eines Schlüsselwerts (z. B. miete für die UI) oder None, wenn er fehlt."""
    r = conn.execute("SELECT text FROM werteliste WHERE liste=? AND schluessel=?", (liste, schluessel)).fetchone()
    return r["text"] if r else None


def steuerrelevant_ids(conn) -> set[int]:
    """ids der steuerrelevanten Buchungskategorien (0.13.0: filtert Steuer-Bereich/Export/Blatt Einnahmen)."""
    return {r["id"] for r in conn.execute(
        "SELECT id FROM werteliste WHERE liste='zahlung_kategorie' AND steuerrelevant=1")}
