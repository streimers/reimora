"""1.0.0 WP4b (Sören 27.12.2026): Mietverhältnis-Oberfläche — Eckdaten aus m.miete_aktuell,
Bearbeiten mit Personen (inline ändern, sammeln, mit Speichern senden), Mietanpassungen
statt „Soll / Ist“, Leszeilen ohne ändern/löschen, Zählerstände je Zähler gruppiert."""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def mv_detail():
    p4 = lies("p4.js")
    return p4.split("async function viewMietverhaeltnis(")[1].split("// ---------------------------------------------------------------- Finanzierung")[0]


def test_entfallene_bloecke_und_links():
    mv = mv_detail()
    assert "Rückstand" not in mv
    assert "#/mieteingang/" not in lies("p4.js")
    assert '(offen)"' not in mv          # Monatswahl ohne „(offen)“
    assert 'class: "text-action"' not in mv


def test_sollzeilen_und_anpassungen_ohne_loeschen():
    mv = mv_detail()
    assert 'loesche("sollstellung"' not in mv
    assert 'loesche("mietanpassung"' not in mv


def test_eckdaten_aus_miete_aktuell():
    mv = mv_detail()
    assert "m.miete_aktuell" in mv
    assert '["Fällig am", h("button", { class: "link"' in mv
    assert '["Objekt", h("a", { href: "#/objekt/" + m.objekt_id }, m.objekt)]' in mv


def test_mietanpassungen_block():
    mv = mv_detail()
    assert 'h("h2", {}, "Mietanpassungen")' in mv
    assert "Bisherige Anpassungen" in mv
    assert "entfällt" in mv
    assert 'h("summary", {}, "Beträge ändern ab Monat")' in mv


def test_blockreihenfolge():
    mv = mv_detail()
    ticket = mv.index("ticketBereich(m.tickets")
    chronik = mv.index("chronikBlock(m.ereignisse")
    anp = mv.index('h("h2", {}, "Mietanpassungen")')
    zaehler = mv.index("zaehlerstandBlock(m, objekt.zaehler, neu)")
    verlauf = mv.index('verlaufBlock("mietverhaeltnis", id)')
    assert chronik < ticket < anp < zaehler < verlauf
    # Historie ist das letzte Element der box.replaceChildren-Liste
    assert "zaehlerstandBlock(m, objekt.zaehler, neu),\n      await verlaufBlock(\"mietverhaeltnis\", id));" in mv


def test_bearbeiten_zu_und_personen():
    mv = mv_detail()
    assert 'bearb = bearbeitenKlapp("Bearbeiten", aform)' in mv
    # 1.0.4 (A-219): Bearbeiten startet zugeklappt wie bei Objekt/Kontakt (kein automatisches open beim Aufbau;
    # der Link „Fällig am“ setzt `open` weiterhin erst beim Klick)
    assert '(bearb = bearbeitenKlapp("Bearbeiten", aform), bearb)' in mv
    assert 'bearb = bearbeitenKlapp("Bearbeiten", aform), bearb.setAttribute("open"' not in mv
    assert "Mieten (aktuell gültig)" in mv
    assert '"Mieter hinzufügen"' in mv and '"Mitbewohner hinzufügen"' in mv
    assert '" Neuer Kontakt …"' in mv
    assert "Neue Kontakte werden beim Speichern angelegt (Rolle Mieter bzw. Sonstiges)." in mv
    assert "await personFormular(p)" in mv


def test_zaehlerstaende_gruppiert():
    p5 = lies("p5.js")
    block = p5.split("function zaehlerstandBlock(")[1].split("function standBearbeiten")[0]
    assert 'bearbeitenKlapp("Zählerstand erfassen", form)' in block
    assert "m.zaehlerstaende" in block
    assert "s.zaehler_id === zg.id" in block
    # standBearbeiten unverändert
    assert "function standBearbeiten(s, neuladen) {" in p5
