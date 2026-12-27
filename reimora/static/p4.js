"use strict";
// Reimora P4 — Daten: Mietverhältnisse, Objekte, Kontakte, Handwerker (Listen mit Filter, Detailseiten, Anlegen/Pflegen).
// Handwerker sind Kontakte mit der Rolle „Handwerker“ (gleiche Datensätze, eigene Ansicht).
// A-106 (0.11.0): Rollen kommen aus der Werteliste (alphabetisch); verglichen wird der Schlüssel
const rollenTexte = () => (state.wertelisten?.kontakt_rolle || []).map((x) => x.text);
const istHandwerker = (k) => k.rolle_schluessel === "handwerker";
const euro = (cent) => (cent / 100).toLocaleString("de-DE", { minimumFractionDigits: 2 }) + " €";
const initiale = (s) => {
  const teile = String(s || "").trim().split(/[\s,]+/).filter(Boolean);
  const b = teile.slice(0, 2).map((t) => t[0]).join("").toUpperCase();
  return b || "?";
};
const avatar = (s) => h("span", { class: "avatar" }, initiale(s));
const mvTag = (m) => h("span", { class: "tag" + (m.status === "aktiv" || (!m.status && m.aktiv) ? " blau" : "") },
  m.status || (m.aktiv ? "aktiv" : "beendet"));
const kv = (rows) => h("dl", { class: "kv" }, rows.filter(([, v]) => v !== null && v !== undefined && v !== "").flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
const leer = (s) => { s = (s || "").trim(); return s === "" ? null : s; };
// 1.0.0 (WP3): gemeinsame Bausteine — Leertext „Keine.“ und Klappzeile für Erfassen/Bearbeiten
const leerText = () => h("p", { class: "muted" }, "Keine.");
const bearbeitenKlapp = (titel, formular) => h("details", { class: "aktion" }, h("summary", {}, titel), formular);

const DATEN_TITEL = { mietverhaeltnisse: "Mietverhältnisse", objekte: "Objekte", kontakte: "Kontakte", handwerker: "Handwerker", wege: "WEG" };
// 0.13.1 (L-02): jede Unterseite bekommt ihre eigene kurze Unterzeile statt fünfmal „Stammdaten der Vermietung“
const DATEN_UNTERZEILE = { mietverhaeltnisse: "Mietverträge, Mieter und Soll-Zeilen", objekte: "Wohnung, Stellplatz, Küche — Stammdaten und AfA",
  kontakte: "Ansprechpartner und Rollen", handwerker: "Kontakte mit Rolle Handwerker", wege: "WEG-Abrechnungen und Rücklagen" };

const NEU_TEXT = { mietverhaeltnisse: "Mietverhältnis erfassen", objekte: "Objekt erfassen", kontakte: "Kontakt erfassen", handwerker: "Handwerker erfassen", wege: "WEG erfassen" };   // 0.13.1 (L-13): einheitlich „… erfassen“

// Anlegeformular auf den Daten-Listen: öffnet über die Titel-Aktion (`?neu=1`), „Abbrechen“ setzt den Parameter zurück;
// ohne Datensätze steht das Formular von selbst da. W3 (A-107): Abbrechen fragt nach, wenn Felder geändert wurden.
function neuPanel(seite, titel, form, offen) {
  if (!offen.neu && !offen.leer) return null;
  return h("section", { class: "neu-panel" }, h("div", { class: "listHead" }, h("h2", {}, titel),
    offen.neu ? abbrechenLink(form, formSchnappschuss(form), "#/daten/" + seite) : null), form);
}
const fokusErstesFeld = (el) => el && el.querySelector("input,select,textarea")?.focus();

// Bereichs-Übersicht „Daten“ (U-19/A1): Einstieg mobil, wenn die Seitenleiste fehlt.
// W9: Suche/Admin stehen jetzt oben im Kopf (Lupe/Zahnrad) — die zwei Knöpfe hier entfallen.
async function datenUebersicht() {
  const box = h("div");
  rahmen("daten", box, "Daten", null, null, "Stammdaten der Vermietung");
  box.replaceChildren(
    h("div", { class: "daten-kacheln" }, DATEN_SEITEN.map(([id, name, ico]) =>
      h("a", { class: "card card-link daten-kachel", href: "#/daten/" + id }, icon(ico), h("span", { class: "v" }, name)))));
}

async function viewDaten(seite) {
  if (!seite) return datenUebersicht();               // #/daten ohne Unterseite → Übersicht (U-19/A1)
  if (!DATEN_TITEL[seite]) { location.replace("#/daten/mietverhaeltnisse"); return; }
  const box = h("div"); const neu = hashQuery().get("neu") === "1";
  rahmen("daten", box, DATEN_TITEL[seite], seite, h("a", { class: "title-action", href: `#/daten/${seite}?neu=1` }, NEU_TEXT[seite]), DATEN_UNTERZEILE[seite]);   // 0.13.1 (L-02)
  await guard(box, async () => {
    if (seite === "mietverhaeltnisse") await datenMietverhaeltnisse(box, neu);
    else if (seite === "objekte") await datenObjekte(box, neu);
    else if (seite === "wege") await datenWege(box, neu);
    else await datenKontakte(box, seite === "handwerker", neu);
    if (neu) fokusErstesFeld(box.querySelector(".neu-panel"));
  });
}

// ---------------------------------------------------------------- Mietverhältnisse
async function datenMietverhaeltnisse(box, neu) {
  await ladeWertelisten();
  const [mvs, kontakte, objekte] = await Promise.all([api("/mietverhaeltnisse"), api("/kontakte"), api("/objekte")]);
  const msg = h("div");
  const heute = lokalHeute();
  const aktiv = (m) => m.beginn <= heute && (!m.ende || m.ende >= heute);
  mvs.sort((a, b) => (aktiv(b) - aktiv(a)) || b.beginn.localeCompare(a.beginn));
  const zeile = (m) => h("a", { class: "item mit-av", href: "#/mietverhaeltnis/" + m.id }, avatar(m.mieter), h("div", { class: "t" }, m.mieter || "(ohne Mieter)"),
    h("div", { class: "s" }, `${m.objekt} · ab ${fmtD(m.beginn)}${m.ende ? " bis " + fmtD(m.ende) : ""} · ${m.personen.length} Personen`),
    h("div", { class: "b" }, h("span", { class: "tag" + (aktiv(m) ? " blau" : "") }, aktiv(m) ? "aktiv" : m.beginn > heute ? "künftig" : "beendet")));
  box.replaceChildren(msg,
    neuPanel("mietverhaeltnisse", "Neues Mietverhältnis", objekte.length && kontakte.length ? mvForm(kontakte, objekte, msg) : h("p", { class: "muted" }, "Zuerst ein Objekt und mindestens einen Kontakt (Rolle Mieter) anlegen."), { neu, leer: !mvs.length }),
    filterListe(mvs, zeile, (m) => [m.mieter, ...m.mieter_namen, m.objekt, ...m.personen.map((p) => p.name), m.beginn, m.ende, m.notiz].filter(Boolean).join(" "), "Keine Mietverhältnisse.", undefined, "Suche"));
}

// ---------------------------------------------------------------- Objekte
function objektFelder(o) {
  o = o || {};
  const typ = h("select", {}, opts(["vermietet", "selbstgenutzt"], o.typ || "vermietet"));
  const b = h("input", { required: true, placeholder: "z. B. Wohnung 12", value: o.bezeichnung || "" }), ei = h("input", { value: o.einheit || "" }), ad = h("input", { value: o.adresse || "" });
  const sp = h("input", { value: o.stellplatz || "" }), ke = h("input", { value: o.keller || "" }), no = h("textarea", { rows: 3 }, o.notiz || "");
  // 0.12.0: optionale Steuerangaben (immer sichtbar; Pflichtregeln prüft das Backend)
  const bw = h("input", { inputmode: "decimal", placeholder: "z. B. 15.710,31", value: o.bodenwert_cent ? cents(o.bodenwert_cent) : "" });
  const ab = h("input", { type: "month", value: o.afa_beginn || "" });
  const am = h("select", {}, opts([["", "keine AfA"], ["linear", "linear (3 %)"], ["degressiv", "degressiv (5 % Restwert)"]], o.afa_methode || ""));
  // 1.0.0 (WP5): Wechseljahr nur bei degressiver AfA sichtbar, dort Pflicht; Vorschlag aus o.steuer
  const wj = h("input", { type: "number", min: 1980, max: 2100, placeholder: "z. B. 2041", value: o.afa_wechsel_jahr || "" });
  const wjFeld = fld("Wechseljahr linear (Pflicht bei degressiv)", wj);
  const syncWj = () => {
    const deg = am.value === "degressiv";
    wjFeld.hidden = !deg; wj.required = deg;
    if (deg && !wj.value) wj.value = o.steuer?.empfohlenes_wechsel_jahr || 2041;   // Vorschlag
    if (!deg) wj.value = "";
  };
  am.addEventListener("change", syncWj);
  syncWj();
  const werte = () => ({ typ: typ.value, bezeichnung: b.value, einheit: leer(ei.value), adresse: leer(ad.value), stellplatz: leer(sp.value), keller: leer(ke.value), notiz: leer(no.value),
    bodenwert: leer(bw.value), afa_beginn: leer(ab.value), afa_methode: leer(am.value), afa_wechsel_jahr: leer(String(wj.value)) });
  return { werte, felder: [fld("Bezeichnung", b), fld("Art", typ), fld("Einheit", ei), fld("Adresse", ad, "voll"), fld("Stellplatz", sp), fld("Keller", ke), fld("Notiz", no, "voll"),
    h("div", { class: "voll" }, h("strong", {}, "Steuer (optional)")),
    fld("Bodenwert €", bw), fld("AfA-Beginn", ab), fld("AfA-Methode", am), wjFeld] };
}

async function datenObjekte(box, neu) {
  const objekte = await api("/objekte"); const msg = h("div");
  const f = objektFelder();
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try { const o = await api("/objekte", { json: f.werte() }); objektLabelPromise = null; location.hash = "#/objekt/" + o.id; } catch (err) { meldung(msg, err.message); }
  } }, ...f.felder, h("div", { class: "voll" }, h("button", { type: "submit" }, "Objekt anlegen")), msg);
  const zeile = (o) => h("a", { class: "item mit-av", href: "#/objekt/" + o.id }, avatar(o.bezeichnung), h("div", { class: "t" }, o.bezeichnung),
    h("div", { class: "s" }, [o.einheit, o.adresse, o.stellplatz && "Stellplatz " + o.stellplatz, o.keller && "Keller " + o.keller].filter(Boolean).join(" · ")), h("div", { class: "b" }, h("span", { class: "tag" }, o.typ)));
  box.replaceChildren(neuPanel("objekte", "Neues Objekt", form, { neu, leer: !objekte.length }),
    filterListe(objekte, zeile, (o) => [o.bezeichnung, o.einheit, o.adresse, o.stellplatz, o.keller, o.notiz, o.typ].filter(Boolean).join(" "), "Keine Objekte.", undefined, "Suche"));
}

