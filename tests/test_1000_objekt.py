"""1.0.0 WP5: Objekt-Detail — Wechseljahr-Pflicht bei degressiver AfA (auch Altbestand),
Reihe mit Wechsel ab 2041, UI-Strings in p4.js (Eckdaten, Blockreihenfolge, Steuerblock)."""
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pytest

from app import afa, config, stammdaten      # noqa: F401  (config wie im Muster test_0120)
from app.core import Fehler

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def objekt_detail_quelltext():
    return lies("p4.js").split("async function viewObjekt(")[1].split("// ---------------------------------------------------------------- Kontakte")[0]


def objekt_felder_quelltext():
    return lies("p4.js").split("function objektFelder(o) {")[1].split("async function datenObjekte")[0]


# ---------------------------------------------------------------- Backend: Wechseljahr-Pflicht
def test_degressiv_ohne_wechseljahr_fehl(conn):
    with pytest.raises(Fehler, match="Pflicht bei degressiver AfA"):
        stammdaten.objekt_anlegen(conn, {"bezeichnung": "X", "afa_beginn": "2027-01", "afa_methode": "degressiv"})


def test_linear_mit_wechseljahr_fehl(conn):
    with pytest.raises(Fehler, match="afa_wechsel_jahr: nur bei afa_methode=degressiv"):
        stammdaten.objekt_anlegen(conn, {"bezeichnung": "X", "afa_beginn": "2027-01",
                                         "afa_methode": "linear", "afa_wechsel_jahr": 2041})


def test_altbestand_degressiv_ohne_wechseljahr(conn):
    """Altbestand (direktes UPDATE wie die Live-DB vor WP5): Speichern schlägt fehl,
    solange kein Wechseljahr gesetzt ist — auch wenn nur andere Felder geändert werden."""
    from app import core
    o = stammdaten.objekt_anlegen(conn, {"bezeichnung": "Alt", "afa_beginn": "2027-01", "afa_methode": "linear"})
    core.zahlung_anlegen(conn, {"verwendung": "AfA Basis", "betrag_cent": 120000000, "richtung": "Ausgabe",
                                "kategorie": "Kaufpreis", "steuerart": "AfA Wohnung", "bezahlt": "nein",
                                "datum_rechnung": "2026-01-05"})
    conn.execute("UPDATE objekt SET afa_methode='degressiv', afa_wechsel_jahr=NULL WHERE id=?", (o["id"],))
    d = stammdaten.objekt_detail(conn, o["id"])["steuer"]
    assert d["empfohlenes_wechsel_jahr"] == 2041          # Vorschlag-Quelle fürs Formular
    with pytest.raises(Fehler, match="Pflicht bei degressiver AfA"):
        stammdaten.objekt_aendern(conn, o["id"], {"bezeichnung": "Alt 2"}, wer="t")
    d2 = stammdaten.objekt_aendern(conn, o["id"], {"afa_wechsel_jahr": 2041}, wer="t")
    assert d2["afa_wechsel_jahr"] == 2041
    assert stammdaten.objekt_detail(conn, o["id"])["steuer"]["empfohlenes_wechsel_jahr"] is None


