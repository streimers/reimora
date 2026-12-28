"""1.0.3 (Sören 28.12.2026): Tickets-Filterbreite/Zähler + Seitenabgleich in den Validierungen.

Statischer Wächter: die Zwei-Spalten-Regel von `.ticket-search` (leeres `auto`-Feld → 8-px-Lücke)
darf nicht zurückkommen, und `validierung.py`/`mobil_check.py` müssen den Kantenabgleich
Suchfeld/Kopf/Zähler gegen die Liste weiter prüfen.
"""
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "reimora" / "static"
SKRIPTE = REPO / "scripts"


def test_ticket_search_randgleich_wie_filter_suche():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    import re
    assert ".ticket-search { display:block; margin:8px 0; }" in css
    # 1.0.3 (Luna 4): jede Regel mit `.ticket-search` als eigenem Selektor — auch gruppiert und in @media
    treffer = re.findall(r"(?<![\w-])\.ticket-search(?![\w.-])[^{}]*\{([^}]*)\}", css)
    assert treffer and all("grid-template-columns" not in b and "display:grid" not in b for b in treffer)
    # Gegenprobe der Regex: eine Regel in @media wird erkannt
    assert re.findall(r"(?<![\w-])\.ticket-search(?![\w.-])[^{}]*\{([^}]*)\}", "@media(x){.ticket-search{display:grid}}") == ["display:grid"]
    # Zähler wie in filterListe (span.muted in der listHead)
    p2 = (STATIC / "p2.js").read_text(encoding="utf-8")
    assert 'const zaehler = h("span", { class: "muted" }, zaehlText(liste.length, "Eintrag", "Einträge"));' in p2


def test_validierung_prueft_seitenabgleich():
    v = (SKRIPTE / "validierung.py").read_text(encoding="utf-8")
    assert "def seitenabgleich(br: Browser, r: Bericht)" in v
    assert "seitenabgleich(br, r)" in v
    for name in ('"tickets"', '"buchungen"', '"daten-mietverhaeltnisse"', '"daten-objekte"', '"daten-kontakte"'):
        assert name in v.split("SEITENABGLEICH_SEITEN = [")[1].split("]")[0], name
    assert "Suchfeld {I['l']}–{I['r']} ≠ Liste" in v
    assert "Filterzeile" in v and "Dropdown-Leiste" in v
    assert "Zähler rechts" in v and "Zähler-Basis" in v
    assert "Abstand Kopf→Feld" in v and "Feldhöhe" in v


def test_mobil_check_prueft_kanten():
    m = (SKRIPTE / "mobil_check.py").read_text(encoding="utf-8")
    assert "const layout = { liste: lr(lListe), inp: lr(lInp), head: lr(lHead), z: lr(lZ)," in m
    assert "Suchfeld {I[0]}–{I[1]} ≠ Liste {L[0]}–{L[1]} (Filterbreite)" in m
    assert "Zähler rechts {Z[1]} vs. Liste {L[1]} (Position)" in m