async function viewObjekt(id) {
  // 0.13.1 (L-10): „Objekt löschen“ oben rechts in der Titelzeile
  const aktionen = h("div", { class: "row aktionen" });
  const box = h("div"); rahmen("daten", box, "Objekt", "objekte", aktionen, "…", "");   // 0.13.0: Titel/Untertitel kommen unten
  await guard(box, async () => {
    const [o, kontakte, vopt] = await Promise.all([api("/objekte/" + id), api("/kontakte"), api("/vorgaenge/optionen")]); const msg = h("div");
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = o.bezeichnung;
    if (unterEl) unterEl.textContent = o.typ || "";   // 1.0.0 (WP5): Untertitel = Art statt Adresse
    aktionen.replaceChildren(h("button", { class: "sek gefahr", type: "button", onclick: () => loesche("objekt", id, `Objekt „${o.bezeichnung}“`, () => { location.hash = "#/daten/objekte"; }, msg) }, "Objekt löschen"));
    const neu = () => viewObjekt(id);
    const f = objektFelder(o);
    const grund = h("input", { placeholder: "optional: Begründung" });
    const form = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try { await api("/objekte/" + id, { method: "PUT", json: { ...f.werte(), grund: grund.value } }); objektLabelPromise = null; viewObjekt(id); } catch (err) { meldung(msg, err.message); }
    } }, ...f.felder, fld("Begründung", grund, "voll"), h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
      abbrechenPlatz(() => form, () => form.closest("details")?.removeAttribute("open"))), msg);   // W3 (0.12.0: TDZ-Fix)
    const s = o.steuer || null;
    // 1.0.0 (WP5): Steuerblock nur Tabelle + Hinweise — die Angaben stehen oben in den Eckdaten
    const steuerBlock = !s ? null : h("section", {},
      h("h2", {}, "Steuer (AfA)"),
      // 0.13.1 (L-66/Q-8): AfA-Reihe als Tabelle mit Spalten Jahr · AfA Wohnung · AfA Küche · Restwert · Hinweis
      s.reihe.length ? h("table", { class: "afa-tabelle", tabindex: "0", "aria-label": "AfA-Tabelle, seitlich scrollbar" },
        h("thead", {}, h("tr", {}, h("th", {}, "Jahr"), h("th", {}, "AfA Wohnung"), h("th", {}, "AfA Küche"), h("th", {}, "Restwert"), h("th", {}, "Hinweis"))),
        h("tbody", {}, s.reihe.map((r) => h("tr", {},
          h("td", {}, String(r.jahr)), h("td", {}, euro(r.afa_wohnung_cent)), h("td", {}, euro(r.afa_kueche_cent)),
          h("td", {}, euro(r.restwert_cent)), h("td", {}, r.hinweis || ""))))) : null,
      s.afa_wechsel_jahr == null && s.empfohlenes_wechsel_jahr ? h("p", { class: "muted" }, `Wechsel auf linear lohnt ab ${s.empfohlenes_wechsel_jahr}.`) : null,
      s.kuechen_basis_cent > 0 && s.reihe.some((r) => r.afa_kueche_cent > 0)
        ? h("p", { class: "muted" }, "Küche: AfA beginnt mit der Zahlung (vereinbarte Regel) — Nutzungsbeginn ggf. mit dem Steuerberater abgleichen.") : null,
      s.kuechen_basis_cent > 0 && !s.reihe.some((r) => r.afa_kueche_cent > 0)
        ? h("p", { class: "muted" }, "Küche: AfA beginnt mit der Zahlung.") : null);
    // 0.13.1 (L-11/L-69): Info-Karte mit den Stammdaten vor dem Bearbeiten;
    // 1.0.0 (WP5): ohne „Bezeichnung“ (Titel), Steuerangaben ans Ende — Reihenfolge wie im Entwurf
    box.replaceChildren(h("a", { href: "#/daten/objekte" }, "← Objekte"),
      kv([["Art", o.typ], ["Einheit", o.einheit], ["Adresse", o.adresse],
        ["Stellplatz", o.stellplatz], ["Keller", o.keller], ["Notiz", o.notiz],
        ["Bodenwert", s?.bodenwert_cent != null ? euro(s.bodenwert_cent) : null],
        ["AfA-Beginn", s?.afa_beginn || null],
        ["AfA-Methode", s?.afa_methode === "linear" ? "linear (3 %)" : s?.afa_methode === "degressiv" ? "degressiv (5 % Restwert)" : null],
        ["Wechseljahr linear", s?.afa_wechsel_jahr ? String(s.afa_wechsel_jahr) : null]]),
      bearbeitenKlapp("Bearbeiten", form),
      h("h2", {}, "Mietverhältnisse"), o.mietverhaeltnisse.length ? h("div", { class: "liste" }, o.mietverhaeltnisse.map((m) => h("a", { class: "item", href: "#/mietverhaeltnis/" + m.id },
        h("div", { class: "t" }, m.mieter || "(ohne Mieter)"), h("div", { class: "s" }, `ab ${fmtD(m.beginn)}${m.ende ? " bis " + fmtD(m.ende) : ""}`), h("div", { class: "b" }, mvTag(m)))))
        : leerText(),
      chronikBlock(o.ereignisse, { objekt_id: id }, neu),
      ticketBereich(o.tickets, ticketForm(vopt, kontakte)),
      zaehlerBlock(o, neu),
      darlehenBlock(o, kontakte, neu), vertragBlock(o, kontakte, neu),
      steuerBlock,
      await verlaufBlock("objekt", id));   // 0.13.1 (L-10): Löschen steht oben rechts
    springeZuEintrag();
  });
}