# ---------------------------------------------------------------- Backend: Reihe mit Wechsel ab 2041
def test_degressiv_mit_wechseljahr_reihe(conn):
    from app import core
    o = stammdaten.objekt_anlegen(conn, {"bezeichnung": "G24", "bodenwert": "2.000,00",
                                         "afa_beginn": "2027-01", "afa_methode": "degressiv", "afa_wechsel_jahr": 2041})
    assert o["afa_wechsel_jahr"] == 2041
    core.zahlung_anlegen(conn, {"verwendung": "AfA Basis", "betrag_cent": 120000000, "richtung": "Ausgabe",
                                "kategorie": "Kaufpreis", "steuerart": "AfA Wohnung", "bezahlt": "nein",
                                "datum_rechnung": "2026-01-05"})
    d = stammdaten.objekt_detail(conn, o["id"])["steuer"]
    assert d["afa_wechsel_jahr"] == 2041
    basis = afa.basis(conn)["gebaeude_cent"]             # 1.200.000,00 − 2.000,00 Bodenwert
    r = {x["jahr"]: x for x in d["reihe"]}
    # 2027 = 5 % der Gebäude-Basis, kaufmännisch gerundet (Startmonat Januar = 12/12)
    erwartet = int((Decimal(basis) * afa.DEGRESSIV_SATZ).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    assert r[2027]["afa_wohnung_cent"] == erwartet
    for jahr in range(2027, 2041):                       # degressiv bleibt degressiv
        assert "Wechsel" not in (r[jahr]["hinweis"] or "")
    # ab 2041 linear: Restwert ÷ 19 Restjahre (Hinweis-Text aus afa.py)
    assert "Wechsel linear: Restwert ÷ 19 Restjahre" in r[2041]["hinweis"]
    assert r[2042]["hinweis"] is None                    # danach stille linear-Jahre
    assert sum(x["afa_wohnung_cent"] for x in d["reihe"]) == basis   # voll abgesetzt


# ---------------------------------------------------------------- UI: p4.js
def test_ui_wechseljahr_feld_nur_bei_degressiv():
    f = objekt_felder_quelltext()
    assert 'fld("Wechseljahr linear (Pflicht bei degressiv)", wj)' in f
    assert "wjFeld.hidden = !deg; wj.required = deg;" in f
    assert "o.steuer?.empfohlenes_wechsel_jahr || 2041" in f
    assert "syncWj();" in f
    assert 'value: o.afa_wechsel_jahr || ""' in f         # Startwert vor dem Vorschlag setzen
    assert 'fld("Wechseljahr linear (nur degressiv)", wj)' not in f


def test_ui_titel_untertitel_eckdaten():
    o = objekt_detail_quelltext()
    assert 'if (unterEl) unterEl.textContent = o.typ || "";' in o    # Untertitel = Art
    assert '["Bezeichnung", o.bezeichnung]' not in o                 # Titel ist die Bezeichnung
    assert '["Bodenwert", s?.bodenwert_cent != null ? euro(s.bodenwert_cent) : null]' in o
    assert '["AfA-Beginn", s?.afa_beginn ? fmtP(s.afa_beginn) : null]' in o   # 1.0.0 (WP6): wie Entwurf „01.2027“
    assert '["AfA-Methode", s?.afa_methode || null]' in o                     # 1.0.0 (WP6): wie Entwurf „degressiv“
    assert '["Wechseljahr linear", s?.afa_wechsel_jahr ? String(s.afa_wechsel_jahr) : null]' in o
    assert 'bearbeitenKlapp("Bearbeiten", form)' in o


def test_ui_steuerblock_nur_tabelle_und_hinweise():
    o = objekt_detail_quelltext()
    assert 'h("h2", {}, "Steuer (AfA)")' in o
    assert 'h("h2", {}, "Steuer")' not in o             # alter Titel „Steuer“ ist weg
    assert '["Gebäude-AfA-Basis"' not in o              # keine kv-Info-Karte mehr
    assert '["Restwert (letzte Zeile)"' not in o
    assert 'class: "afa-tabelle"' in o
    assert "Wechsel auf linear lohnt ab" in o           # die drei muted-Hinweise bleiben
    assert "Küche: AfA beginnt mit der Zahlung" in o


def test_ui_blockreihenfolge():
    o = objekt_detail_quelltext()
    eck = o.index('kv([["Art"')
    bearb = o.index('bearbeitenKlapp("Bearbeiten", form)')
    mv = o.index('h("h2", {}, "Mietverhältnisse")')
    chronik = o.index("chronikBlock(o.ereignisse")
    ticket = o.index("ticketBereich(o.tickets")
    zaehler = o.index("zaehlerBlock(o, neu)")
    darlehen = o.index("darlehenBlock(o, kontakte, neu)")
    vertrag = o.index("vertragBlock(o, kontakte, neu)")
    steuer = o.index("steuerBlock,")
    verlauf = o.index('verlaufBlock("objekt", id)')
    assert eck < bearb < mv < chronik < ticket < zaehler < darlehen < vertrag < steuer < verlauf


def test_objekt_detail_darlehen_offene_monate_als_liste(conn):
    """1.0.0 (Validierung): `darlehen.fuer_objekt` liefert offene Monate als Liste wie detail() —
    die Objekt-Seite verlinkt je offenem Monat auf `#/kreditrate/{id}/{periode}` (vorher int → Absturz)."""
    from app import darlehen
    o = stammdaten.objekt_anlegen(conn, {"bezeichnung": "Darlehen-Objekt"}, wer="t")
    jetzt = config.heute().strftime("%Y-%m")
    darlehen.neu(conn, {"objekt_id": o["id"], "bezeichnung": "Testkredit", "rate": "100,00",
                        "erste_rate": jetzt, "faellig_tag": 1}, wer="t")
    det = stammdaten.objekt_detail(conn, o["id"])
    dm = det["darlehen"][0]
    assert isinstance(dm["offene_monate"], list) and dm["offene_monate"]
    assert dm["offene_monate"][0]["periode"] == jetzt
