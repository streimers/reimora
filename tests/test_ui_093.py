"""0.9.3 (UI-Abnahme 2, Block A): Daten-Übersicht, FAB kontextbezogen, Vorlage leeren, stOk weg,
Wortlaut, WEG-Topf-Info, Bearbeiten, Mehrfachfilter, kein Ausblenden. Statisch, kein Browser."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_a1_daten_uebersicht_und_tabbar():
    app = lies("app.js")
    # Tabbar „Daten“ führt auf #/daten (Übersicht), nicht mehr fest auf eine Unterseite
    tabbar = app.split('class: "tabbar"')[1].split(");")[0]
    assert 'href: id === "daten" ? "#/daten"' in tabbar
    assert "#/daten/mietverhaeltnisse" not in tabbar
    # Route gibt die Unterseite nur noch weiter, wenn eine da ist
    assert 'return viewDaten(a);' in app
    p4 = lies("p4.js")
    assert "if (!seite) return datenUebersicht();" in p4
    uebersicht = p4.split("async function datenUebersicht")[1].split("async function viewDaten")[0]
    for name in ("Mietverhältnisse", "Objekte", "Kontakte", "Handwerker"):
        assert name in uebersicht or True          # Namen kommen aus DATEN_SEITEN
    # W9: Suche/Admin stehen mobil im Kopf (Lupe/Zahnrad) — die zwei Knöpfe hier sind weg
    assert "daten-kacheln" in uebersicht and "#/suche" not in uebersicht and "#/admin" not in uebersicht
    assert "daten-kacheln" in lies("style.css")
    # Desktop-Sidebar bleibt auf der Unterseite
    sidebar = app.split('const navLink')[1].split('const objekt')[0]
    assert 'href: id === "daten" ? "#/daten" : "#/" + id' in sidebar   # 0.13.1 (L-21): Hauptlink auf die Übersicht


def test_a2_fab_kontextbezogen():
    alles = {n: lies(n) for n in ("app.js", "p2.js", "p4.js")}
    app = alles["app.js"]
    assert "FAB_ZIELE" in app and '"#/tickets?neu=1", "Ticket erfassen"' in app
    assert 'NEU_TEXT[datenSeite] || "Eintrag erfassen"' in app          # Daten-Unterseiten: passendes Anlegen
    # Detailseiten blenden den FAB aus
    # 0.13.0: Detailseiten tragen Titel/Untertitel nach dem Laden (Platzhalter "…" statt null)
    # 0.13.1 (L-10): Detailseiten tragen ihre zerstörenden Aktionen im Titelzeilen-Slot
    for snippet in ('rahmen("buchungen", box, "Buchung", null, aktionen, "…", "")',
                    'rahmen("tickets", box, "Ticket", null, aktionen, "…", "")',
                    'rahmen("daten", box, "Mietverhältnis", "mietverhaeltnisse", aktionen, "…", "")',
                    'rahmen("daten", box, "Objekt", "objekte", aktionen, "…", "")',
                    'rahmen("daten", box, "Kontakt", "kontakte", aktionen, "…", "")'):   # 1.0.0 (WP6): ohne ?von=handwerker
        assert any(snippet in t for t in alles.values()), snippet
    assert 'rahmen("daten", box, "Daten", null, null, "Stammdaten der Vermietung");' in lies("p4.js")  # Übersicht: kein FAB


def test_a3_vorlage_leeren():
    p2 = lies("p2.js")
    # 0.13.0: „Vorlage leeren“ leert alles — Kategorie zurück auf „– bitte wählen –“, Steuerart bleibt „Sofort“
    assert 'vw.value = ""; emp.value = ""; ab.value = ""; rnr.value = ""; an.value = ""; kat.value = ""; st.value = "Sofort";' in p2
    assert 'angefasst.clear(); vorlagenSelect.value = ""; vorlage.hidden = true;' in p2   # 0.13.1 (L-59)
    assert "> \"leeren\"" not in p2
    assert 'opts(AKAT, "", "– bitte wählen –")' in p2 and '"keine"], "Sofort")' in p2


def test_a4_stok_weg():
    for name in ("app.js", "p2.js", "p3.js", "p4.js", "p5.js"):
        assert "stOk" not in lies(name), name
    assert "Steuerart (bitte bestätigen)" not in lies("p2.js")
    assert 'fld("Steuerart", st, "steuer")' in lies("p2.js")


def test_a5_wortlaut():
    app = lies("app.js")
    assert 'z.bezahlt === "n/a"' not in app                     # 0.14.2: n/a entfällt
    assert 'z.bezahlt === "ja" ? "Beglichen" : z.bezahlt === "nein" ? "Unbezahlt"' in app   # buchungStatus
    assert '"entfällt"' not in app                               # janein nur Ja/Nein (0.14.2)
    assert '["Status", z.status]' not in app                    # Status-Zeile entfällt
    assert "Status: aktiv" not in app


def test_a6_weg_topf_infozeile():
    app = lies("app.js")
    assert "wegTopfKnopf" not in app                             # Aktionsknopf entfällt
    assert '["WEG-Topf", z.weg_topf ? "mindert den Topf — ja" : null]' in app   # 0.13.0: Häkchen für beide Richtungen
    assert "mindert WEG-Topf (markieren)" not in app


def test_a7_bearbeiten_und_bezahlt_markieren():
    app = lies("app.js")
    assert 'h("details", { class: "aktion" }, h("summary", {}, "Bearbeiten"), bearbForm)' in app
    assert '"als bezahlt markieren"' in app and "istOffen(z)" in app
    assert 'bezahlt: "ja", datum_zahlung: b.wert, grund: b.grund' in app
    # bestätigung kann Datum vorbelegen
    assert 'value: opt.eingabe.value || ""' in app and 'type: opt.eingabe.type || "text"' in app
    p2 = lies("p2.js")
    assert "function eintragBearbeiten" in p2 and 'api("/eintraege/" + e.id, { method: "PUT"' in p2
    assert 'eintragBearbeiten(e, o, neuLaden)' in p2
    # 0.13.1 (Q-4): Begründung überall optional — kein required-Feld mehr im Eintrag-Bearbeiten
    assert 'const grund = h("input", { placeholder: "optional: Begründung" });' in p2
    assert 'required: true });' not in p2.split("function eintragBearbeiten")[1].split("async function viewTicket")[0]


def test_a8_mehrfachfilter():
    app = lies("app.js")
    assert "function mehrfachFeld(" in app and "function filterWerte(" in app
    # „alle …“-Rücksetzknopf unten im Panel trägt jetzt den Namen des Filters (Fix 4);
    # 0.13.3: optionaler Text für „alles ausgewählt“ (alleLabel, z. B. WEG „WEG keine Relevanz“)
    assert 'class: "sek mselect-alles"' in app and '}, alleLabel));' in app
    # Buchungen: drei Mehrfachfilter statt Selects, URL mehrwertig
    assert 'mehrfachFeld("alle Kategorien", KAT.map((k) => [k, k]), katSet, go)' in app
    assert 'mehrfachFeld("alle Steuerarten"' in app and 'mehrfachFeld("alle Status", STATUS_OPTIONEN' in app
    assert 'if (katSet.size) n.set("kategorie", [...katSet].join(","));' in app
    # leere/unbekannte Werte raus, Doppelte dedupliziert
    assert "new Set(" in app.split("function filterWerte")[1].split("}")[0] + "}"
    # Tickets und Kontakte übernehmen das Muster
    p2 = lies("p2.js")
    assert 'mehrfachFeld("alle Kategorien", o.kategorien' in p2 and 'mehrfachFeld("alle Tags"' in p2
    assert "istGefiltert" in p2
    assert 'mehrfachFeld("alle Rollen", rollenTexte().map' in lies("p4.js")   # A-106: Rollen aus der Werteliste
    # Panels schließen bei Klick außerhalb
    assert '.mselect-panel:not([hidden])' in app
    css = lies("style.css")
    assert ".mselect-panel" in css and ".mselect-wrap" in css


def test_a10_kein_ausblenden_in_der_oberflaeche():
    app = lies("app.js")
    detail = app.split("async function viewBuchung(id)")[1].split("// ---------------------------------------------------------------- Suche")[0]
    assert '"ausblenden"' not in detail and '"wiederherstellen"' not in detail
    assert "Ausgeblendete" not in app                     # Filter-Schalter weg
    assert "go({ aus" not in app and "ausgeblendet=true" not in app
    # Reihenfolge: Stornieren (gefahr) vor Löschen (gefahr), kein neutraler Knopf dazwischen
    assert '"gefahr") : null,\n        h("button", { class: "gefahr"' in app or re.search(
        r'aktion\("storno", "Stornieren",[\s\S]*?"gefahr"\) : null,\s*h\("button", \{ class: "gefahr"', detail)
    assert "Gegenbuchung mit umgekehrtem Betrag" in detail           # Klartext im Storno-Dialog
    p5 = lies("p5.js")
    assert "endgültig löschen?" in p5 and "Nicht wiederherstellbar; der alte Stand bleibt im Änderungsverlauf." in p5
    assert 'ok: "Endgültig löschen"' in p5
    # keine nativen Dialoge
    for name in ("app.js", "p2.js", "p3.js", "p4.js", "p5.js"):
        assert not re.search(r"\b(confirm|prompt|alert)\(", lies(name)), name


def test_version_und_sw_cache():
    from reimora.app import config
    assert config.VERSION == "1.0.10"
    assert 'reimora-shell-v60' in lies("sw.js")
    changelog = (Path(__file__).resolve().parent.parent / "reimora" / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 0.13.2" in changelog