// ---------------------------------------------------------------- Kontakte / Handwerker
function kontaktFelder(k, rolleVor) {
  k = k || {};
  const rollen = rollenTexte().length ? rollenTexte() : ["Sonstiges"];
  const n = h("input", { required: true, value: k.name || "" }), r = h("select", {}, opts(rollen, k.rolle || rolleVor || "Mieter"));
  const em = h("input", { type: "email", value: k.email || "" }), te = h("input", { type: "tel", value: k.telefon || "" }), ad = h("input", { value: k.adresse || "" }), no = h("textarea", { rows: 3 }, k.notiz || "");
  const werte = () => ({ name: n.value, rolle: r.value, email: leer(em.value), telefon: leer(te.value), adresse: leer(ad.value), notiz: leer(no.value) });
  return { werte, felder: [fld("Name", n), fld("Rolle", r), fld("E-Mail", em), fld("Telefon", te), fld("Adresse", ad, "voll"), fld("Notiz", no, "voll")] };
}

async function datenKontakte(box, nurHandwerker, neu) {
  await ladeWertelisten();
  const alle = await api("/kontakte"); const msg = h("div");
  const daten = nurHandwerker ? alle.filter(istHandwerker) : alle;       // A-106: Schlüssel, nicht der Text
  const f = kontaktFelder(null, nurHandwerker ? "Handwerker" : null);
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try { const k = await api("/kontakte", { json: f.werte() }); location.hash = "#/kontakt/" + k.id + (nurHandwerker ? "?von=handwerker" : ""); } catch (err) { meldung(msg, err.message); }
  } }, ...f.felder, h("div", { class: "voll" }, h("button", { type: "submit" }, nurHandwerker ? "Handwerker anlegen" : "Kontakt anlegen")), msg);
  const zeile = (k) => h("a", { class: "item mit-av", href: `#/kontakt/${k.id}${nurHandwerker ? "?von=handwerker" : ""}` }, avatar(k.name), h("div", { class: "t" }, k.name),
    h("div", { class: "s" }, [h("span", { class: "tag" }, k.rolle), [k.email, k.telefon].filter(Boolean).join(" · ")]), h("div", { class: "b" }, ""));
  // Kontakte: zusätzlich Rollenfilter
  let liste;
  if (nurHandwerker) liste = filterListe(daten, zeile, (k) => [k.name, k.email, k.telefon, k.adresse, k.notiz].filter(Boolean).join(" "), "Keine Handwerker.", undefined, "Suche");
  else {
    // Mehrfachfilter Rolle (U-22/A8): Häkchen-Liste, ODER innerhalb der Auswahl
    const rolleSet = new Set();
    const platz = h("div");
    const baue = () => platz.replaceChildren(filterListe(rolleSet.size ? daten.filter((k) => rolleSet.has(k.rolle)) : daten, zeile,
      (k) => [k.name, k.rolle, k.email, k.telefon, k.adresse, k.notiz].filter(Boolean).join(" "), "Keine Kontakte.", undefined, "Suche"));
    liste = h("div", {}, h("div", { class: "row" }, mehrfachFeld("alle Rollen", rollenTexte().map((r) => [r, r]), rolleSet, baue)), platz);
    baue();
  }
  box.replaceChildren(neuPanel(nurHandwerker ? "handwerker" : "kontakte", nurHandwerker ? "Neuer Handwerker" : "Neuer Kontakt", form, { neu, leer: !daten.length }), liste);
}

async function viewKontakt(id) {
  const von = hashQuery().get("von") === "handwerker" ? "handwerker" : "kontakte";
  // 0.13.1 (L-10): „Kontakt löschen“ oben rechts in der Titelzeile
  const aktionen = h("div", { class: "row aktionen" });
  const box = h("div"); rahmen("daten", box, "Kontakt", von, aktionen, "…", "");   // 0.13.0: Titel/Untertitel kommen unten
  await guard(box, async () => {
    const [k, vopt, kontakte] = await Promise.all([api("/kontakte/" + id), api("/vorgaenge/optionen"), api("/kontakte")]); const msg = h("div");
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = k.name;
    if (unterEl) unterEl.textContent = k.rolle || "";   // 0.13.0: Titel = Name, Untertitel = Rolle
    aktionen.replaceChildren(h("button", { class: "sek gefahr", type: "button", onclick: () => loesche("kontakt", id, `Kontakt „${k.name}“`, () => { location.hash = "#/daten/" + von; }, msg) }, "Kontakt löschen"));
    const f = kontaktFelder(k);
    const grund = h("input", { placeholder: "optional: Begründung" });
    const form = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try { await api("/kontakte/" + id, { method: "PUT", json: { ...f.werte(), grund: grund.value } }); viewKontakt(id); } catch (err) { meldung(msg, err.message); }
    } }, ...f.felder, fld("Begründung", grund, "voll"), h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
      abbrechenPlatz(() => form, () => form.closest("details")?.removeAttribute("open"))), msg);   // W3 (0.12.0: TDZ-Fix)
    box.replaceChildren(h("a", { href: "#/daten/" + von }, "← " + DATEN_TITEL[von]),
      kv([["Rolle", k.rolle], ["E-Mail", k.email], ["Telefon", k.telefon], ["Adresse", k.adresse], ["Notiz", k.notiz]]),   // 0.13.1 (L-11/L-69): Info-Karte vor dem Bearbeiten
      bearbeitenKlapp("Bearbeiten", form),
      h("h2", {}, "Mietverhältnisse"), k.mietverhaeltnisse.length ? h("div", { class: "liste" }, k.mietverhaeltnisse.map((m) => h("a", { class: "item", href: "#/mietverhaeltnis/" + m.id },
        h("div", { class: "t" }, `${m.mieter} · ${m.objekt}`), h("div", { class: "s" }, `ab ${fmtD(m.beginn)}${m.ende ? " bis " + fmtD(m.ende) : ""}`), h("div", { class: "b" }, mvTag(m)))))
        : leerText(),
      ticketBereich(k.tickets, ticketForm(vopt, kontakte, id)),
      await verlaufBlock("kontakt", id));   // 0.13.1 (L-10): Löschen steht oben rechts
  });
}

