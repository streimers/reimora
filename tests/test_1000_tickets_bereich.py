"""1.0.0 WP3: Chronik/Ticket-Trennung — Helfer ticketBereich, leerText, bearbeitenKlapp."""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_helfer_vorhanden():
    p4, p5 = lies("p4.js"), lies("p5.js")
    assert 'const leerText = () => h("p", { class: "muted" }, "Keine.");' in p4
    assert 'const bearbeitenKlapp = (titel, formular) => h("details", { class: "aktion" }, h("summary", {}, titel), formular);' in p4
    assert "function ticketBereich(tickets, form)" in p5
    assert 'bearbeitenKlapp("Ticket erfassen", form)' in p5
    assert 'h("h2", {}, "Tickets")' in p5


def test_keine_ticketliste_und_kein_textlink_mehr():
    p4, p5 = lies("p4.js"), lies("p5.js")
    assert "function ticketListe(" not in p4
    assert "ticketListe(" not in p4
    assert 'class: "text-action" }, "Ticket erfassen")' not in p4
    assert 'class: "text-action" }, "Ticket erfassen")' not in p5


def test_chronik_ohne_tickets():
    p5 = lies("p5.js")
    chronik = p5.split("function chronikListe(")[1].split("// Formular zum Anlegen")[0]
    assert "tickets" not in chronik
    assert "x.t" not in chronik
    assert "leerText()" in chronik
    block = p5.split("function chronikBlock(")[1].split("// 1.0.0 (WP3): Tickets sind überall")[0]
    assert "function chronikBlock(ereignisse, ctx, neuladen)" in p5
    assert "ticket" not in block.lower()
    assert 'h("h2", {}, "Chronik")' in block
    assert 'bearbeitenKlapp("Ereignis erfassen", ereignisFormular(ctx, null, neuladen))' in block


def test_ticketbereiche_in_den_details():
    p4 = lies("p4.js")
    obj = p4.split("async function viewObjekt(")[1].split("// ---------------------------------------------------------------- Kontakte")[0]
    assert 'chronikBlock(o.ereignisse, { objekt_id: id }, neu)' in obj
    assert 'ticketBereich(o.tickets, ticketForm(vopt, kontakte))' in obj
    assert obj.index("chronikBlock(o.ereignisse") < obj.index("ticketBereich(o.tickets")
    mv = p4.split("async function viewMietverhaeltnis(")[1].split("// ---------------------------------------------------------------- Finanzierung")[0]
    assert 'chronikBlock(m.ereignisse, { mv: m }, neu)' in mv
    assert 'ticketBereich(m.tickets, ticketForm(vopt, kontakte, ersterMieter))' in mv
    assert mv.index("chronikBlock(m.ereignisse") < mv.index("ticketBereich(m.tickets")
    k = p4.split("async function viewKontakt(")[1].split("// ---------------------------------------------------------------- Mietverhältnis anlegen")[0]
    assert 'ticketBereich(k.tickets, ticketForm(vopt, kontakte, id))' in k
    assert k.index('h("h2", {}, "Mietverhältnisse")') < k.index("ticketBereich(k.tickets") < k.index('verlaufBlock("kontakt", id)')


def test_erfassen_optionen_werden_geladen():
    p4 = lies("p4.js")
    assert 'api("/vorgaenge/optionen")' in p4
    assert p4.count('api("/vorgaenge/optionen")') == 3
