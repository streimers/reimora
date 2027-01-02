"""0.13.0-Fixes (Luna-Pro-Review, AENDERUNGEN-FUER-GLM-0.13.0.md, Punkte 1–6):
1. „alle Jahre“ darf keine API-URLs mit jahr=alle erzeugen (Frontend, statisch geprüft).
2. Zeitraumfilter von/bis: Werte aus den Parametern, nicht aus der Closure; von/bis gehen an die API.
3. wertelisten.neu für alle Listen (steuerrelevant-Default statt NOT-NULL-IntegrityError).
4. HTTP-Routen /wertelisten POST/PUT reichen steuerrelevant durch.
5./6. sind Frontend-Logik in p2.js (statisch geprüft in test_ui_*-Stil)."""
from pathlib import Path

from fastapi.testclient import TestClient

from app import wertelisten as wl

PW = "test-passwort-123"
STATIC = Path(__file__).resolve().parent.parent / "reimora" / "static"


def lies(name):
    return (STATIC / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- Fix 1: „alle Jahre“
def test_fix1_alle_jahre_ohne_jahr_parameter():
    """jahr=alle darf nicht mehr in /zahlungen?jahr=… oder /auswertung/… landen (beides war 422)."""
    app = lies("app.js")
    buchungen = app.split("async function viewBuchungen(")[1].split("// ---------------------------------------------------------------")[0]
    assert "jahr=${jahr}`" not in buchungen and '"/auswertung/" + jahr)' not in buchungen
    # statt dessen: ohne jahr-Parameter laden; 0.13.1 (L-30): keine Auswertungs-Anfrage mehr —
    # die Kacheln rechnen aus der geladenen Liste (clientseitig, folgen allen Filtern)
    # Sören 26.12.2026: Mehrfachjahre — nur bei genau einem Jahr geht `jahr` an die API, sonst laden + filtern
    assert 'if (jahrSet.size === 1) zq.set("jahr", [...jahrSet][0]);' in buchungen
    assert 'api("/auswertung/"' not in buchungen
    assert 'const keinStorno = (x) => !x.storno_von_id && !x.storniert_durch_id;' in buchungen


# ---------------------------------------------------------------- Fix 2: von/bis
def test_fix2_zeitraumfilter_wirklich_in_der_url_und_anfrage():
    app = lies("app.js")
    # filterUrl nimmt von/bis aus den Parametern — sonst überschreibt die Closure jede Änderung
    assert 'const v = "von" in p ? p.von : fVonRoh, b = "bis" in p ? p.bis : fBisRoh;' in app
    # von/bis gehen an die API (die seit 0.13.0 filtert), nicht nur in die URL — 0.14.3: nur echte Parameter, nicht die Jahres-Vorbelegung
    assert 'if (fVonRoh) zq.set("von", fVonRoh);' in app and 'if (fBisRoh) zq.set("bis", fBisRoh);' in app
    # Leeren des Datums landet als leerer Wert in p; filterUrl entfernt leere Parameter aus der URL
    assert 'go({ von: e.target.value, bis: fBis, jahr: "alle" })' in app and 'go({ von: fVon, bis: e.target.value, jahr: "alle" })' in app   # 0.13.1 (Q-12)
    assert 'for (const [k, val] of [...n]) if (!val) n.delete(k);' in app   # kein `von=`, `bis=`, `weg_topf=` mehr


# ---------------------------------------------------------------- Fix-Runde 3
def test_runde3_weg_topf_filter_laesst_sich_zuruecksetzen():
    """Sören 26.12.2026: WEG-Filter ist ein Mehrfachfeld (erhöht Topf / mindert Topf / kein WEG-Bezug);
    filterUrl nimmt die Auswahl aus dem Set, alte Links mit topf=1/weg_topf=1 werden abgebildet."""
    app = lies("app.js")
    assert 'if (wegTopf) n.set("weg_topf", "1"); if (topf) n.set("topf", "1");' not in app
    assert 'const w = "weg" in p ? p.weg : (wegSet.size ? [...wegSet].join(",") : "");' in app
    assert 'if (w) n.set("weg", w);' in app
    assert '[["erhoeht", "erhöht Topf"], ["mindert", "mindert Topf"], ["ohne", "kein WEG-Bezug"]]' in app
    assert 'const topfFeld = mehrfachFeld("alle WEG-Relevanz", WEG_WERTE, wegSet, go);' in app
    # alte Links: topf=1 → erhöht + mindert; weg_topf=1 → mindert
    assert 'if (altTopf && !altMindert) { wegSet.add("erhoeht"); wegSet.add("mindert"); }' in app
    assert 'if (altMindert) wegSet.add("mindert");' in app
    # disjunkte Einordnung: Häkchen = mindert, Erhaltungsrücklage/Vorschuss WEG = erhöht, sonst ohne Bezug
    assert 'const wegArt = (x) => x.weg_topf ? "mindert" : topfZufluss(x) ? "erhoeht" : "ohne";' in app


def test_runde3_lademonat_fehler_leert_positionsbox():
    p2 = lies("p2.js")
    catch_block = p2.split("const ladeMonat")[1].split("const mform")[0]
    assert "mpositionen = [];" in catch_block
    assert "mposBox.replaceChildren();      // Fix-Runde 3" in catch_block   # alte Zeilen raus bei jedem Fehler


# ---------------------------------------------------------------- Fix 3: werteliste anlegen
def test_fix3_werteliste_neu_fuer_alle_listen(conn):
    """Vor dem Fix: INSERT mit steuerrelevant=NULL gegen NOT NULL → IntegrityError, falsch als
    „gibt es schon“ gemeldet; Anlegen in jeder Liste außer zahlung_kategorie war kaputt."""
    for liste in ("kontakt_rolle", "vorgang_kategorie", "eintrag_art", "vertrag_art", "zaehler_einheit"):
        e = wl.neu(conn, liste, "Testeintrag Fix 3")
        assert e["liste"] == liste and e["steuerrelevant"] == 1
    # Buchungskategorie: ohne Vorgabe steuerrelevant (Default 1), mit 0 übernommen
    z = wl.neu(conn, "zahlung_kategorie", "Testkategorie Fix 3", gilt_fuer="beide")
    assert z["steuerrelevant"] == 1
    z0 = wl.neu(conn, "zahlung_kategorie", "Testkategorie Fix 3b", gilt_fuer="beide", steuerrelevant=0)
    assert z0["steuerrelevant"] == 0
    # echte Dublette meldet weiterhin den Duplicate-Text (nicht der NOT-NULL-Fehler)
    import pytest
    from app.core import Fehler
    with pytest.raises(Fehler, match="gibt es"):
        wl.neu(conn, "kontakt_rolle", "Testeintrag Fix 3")


# ---------------------------------------------------------------- Fix 4: HTTP-Routen
def test_fix4_http_routen_reichen_steuerrelevant_durch(data_dir):
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as c:
        assert c.post("/api/login", json={"passwort": PW}).status_code == 200
        # anlegen mit Flag 0 über die Route (vor dem Fix kam 1 zurück, das Flag fiel weg)
        r = c.post("/api/wertelisten", json={"liste": "zahlung_kategorie", "text": "Fix4-Kategorie",
                                             "gilt_fuer": "einnahme", "steuerrelevant": 0})
        assert r.status_code == 200, r.text
        e = r.json()
        assert e["steuerrelevant"] == 0 and e["gilt_fuer"] == "einnahme"
        # umschalten über PUT (Admin-Checkbox)
        r = c.put(f"/api/wertelisten/{e['id']}", json={"text": "Fix4-Kategorie", "steuerrelevant": 1})
        assert r.status_code == 200 and r.json()["steuerrelevant"] == 1
        eintraege = c.get("/api/wertelisten").json()["zahlung_kategorie"]
        assert next(x for x in eintraege if x["text"] == "Fix4-Kategorie")["steuerrelevant"] == 1


# ---------------------------------------------------------------- Fix 5 + 6 (Frontend, statisch)
def test_fix5_kontaktfilter_ohne_nur_wenn_allein():
    p2 = lies("p2.js")
    # 0.13.1 (L-50): Kontaktfilter als Dropdown alle/mit/ohne statt Kontakt-ID-Liste;
    # „ohne“ filtert serverseitig über kontakt_id=0, „mit“ clientseitig über istGefiltert
    assert 'const kontakt = q.get("kontakt") || "";' in p2
    assert '${kontakt === "ohne" ? "kontakt_id=0" : ""}' in p2
    assert '(!kontakt || (kontakt === "ohne" ? !v.kontakt_id : !!v.kontakt_id))' in p2
    assert 'einfachFeld("alle Kontakte", [["mit", "mit Kontakt"], ["ohne", "ohne Kontakt"]]' in p2


def test_fix6_ausgabe_hat_eigenes_notizfeld():
    p2 = lies("p2.js")
    assert 'const an = h("input", { placeholder: "optional" })' in p2
    assert "an.value = x.notiz" in p2 and "notiz: an.value" in p2
    assert 'fld("Notiz", an, "voll")' in p2
    # „Vorlage leeren“ leert das Ausgabe-Notizfeld, nicht das Einnahme-Feld
    assert 'rnr.value = ""; an.value = "";' in p2 and "en2.value = \"\"; kat.value" not in p2


# ---------------------------------------------------------------- Fix 7: WEG-Rücklagen-Kachel
def test_fix7_topf_zeilen_zaehler_und_unterzeile(conn):
    from app import auswertung, core
    # Topf-Menge: Rücklage + Vorschuss + Häkchen-Zeile = 3; Hausgeld und normale Ausgabe zählen nicht
    core.zahlung_anlegen(conn, {"verwendung": "Hausgeld", "betrag": "299", "kategorie": "Hausgeld", "steuerart": "Sofort",
                                "datum_zahlung": "2026-05-01", "bezahlt": "ja"})
    core.zahlung_anlegen(conn, {"verwendung": "Reparatur", "betrag": "100", "kategorie": "Reparatur", "steuerart": "Sofort",
                                "datum_zahlung": "2026-05-02", "bezahlt": "ja"})
    core.zahlung_anlegen(conn, {"verwendung": "RL", "betrag": "50", "kategorie": "Erhaltungsrücklage", "steuerart": "keine",
                                 "datum_zahlung": "2026-05-03", "bezahlt": "ja"})
    core.zahlung_anlegen(conn, {"verwendung": "Vorschuss", "betrag": "840", "kategorie": "Vorschuss WEG", "steuerart": "keine",
                                 "datum_zahlung": "2026-05-04", "bezahlt": "ja"})
    core.zahlung_anlegen(conn, {"verwendung": "Anteil", "betrag": "30", "kategorie": "Reparatur", "steuerart": "Sofort",
                                "datum_zahlung": "2026-05-05", "bezahlt": "ja", "weg_topf": True})
    w = auswertung.jahreswerte(conn, 2026)
    assert w["topf_zeilen"] == 3
    # Unterzeile der Kachel nennt den Zähler (Paket §5), nicht mehr nur „Bestand bis Ende …“
    app = lies("app.js")
    assert 'zaehlText(w.topf_zeilen, "Buchung", "Buchungen") + ` im Jahr ${jahr}`' in app   # 0.13.1 (L-03/L-32)


# ---------------------------------------------------------------- Fix 8: Mieteingang-Maske
def test_fix8_api_vertrag_422_bleibt(data_dir):
    """Sören 25.12.: Das Backend darf „Keine Soll-Zeilen“ weiter als Fehler melden (API-Vertrag
    unverändert) — die Erfassungsmaske fragt erst beim Tab-Wechsel nach."""
    from fastapi.testclient import TestClient
    from app import auth
    from app.main import app
    auth.reset_limiter()
    with TestClient(app, base_url="http://testserver") as c:
        assert c.post("/api/login", json={"passwort": PW}).status_code == 200
        o = c.post("/api/objekte", json={"bezeichnung": "Whg 20"}).json()
        k = c.post("/api/kontakte", json={"name": "Krüger, Pascal", "rolle": "Mieter"}).json()
        mv = c.post("/api/mietverhaeltnisse", json={"objekt_id": o["id"], "mieter": [{"kontakt_id": k["id"]}],
                                                    "beginn": "2027-01-01", "grundmiete": "1200", "stellplatz": "50",
                                                    "kueche": "75", "nebenkosten_vz": "180"}).json()
        r = c.get(f"/api/mieteingang/{mv['id']}/2026-12")          # Monat vor Vertragsbeginn
        assert r.status_code == 422 and "Keine Soll-Zeilen" in r.json()["detail"]
        r = c.get(f"/api/mieteingang/{mv['id']}/2027-01")          # erster Vertragsmonat: vier Soll-Zeilen
        assert r.status_code == 200 and len(r.json()["positionen"]) == 4


def test_fix8_frontend_laedt_erst_beim_tab_wechsel():
    p2 = lies("p2.js")
    # kein unbedingtes ladeMonat() beim Öffnen mehr; Laden nur im Tab-Wechsel (zeige)
    assert "if (mvs.length) ladeMonat();" not in p2
    assert 'if (typ.value === "mieteingang" && !mpositionen.length) ladeMonat();' in p2
    # Startmonat = max(heute, Vertragsbeginn); bei mv-Wechsel neu setzen und dann laden
    assert "const startMonatVon = (m) =>" in p2
    assert "mperiode.value = startMonatVon(mvs.find((m) => String(m.id) === mv.value));" in p2
    # „Keine Soll-Zeilen“ im catch als grauer Hinweis, alles andere weiter als Meldung
    assert "mpositionen = [];" in p2
    assert 'if (/^Keine Soll-Zeilen/.test(err.message)) mposBox.replaceChildren(h("p", { class: "muted" }, err.message));' in p2
    assert "else meldung(ergebnis, err.message);" in p2


# ---------------------------------------------------------------- Fix 9: Einnahme-Kategorie Pflicht
def test_fix9_einnahme_kategorie_required():
    p2 = lies("p2.js")
    assert 'const ekat = h("select", { required: true }, opts(EKAT.length ? EKAT : vs.kategorien_einnahme, "", "– bitte wählen –"))' in p2


# ---------------------------------------------------------------- Nachtrag 4: Positionszeile wie p6
def test_nachtrag4_mieteingang_positionen_akzeptiert_und_grund():
    """Nachtrag 4 (Sören 25.12.): die Maske in „Buchung erfassen“ bucht über denselben Weg wie
    „Mieteingang bestätigen“ — je Position „Differenz akzeptieren (Soll = gezahlt)“ und Grund,
    und beides geht an /mieteingang/bestaetigen (akzeptiert, grund)."""
    p2, p6 = lies("p2.js"), lies("p6.js")
    maske = p2.split("// --- Mieteingang")[1].split("// --- Ausgabe")[0]
    assert "turnusPosition({" in maske
    assert 'const akzeptiert = h("input", { type: "checkbox" });' in maske
    assert "akzeptiert: x.akzeptiert.checked ? 1 : 0, grund: x.pgrund.value" in maske
    # 1.0.10 (A-231): Haken-Label und Grund-Feld kommen aus dem gemeinsamen Positionsblock in p6.js
    assert '" Differenz akzeptieren (Soll = gezahlt)"' in p6
    assert 'placeholder: "z. B. Mietminderung, Teilzahlung"' in maske