// ---------------------------------------------------------------- Mietverhältnis anlegen / Detail
function mvForm(kontakte, objekte, msg) {
  const obj = h("select", {}, opts(objekte.map((o) => [o.id, o.bezeichnung]))), beginn = h("input", { type: "date", required: true }), ende = h("input", { type: "date" });
  const gm = h("input", { inputmode: "decimal", placeholder: "Grundmiete" }), sp = h("input", { inputmode: "decimal", placeholder: "Stellplatz" }), ku = h("input", { inputmode: "decimal", placeholder: "Küche" }),
    nk = h("input", { inputmode: "decimal", placeholder: "Nebenkosten" }), ka = h("input", { inputmode: "decimal", placeholder: "Kaution" });
  const ft = h("input", { type: "number", min: 1, max: 28, value: 1, placeholder: "1–28", required: true });   // W0: Vorbelegung 1, keine Admin-Einstellung mehr
  const mieterBox = h("div", { class: "voll" }), mitBox = h("div", { class: "voll" });
  // 1.0.0 (WP4b): Mieter/Mitbewohner immer über einen Kontakt (oder „+ Neuer Kontakt …“ mit Namen)
  const kontaktSelect = () => {
    const s = h("select", {}, opts(kontakte.map((k) => [k.id, `${k.name} (${k.rolle})`]), "", "– Kontakt wählen –"));
    s.append(h("option", { value: "neu" }, "+", " Neuer Kontakt …"));
    return s;
  };
  const entfernenKnopf = (label) => h("button", { type: "button", class: "sek", "aria-label": label, onclick: (e) => e.target.closest(".row").remove() }, icon("close"));
  const addMieter = () => {
    const s = kontaktSelect(), name = h("input", { class: "neu-name", placeholder: "Neuer Kontakt Name", hidden: true });
    s.addEventListener("change", () => { name.hidden = s.value !== "neu"; if (s.value !== "neu") name.value = ""; });
    mieterBox.append(h("div", { class: "row mieter" }, s, name, entfernenKnopf("Mieter entfernen")));
  };
  const addMit = () => {
    const s = kontaktSelect(), name = h("input", { class: "neu-name", placeholder: "Neuer Kontakt Name", hidden: true });
    s.addEventListener("change", () => { name.hidden = s.value !== "neu"; if (s.value !== "neu") name.value = ""; });
    mitBox.append(h("div", { class: "row mit" }, s, name, h("input", { placeholder: "Verhältnis (Partner, Kind …)", class: "v" }), entfernenKnopf("Mitbewohner entfernen")));
  };
  const liesZeilen = (box, mit) => [...box.querySelectorAll(".row")].map((r) => ({ sel: r.querySelector("select").value, name: r.querySelector(".neu-name").value.trim(), verh: mit ? r.querySelector(".v").value.trim() : "" }));
  addMieter();
  return h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    const mieter = [], mitbewohner = [];
    for (const r of liesZeilen(mieterBox)) {          // leere Zeilen filtern
      if (!r.sel) continue;
      if (r.sel === "neu" && !r.name) { meldung(msg, "Name des neuen Kontakts fehlt."); return; }
      mieter.push(r.sel === "neu" ? { name: r.name } : { kontakt_id: +r.sel });
    }
    for (const r of liesZeilen(mitBox, true)) {
      if (!r.sel && !r.verh) continue;
      if (!r.sel) { meldung(msg, "Kontakt für den Mitbewohner fehlt."); return; }
      if (r.sel === "neu" && !r.name) { meldung(msg, "Name des neuen Kontakts fehlt."); return; }
      if (!r.verh) { meldung(msg, "Verhältnis fehlt (z. B. Kind, Partner)."); return; }
      mitbewohner.push(r.sel === "neu" ? { name: r.name, verhaeltnis: r.verh } : { kontakt_id: +r.sel, verhaeltnis: r.verh });
    }
    try { const m = await api("/mietverhaeltnisse", { json: { objekt_id: +obj.value, beginn: beginn.value, ende: ende.value, grundmiete: gm.value, stellplatz: sp.value, kueche: ku.value, nebenkosten_vz: nk.value, kaution: ka.value, faellig_tag: +ft.value, mieter, mitbewohner } }); objektLabelPromise = null; location.hash = "#/mietverhaeltnis/" + m.id; }
    catch (err) { meldung(msg, err.message); }
  } }, fld("Objekt", obj, "voll"), fld("Beginn", beginn), fld("Ende (optional)", ende), fld("Grundmiete €", gm), fld("Stellplatz €", sp), fld("Küche €", ku), fld("Nebenkosten €", nk), fld("Kaution €", ka), fld("Miete fällig am (1–28)", ft),
    h("div", { class: "voll" }, h("strong", {}, "Mieter"), " (gleichberechtigt, je ein Kontakt) ", h("button", { type: "button", class: "sek", onclick: addMieter }, "Mieter hinzufügen"), mieterBox),
    h("div", { class: "voll" }, h("strong", {}, "Mitbewohner"), " (Kontakt + Verhältnis) ", h("button", { type: "button", class: "sek", onclick: addMit }, "Mitbewohner hinzufügen"), mitBox),
    h("div", { class: "voll" }, h("p", { class: "muted" }, "Neue Kontakte werden beim Anlegen mit der Rolle Mieter bzw. Sonstiges erstellt."),
      h("button", { type: "submit" }, "Mietverhältnis anlegen")));
}


const cents = (c) => (c / 100).toFixed(2).replace(".", ",");

async function viewMietverhaeltnis(id) {
  // 0.13.1 (L-10): „Mietverhältnis löschen“ oben rechts in der Titelzeile
  const aktionen = h("div", { class: "row aktionen" });
  const box = h("div"); rahmen("daten", box, "Mietverhältnis", "mietverhaeltnisse", aktionen, "…", "");
  await guard(box, async () => {
    const [m, a, kontakte, vopt] = await Promise.all([api("/mietverhaeltnisse/" + id), api(`/mietverhaeltnisse/${id}/abgleich`), api("/kontakte"), api("/vorgaenge/optionen")]);
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = m.mieter || "Mietverhältnis";
    if (unterEl) unterEl.textContent = m.objekt || "";   // 0.13.0: Titel = Mietername(n), Untertitel = Objekt
    const objekt = await api("/objekte/" + m.objekt_id);          // Zähler des Objekts für die Zählerstände
    const msg = h("div");
    aktionen.replaceChildren(h("button", { class: "sek gefahr", type: "button", onclick: () => loesche("mietverhaeltnis", id, `Mietverhältnis ${m.mieter} · ${m.objekt}`, () => { location.hash = "#/daten/mietverhaeltnisse"; }, msg) }, "Mietverhältnis löschen"));
    const neu = () => viewMietverhaeltnis(id);
    const ersterMieter = (m.personen.find((p) => p.rolle === "Mieter") || {}).kontakt_id;
    // 0.13.1 (Q-5/L-01): Statusbegriffe wie in den Buchungen — Beglichen / Unbezahlt (teilweise bezahlt) / Unbezahlt
    const sollStatusText = (z) => z.status === "bezahlt" ? "Beglichen" : z.status === "teilbezahlt" ? "Unbezahlt (teilweise bezahlt)" : "Unbezahlt";
    // 1.0.0 (WP4b): Monatszeilen sind reine Leszeilen — „ändern“/„löschen“ entfallen
    const sollZeile = (z) => h("div", { class: "item" }, h("div", { class: "t" }, `${fmtP(z.periode)} ${z.art}`),
      h("div", { class: "s" }, [h("span", { class: "tag" + (z.status === "bezahlt" ? "" : z.mahnreif ? " rot" : " gelb") }, sollStatusText(z)), `fällig ${fmtD(z.faellig)}`]),
      h("div", { class: "b" }, euro(z.soll_cent)));
    // Vertragsdaten ändern
    const beginn = h("input", { type: "date", value: m.beginn, required: true }), ende = h("input", { type: "date", value: m.ende || "" });
    const kaution = h("input", { inputmode: "decimal", value: m.kaution_cent ? cents(m.kaution_cent) : "" }), kanl = h("input", { value: m.kaution_anlage || "" });
    const ftag = h("input", { type: "number", min: 1, max: 28, value: m.faellig_tag }), notiz = h("textarea", { rows: 3 }, m.notiz || "");
    const grund = h("input", { placeholder: "optional: Begründung" });
    let bearb = null;   // 1.0.0 (WP4b): Bearbeiten-Klappzeile, im Entwurf offen; „Fällig am“ öffnet sie
    // Eckdaten: Mieten aus m.miete_aktuell (aktuell gültig), Zusatz „(ab MM.JJJJ)“, wenn die letzte Anpassung schon gilt
    const j = m.miete_aktuell;
    const giltAnp = (m.anpassungen || []).filter((x) => x.ab_monat <= lokalHeute().slice(0, 7)).pop();
    const zusatz = giltAnp ? " (ab " + fmtP(giltAnp.ab_monat) + ")" : "";
    const miete = (c) => c ? euro(c) + zusatz : null;
    const mitSep = (arr) => arr.flatMap((el, i) => i ? [", ", el] : []);
    const eckdaten = kv([
      ["Objekt", h("a", { href: "#/objekt/" + m.objekt_id }, m.objekt)],
      ["Beginn", fmtD(m.beginn)], ["Ende", fmtD(m.ende) || "offen"],
      ["Fällig am", h("button", { class: "link", type: "button", title: "Fälligkeitstag ändern", onclick: () => { bearb.setAttribute("open", ""); ftag.focus(); } }, m.faellig_tag + ". des Monats")],
      ["Grundmiete", miete(j.grundmiete_cent)], ["Stellplatz", miete(j.stellplatz_cent)], ["Küche", miete(j.kueche_cent)], ["Nebenkosten", miete(j.nebenkosten_vz_cent)],
      ["Kaution", m.kaution_cent ? euro(m.kaution_cent) : null],
      ["Kaution angelegt bei", m.kaution_anlage || null],
      ["Notiz", m.notiz || null],
      ["Mieter", mitSep(m.personen.filter((p) => p.rolle === "Mieter")
        .map((p) => p.kontakt_id ? h("a", { href: "#/kontakt/" + p.kontakt_id }, p.name) : p.name))],
      ["Mitbewohner", m.personen.filter((p) => p.rolle === "Mitbewohner")
        .map((p) => p.verhaeltnis ? `${p.name} (${p.verhaeltnis})` : p.name).join(", ")]]);
    // ---- Personen im Bearbeiten-Formular: Änderungen und neue Zeilen sammeln, gesendet wird alles mit „Speichern“
    const original = new Map(m.personen.map((p) => [p.id, p]));
    const personen = m.personen.map((p) => ({ ...p }));   // Arbeitskopien — inline „ändern“ schreibt hierher
    const neuPersonen = [];                                // { rolle, kontakt_id?, name?, verhaeltnis?, anzeige }
    const platz = h("div", { class: "liste" });
    const entfernKnopf = (p) => h("button", { class: "sek", type: "button", onclick: async () => {
      const b = await bestaetigen(`${p.name} entfernen?`, { grund: true, ok: "Entfernen", gefahr: true }); if (!b) return;
      try { await api(`/mietverhaeltnisse/${id}/personen/${p.id}?grund=${encodeURIComponent(b.grund)}`, { method: "DELETE" }); viewMietverhaeltnis(id); } catch (e) { meldung(msg, e.message); }
    } }, "entfernen");
    const personZeile = (p) => h("div", { class: "item" },
      h("div", { class: "t" }, [h("span", { class: "tag" }, p.rolle), " ", p.kontakt_id ? h("a", { href: "#/kontakt/" + p.kontakt_id }, p.name) : p.name]),
      h("div", { class: "s" }, [p.verhaeltnis, p.email, p.telefon].filter(Boolean).join(" · ")),
      h("div", { class: "b" }, h("button", { class: "sek", type: "button", onclick: async (e) => { const f = await personFormular(p); if (f) e.target.closest(".item").replaceWith(f); } }, "ändern"), " ", entfernKnopf(p)));
    const neuZeile = (np, i) => h("div", { class: "item" },
      h("div", { class: "t" }, [h("span", { class: "tag" }, np.rolle), " ", np.anzeige, " ", h("span", { class: "muted" }, "(wird mit Speichern angelegt)")]),
      h("div", { class: "b" }, h("button", { class: "sek", type: "button", onclick: () => { neuPersonen.splice(i, 1); zeichnePersonen(); } }, "entfernen")));
    const zeichnePersonen = () => platz.replaceChildren(...personen.map(personZeile), ...neuPersonen.map(neuZeile));
    // Inline-„ändern“ (Muster standBearbeiten): Felder füllen, Speichern schreibt zurück in die Arbeitskopie.
    // Kontaktfelder gelten für Mieter UND Mitbewohner mit verknüpftem Kontakt (der Name kommt aus dem Kontakt).
    const personFormular = async (p) => {
      const fmsg = h("div");
      const hatKontakt = !!p.kontakt_id;
      if (hatKontakt && !p.kontaktBasis) {
        const k = await api("/kontakte/" + p.kontakt_id).catch(() => null);   // Adresse/Notiz stehen nur am Kontakt
        if (!k) { meldung(msg, `Kontakt #${p.kontakt_id} konnte nicht geladen werden.`); return null; }
        p.kontaktBasis = { name: k.name, email: k.email || "", telefon: k.telefon || "", adresse: k.adresse || "", notiz: k.notiz || "" };
      }
      const kq = (p.aenderung && p.aenderung.kontakt) || p.kontaktBasis || null;   // offene Änderung zuerst zeigen
      const verh = h("input", { value: p.verhaeltnis || "", required: p.rolle === "Mitbewohner" });
      const felder = [];
      const kname = h("input", { required: true, value: kq ? kq.name : (p.name || "") });
      const kemail = hatKontakt ? h("input", { type: "email", value: kq?.email || "" }) : null;
      const ktel = hatKontakt ? h("input", { type: "tel", value: kq?.telefon || "" }) : null;
      const kadr = hatKontakt ? h("input", { value: kq?.adresse || "" }) : null;
      const knotiz = hatKontakt ? h("textarea", { rows: 2 }, kq?.notiz || "") : null;
      const einzug = p.rolle === "Mitbewohner" ? h("input", { type: "date", value: p.aenderung?.einzug ?? (p.einzug || "") }) : null;
      const auszug = p.rolle === "Mitbewohner" ? h("input", { type: "date", value: p.aenderung?.auszug ?? (p.auszug || "") }) : null;
      const pnotiz = p.rolle === "Mitbewohner" ? h("textarea", { rows: 2 }, p.aenderung?.notiz ?? (p.notiz || "")) : null;
      felder.push(fld("Name", kname));
      if (hatKontakt) felder.push(fld("E-Mail", kemail), fld("Telefon", ktel), fld("Adresse", kadr, "voll"), fld("Notiz (Kontakt)", knotiz, "voll"));
      felder.push(fld("Verhältnis", verh));
      if (p.rolle === "Mitbewohner") felder.push(fld("Einzug", einzug), fld("Auszug", auszug), fld("Notiz", pnotiz, "voll"));
      const form = h("form", { class: "grid", onsubmit: (e) => {
        e.preventDefault();
        const kontakt = hatKontakt ? { name: kname.value, email: leer(kemail.value), telefon: leer(ktel.value), adresse: leer(kadr.value), notiz: leer(knotiz.value) } : null;
        p.aenderung = { ...(kontakt ? { kontakt } : { name: kname.value }), verhaeltnis: verh.value,
          ...(p.rolle === "Mitbewohner" ? { einzug: einzug.value, auszug: auszug.value, notiz: pnotiz.value } : {}) };
        p.name = kontakt ? kontakt.name : kname.value;
        p.verhaeltnis = verh.value; p.email = kontakt ? kontakt.email : p.email; p.telefon = kontakt ? kontakt.telefon : p.telefon;
        if (p.rolle === "Mitbewohner") { p.einzug = einzug.value; p.auszug = auszug.value; p.notiz = pnotiz.value; }
        zeichnePersonen();
      } }, h("div", { class: "voll" }, h("strong", {}, `${p.name} ändern`)), ...felder);
      form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
        abbrechenKnopf(form, formSchnappschuss(form), zeichnePersonen)), fmsg);   // W3: Rückfrage nur bei Änderung
      return form;
    };
    zeichnePersonen();
    // Hinzufügen: Kontakt wählen oder „+ Neuer Kontakt …“ (Namensfeld erscheint dann)
    const kontaktSelect = () => {
      const s = h("select", {}, opts(kontakte.map((k) => [k.id, `${k.name} (${k.rolle})`]), "", "– Kontakt wählen –"));
      s.append(h("option", { value: "neu" }, "+", " Neuer Kontakt …"));
      return s;
    };
    const mkSel = kontaktSelect(), mkName = h("input", { placeholder: "Neuer Kontakt Name" });
    const mkFeld = fld("Neuer Kontakt Name", mkName); mkFeld.hidden = true;   // ganze Zeile ausblenden, nicht nur das Eingabefeld
    mkSel.addEventListener("change", () => { mkFeld.hidden = mkSel.value !== "neu"; if (mkSel.value !== "neu") mkName.value = ""; });
    const mbSel = kontaktSelect(), mbName = h("input", { placeholder: "Neuer Kontakt Name" });
    const mbFeld = fld("Neuer Kontakt Name", mbName); mbFeld.hidden = true;
    mbSel.addEventListener("change", () => { mbFeld.hidden = mbSel.value !== "neu"; if (mbSel.value !== "neu") mbName.value = ""; });
    const mbVerh = h("input", { placeholder: "z. B. Kind, Partner" });
    const anzeige = (sel, nameFeld) => sel === "neu" ? nameFeld.trim() : kontakte.find((k) => k.id === +sel).name;
    const addMieter = () => {
      if (!mkSel.value) { meldung(msg, "Bitte einen Kontakt wählen."); return; }
      if (mkSel.value === "neu" && !mkName.value.trim()) { meldung(msg, "Name des neuen Kontakts fehlt."); return; }
      neuPersonen.push({ rolle: "Mieter", kontakt_id: mkSel.value === "neu" ? null : +mkSel.value, name: mkSel.value === "neu" ? mkName.value.trim() : null, anzeige: anzeige(mkSel.value, mkName.value) });
      mkSel.value = ""; mkName.value = ""; mkFeld.hidden = true; zeichnePersonen();
    };
    const addMit = () => {
      if (!mbSel.value) { meldung(msg, "Bitte einen Kontakt wählen."); return; }
      if (mbSel.value === "neu" && !mbName.value.trim()) { meldung(msg, "Name des neuen Kontakts fehlt."); return; }
      if (!mbVerh.value.trim()) { meldung(msg, "Verhältnis fehlt (z. B. Kind, Partner)."); return; }
      neuPersonen.push({ rolle: "Mitbewohner", kontakt_id: mbSel.value === "neu" ? null : +mbSel.value, name: mbSel.value === "neu" ? mbName.value.trim() : null, verhaeltnis: mbVerh.value.trim(), anzeige: anzeige(mbSel.value, mbName.value) + " (" + mbVerh.value.trim() + ")" });
      mbSel.value = ""; mbName.value = ""; mbFeld.hidden = true; mbVerh.value = ""; zeichnePersonen();
    };
    // Speichern: erst Vertragsdaten, dann geänderte Personen, dann neue Personen — danach neu laden
    const aform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        await api("/mietverhaeltnisse/" + id, { method: "PUT", json: { beginn: beginn.value, ende: ende.value, kaution: kaution.value, kaution_anlage: kanl.value, faellig_tag: +ftag.value, notiz: notiz.value, grund: grund.value } });
        objektLabelPromise = null;
        for (const p of personen) {
          if (!p.aenderung) continue;
          const o = original.get(p.id), felder = {};
          if (p.kontakt_id) {
            // verknüpfter Kontakt: Kontaktdaten (inkl. Name) über die Kontakt-Route, Person-Felder über die Person-Route
            const kNeu = p.aenderung.kontakt || null;
            if (kNeu && JSON.stringify(kNeu) !== JSON.stringify(p.kontaktBasis))
              await api("/kontakte/" + p.kontakt_id, { method: "PUT", json: { ...kNeu, grund: grund.value } });
            const nameGeaendert = !!kNeu && kNeu.name !== (p.kontaktBasis || {}).name;
            if ((p.aenderung.verhaeltnis || "") !== (o.verhaeltnis || "")) felder.verhaeltnis = p.aenderung.verhaeltnis;
            if (nameGeaendert) felder.name = kNeu.name;   // Namen der Personenzeile mitziehen (Backend übernimmt den Kontaktnamen)
            if (p.rolle === "Mitbewohner") {
              if ((p.aenderung.einzug || "") !== (o.einzug || "")) felder.einzug = p.aenderung.einzug;
              if ((p.aenderung.auszug || "") !== (o.auszug || "")) felder.auszug = p.aenderung.auszug;
              if ((p.aenderung.notiz || "") !== (o.notiz || "")) felder.notiz = p.aenderung.notiz;
            }
          } else {
            const nameNeu = p.aenderung.name ?? p.name ?? "";
            if (nameNeu !== (o.name || "")) felder.name = nameNeu;             // nur echte Änderungen senden (ein Name legt Kontakte an)
            if ((p.aenderung.verhaeltnis || "") !== (o.verhaeltnis || "")) felder.verhaeltnis = p.aenderung.verhaeltnis;
            if (p.rolle === "Mitbewohner") {
              if ((p.aenderung.einzug || "") !== (o.einzug || "")) felder.einzug = p.aenderung.einzug;
              if ((p.aenderung.auszug || "") !== (o.auszug || "")) felder.auszug = p.aenderung.auszug;
              if ((p.aenderung.notiz || "") !== (o.notiz || "")) felder.notiz = p.aenderung.notiz;
            }
          }
          if (Object.keys(felder).length) await api(`/mietverhaeltnisse/${id}/personen/${p.id}`, { method: "PUT", json: felder });
        }
        // Neue Personen in sichtbarer Reihenfolge anlegen; jede erfolgreiche sofort aus der Liste nehmen,
        // damit ein Teilfehler beim nächsten Speichern keine Doppelten erzeugt
        for (let k = 0; k < neuPersonen.length;) {
          const np = neuPersonen[k];
          const body = { rolle: np.rolle };
          if (np.kontakt_id) body.kontakt_id = np.kontakt_id; else body.name = np.name;
          if (np.rolle === "Mitbewohner") body.verhaeltnis = np.verhaeltnis;
          await api(`/mietverhaeltnisse/${id}/personen`, { json: body });
          neuPersonen.splice(k, 1);
        }
        viewMietverhaeltnis(id);
      }
      catch (err) { meldung(msg, err.message); }
    } }, fld("Beginn", beginn), fld("Ende (leer = offen)", ende), fld("Kaution €", kaution), fld("Kaution angelegt bei", kanl), fld("Fällig am (1–28)", ftag), fld("Notiz", notiz, "voll"),
      fld("Begründung", grund, "voll"),
      h("div", { class: "voll" }, h("strong", { class: "block-kopf" }, "Mieten (aktuell gültig)"),
        h("div", { class: "miete-liste" },
          [["Grundmiete", j.grundmiete_cent], ["Stellplatz", j.stellplatz_cent], ["Küche", j.kueche_cent], ["Nebenkosten", j.nebenkosten_vz_cent]]
            .flatMap(([l, c]) => c ? [h("span", { class: "muted" }, l), h("span", {}, euro(c))] : [])),
        h("div", { class: "hinweis" }, "Die Mieten werden im Bereich ", h("b", {}, "Mietanpassungen"), " geändert.")),
      h("div", { class: "voll" }, h("strong", { class: "block-kopf" }, "Personen"), platz,
        h("div", { class: "grid-innen" }, fld("Weiterer Mieter", mkSel), mkFeld,
          h("button", { class: "sek", type: "button", onclick: addMieter }, "Mieter hinzufügen"),
          fld("Mitbewohner", mbSel), mbFeld, fld("Verhältnis", mbVerh),
          h("button", { class: "sek", type: "button", onclick: addMit }, "Mitbewohner hinzufügen")),
        h("p", { class: "muted" }, "Neue Kontakte werden beim Speichern angelegt (Rolle Mieter bzw. Sonstiges).")),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
        abbrechenPlatz(() => aform, () => aform.closest("details")?.removeAttribute("open"))));   // W3 (0.12.0: TDZ-Fix)
    // ---- Mietanpassungen: Beträge ändern ab Monat (mit „entfällt“), Monatswahl, bisherige Anpassungen
    const pab = h("input", { type: "month", required: true }), pag = h("input", { placeholder: "z. B. Mieterhöhung § 558 BGB" });
    const pfelder = [["grundmiete", "Grundmiete €"], ["stellplatz", "Stellplatz €"], ["kueche", "Küche €"], ["nebenkosten_vz", "Nebenkosten €"]].map(([k, l]) => {
      const el = h("input", { inputmode: "decimal", placeholder: "leer = unverändert" });
      const cb = h("input", { type: "checkbox" });
      cb.addEventListener("change", () => { el.disabled = cb.checked; if (cb.checked) el.value = ""; });
      return { k, el, cb, node: h("div", { class: "pos" }, fld(l, el), h("label", { class: "check" }, cb, " entfällt")) };
    });
    const pform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      const body = { ab_monat: pab.value, grund: pag.value };
      for (const f of pfelder) { if (f.cb.checked) body[f.k] = "0"; else if (f.el.value.trim()) body[f.k] = f.el.value; }
      try { await api(`/mietverhaeltnisse/${id}/anpassungen`, { json: body }); viewMietverhaeltnis(id); } catch (err) { meldung(msg, err.message); }
    } }, fld("gilt ab Monat", pab), fld("Grund", pag, "voll"), ...pfelder.map((f) => f.node),
      h("div", { class: "voll klein-muted" }, "Leer = unverändert. „entfällt“ beendet die Position ab dem Monat (Zeile verschwindet, Zuordnungen bleiben)."));
    pform.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Anpassung speichern"), " ",
      abbrechenPlatz(() => pform, () => pform.closest("details")?.removeAttribute("open"))));
    // Monatswahl (ohne „(offen)“) + Lesliste der Soll-Zeilen des gewählten Monats
    const monatswahl = (() => {
      const perioden = [...new Set(a.zeilen.map((z) => z.periode))].sort().reverse();
      if (!perioden.length) return leerText();
      const offenPeriode = (p) => a.zeilen.some((z) => z.periode === p && z.status !== "bezahlt" && z.faellig <= lokalHeute());
      const vorgewahlt = perioden.find(offenPeriode) || perioden[0];
      const liste = h("div", { class: "liste" });
      const zeige = (p) => liste.replaceChildren(...a.zeilen.filter((z) => z.periode === p).map(sollZeile));
      const sel = h("select", { "aria-label": "Monat", onchange: (e) => zeige(e.target.value) },
        perioden.map((p) => h("option", { value: p, selected: p === vorgewahlt }, monatsName(p))));
      zeige(vorgewahlt);
      return h("div", {}, sel, liste);
    })();
    // Bisherige Anpassungen: je Anpassung nur die Positionen, die sich gegenüber der vorherigen Basis ändern
    const anpassungsBlock = (() => {
      const kopf = h("div", { class: "absatz" }, h("strong", { class: "liste-kopf" }, "Bisherige Anpassungen"));
      const anp = [...(m.anpassungen || [])].sort((x, y) => x.ab_monat.localeCompare(y.ab_monat));
      if (!anp.length) return h("div", {}, kopf, leerText());
      const positionen = [["Grundmiete", "grundmiete_cent"], ["Stellplatz", "stellplatz_cent"], ["Küche", "kueche_cent"], ["Nebenkosten", "nebenkosten_vz_cent"]];
      let vor = { grundmiete_cent: m.grundmiete_cent, stellplatz_cent: m.stellplatz_cent, kueche_cent: m.kueche_cent, nebenkosten_vz_cent: m.nebenkosten_vz_cent };
      const zeilen = anp.map((x) => {
        const teile = positionen.flatMap(([l, k]) => x[k] === vor[k] ? [] : [x[k] === 0 && vor[k] !== 0 ? `${l} entfällt` : `${l} ${euro(x[k])}`]);
        const zeile = h("div", { class: "item" }, h("div", { class: "t" }, `ab ${fmtP(x.ab_monat)}: ${teile.join(" · ") || "unverändert"}`),
          h("div", { class: "s" }, x.grund || ""));
        vor = x;
        return zeile;
      });
      return h("div", {}, kopf, h("div", { class: "liste" }, zeilen));
    })();
    box.replaceChildren(h("a", { href: "#/daten/mietverhaeltnisse" }, "← Mietverhältnisse"),
      eckdaten, msg,
      (bearb = bearbeitenKlapp("Bearbeiten", aform), bearb.setAttribute("open", ""), bearb),
      chronikBlock(m.ereignisse, { mv: m }, neu),
      ticketBereich(m.tickets, ticketForm(vopt, kontakte, ersterMieter)),
      h("h2", {}, "Mietanpassungen"),
      h("details", { class: "aktion" }, h("summary", {}, "Beträge ändern ab Monat"), pform),
      monatswahl,
      anpassungsBlock,
      zaehlerstandBlock(m, objekt.zaehler, neu),
      await verlaufBlock("mietverhaeltnis", id));   // 0.13.1 (L-10): Löschen steht oben rechts
    springeZuEintrag();
  });
}


// ---------------------------------------------------------------- Finanzierung / Darlehen am Objekt (0.14.0, dritter Turnus)
function darlehenFelder(d, kontakte) {
  d = d || {};
  const bez = h("input", { required: true, placeholder: "z. B. 355K Kredit", value: d.bezeichnung || "" });
  const bank = h("select", {}, opts(kontakte.map((k) => [k.id, k.name]), d.bank_kontakt_id ?? "", "– keine Bank –"));
  const betrag = h("input", { inputmode: "decimal", placeholder: "z. B. 355.000,00", value: d.darlehensbetrag || "" });
  const rate = h("input", { inputmode: "decimal", required: true, placeholder: "z. B. 1.363,79", value: d.rate || "" });
  const beginn = h("input", { type: "date", value: d.beginn || "" });
  const erste = h("input", { type: "month", required: true, value: d.erste_rate || "" });
  const ftag = h("input", { type: "number", min: 1, max: 31, value: d.faellig_tag ?? 28 });
  const szins = h("input", { inputmode: "decimal", placeholder: "z. B. 1.011,75", value: d.start_zins_cent ? cents(d.start_zins_cent) : "" });
  const stilgung = h("input", { inputmode: "decimal", placeholder: "z. B. 352,04", value: d.start_tilgung_cent ? cents(d.start_tilgung_cent) : "" });
  const sollzins = h("input", { value: d.sollzins || "" }), tilgungssatz = h("input", { value: d.tilgungssatz || "" });
  const zinsbindung = h("input", { value: d.zinsbindung || "" }), laufzeit = h("input", { value: d.laufzeit || "" });
  const sondertilgung = h("input", { value: d.sondertilgung || "" });
  const notiz = h("textarea", { rows: 3 }, d.notiz || "");
  return { werte: () => ({ bezeichnung: bez.value, bank_kontakt_id: bank.value ? +bank.value : null,
      darlehensbetrag: leer(betrag.value), rate: rate.value, beginn: leer(beginn.value), erste_rate: erste.value,
      faellig_tag: +ftag.value, start_zins: szins.value, start_tilgung: stilgung.value, sollzins: leer(sollzins.value),
      tilgungssatz: leer(tilgungssatz.value), zinsbindung: leer(zinsbindung.value), laufzeit: leer(laufzeit.value),
      sondertilgung: leer(sondertilgung.value), notiz: leer(notiz.value) }),
    felder: [fld("Bezeichnung", bez), fld("Bank (Kontakt)", bank), fld("Darlehensbetrag €", betrag), fld("Rate €", rate),
      fld("Beginn (Auszahlung)", beginn), fld("Erste Rate", erste), fld("Fällig am (1–31)", ftag),
      fld("Start Zinsen €", szins), fld("Start Tilgung €", stilgung), fld("Sollzins", sollzins), fld("Tilgungssatz", tilgungssatz),
      fld("Zinsbindung", zinsbindung), fld("Laufzeit", laufzeit), fld("Sondertilgung", sondertilgung), fld("Notiz", notiz, "voll")] };
}

function darlehenBlock(o, kontakte, neuladen) {
  const msg = h("div"), f = darlehenFelder(null, kontakte);
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try { await api("/darlehen", { json: { ...f.werte(), objekt_id: o.id } }); neuladen(); } catch (err) { meldung(msg, err.message); }
  } }, ...f.felder);
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Darlehen erfassen"), " ",
    abbrechenKnopf(form, formSchnappschuss(form), () => form.closest("details")?.removeAttribute("open"))));
  const anlegen = h("details", { class: "aktion" }, h("summary", {}, h("span", {}, "Darlehen erfassen")), form);
  if (hashQuery().get("neu") === "1") anlegen.setAttribute("open", "");   // ?neu=1 öffnet das Panel (wie die Listen-Seiten)
  const zeile = (d) => {
    const el = h("div", { class: "item", id: "darlehen-" + d.id }, h("div", { class: "t" }, [d.bezeichnung, d.bank && h("span", { class: "tag" }, d.bank)].filter(Boolean)),
      h("div", { class: "s" }, [[`Rate ${d.rate} €`, d.sollzins && `Sollzins ${d.sollzins}`, d.tilgungssatz && `Tilgungssatz ${d.tilgungssatz}`,
        d.zinsbindung && `Zinsbindung ${d.zinsbindung}`, d.laufzeit && `Laufzeit ${d.laufzeit}`,
        d.sondertilgung && `Sondertilgung ${d.sondertilgung}`, d.beginn && `Beginn ${fmtD(d.beginn)}`,
        d.erste_rate && `erste Rate ${fmtP(d.erste_rate)}`].filter(Boolean).join(" · "),
        d.notiz ? h("div", {}, d.notiz) : null]),
      h("div", { class: "b" }, (d.offene_monate || []).map((m) =>
          h("a", { class: "tag gelb", href: `#/kreditrate/${d.id}/${m.periode}` }, "Zu bestätigen")), " ",
        h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(darlehenBearbeiten(d, kontakte, neuladen)) }, "ändern"), " ",
        h("button", { class: "sek", type: "button", onclick: () => loesche("darlehen", d.id, "Darlehen", neuladen, msg) }, "löschen")));
    return el;
  };
  return h("div", {}, h("h2", {}, "Finanzierung"), anlegen, msg,
    o.darlehen && o.darlehen.length ? h("div", { class: "liste" }, o.darlehen.map(zeile))
      : h("p", { class: "muted" }, "Keine Darlehen. Je Kredit entsteht monatlich ein Eintrag „Kreditrate …“ unter „Zu bestätigen“."));
}

function darlehenBearbeiten(d, kontakte, neuladen) {
  const msg = h("div"), f = darlehenFelder(d, kontakte), grund = h("input", { placeholder: "optional: Begründung" });
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try { await api("/darlehen/" + d.id, { method: "PUT", json: { ...f.werte(), grund: grund.value } }); neuladen(); } catch (err) { meldung(msg, err.message); }
  } }, ...f.felder, fld("Begründung", grund, "voll"));
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
    abbrechenKnopf(form, formSchnappschuss(form), neuladen)), msg);   // W3
  return form;
}
