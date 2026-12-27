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
  const wj = h("input", { type: "number", min: 1980, max: 2100, placeholder: "lohnt erst unter 20 Restjahren", value: o.afa_wechsel_jahr || "" });
  const werte = () => ({ typ: typ.value, bezeichnung: b.value, einheit: leer(ei.value), adresse: leer(ad.value), stellplatz: leer(sp.value), keller: leer(ke.value), notiz: leer(no.value),
    bodenwert: leer(bw.value), afa_beginn: leer(ab.value), afa_methode: leer(am.value), afa_wechsel_jahr: leer(String(wj.value)) });
  return { werte, felder: [fld("Bezeichnung", b), fld("Art", typ), fld("Einheit", ei), fld("Adresse", ad, "voll"), fld("Stellplatz", sp), fld("Keller", ke), fld("Notiz", no, "voll"),
    h("div", { class: "voll" }, h("strong", {}, "Steuer (optional)")),
    fld("Bodenwert €", bw), fld("AfA-Beginn", ab), fld("AfA-Methode", am), fld("Wechseljahr linear (nur degressiv)", wj)] };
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
    const [o, kontakte] = await Promise.all([api("/objekte/" + id), api("/kontakte")]); const msg = h("div");
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = o.bezeichnung;
    if (unterEl) unterEl.textContent = o.adresse || "";   // 0.13.0: Titel = Objektname, Untertitel = Adresse
    aktionen.replaceChildren(h("button", { class: "sek gefahr", type: "button", onclick: () => loesche("objekt", id, `Objekt „${o.bezeichnung}“`, () => { location.hash = "#/daten/objekte"; }, msg) }, "Objekt löschen"));
    const neu = () => viewObjekt(id);
    const f = objektFelder(o);
    const grund = h("input", { placeholder: "optional: Begründung" });
    const form = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try { await api("/objekte/" + id, { method: "PUT", json: { ...f.werte(), grund: grund.value } }); objektLabelPromise = null; viewObjekt(id); } catch (err) { meldung(msg, err.message); }
    } }, ...f.felder, fld("Begründung", grund, "voll"), h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
      abbrechenPlatz(() => form, () => form.closest("details")?.removeAttribute("open"))), msg);   // W3 (0.12.0: TDZ-Fix)
    const s = o.steuer;
    const steuerBlock = !s ? null : h("section", {},
      h("h2", {}, "Steuer"),
      kv([["Bodenwert", s.bodenwert_cent != null ? euro(s.bodenwert_cent) : null],
        ["Gebäude-AfA-Basis", euro(s.gebaeude_basis_cent)], ["Küchen-Basis", euro(s.kuechen_basis_cent)],
        ["AfA-Methode", s.afa_methode === "linear" ? "linear (3 %)" : s.afa_methode === "degressiv" ? "degressiv (5 % Restwert)" : null],
        ["AfA-Beginn", s.afa_beginn], ["Wechseljahr linear", s.afa_wechsel_jahr ? String(s.afa_wechsel_jahr) : null],
        ["Restwert (letzte Zeile)", s.restwert_cent != null ? euro(s.restwert_cent) : null]]),
      s.afa_wechsel_jahr == null && s.empfohlenes_wechsel_jahr ? h("p", { class: "muted" }, `Wechsel auf linear lohnt ab ${s.empfohlenes_wechsel_jahr}.`) : null,
      s.kuechen_basis_cent > 0 && s.reihe.some((r) => r.afa_kueche_cent > 0)
        ? h("p", { class: "muted" }, "Küche: AfA beginnt mit der Zahlung (vereinbarte Regel) — Nutzungsbeginn ggf. mit dem Steuerberater abgleichen.") : null,
      s.kuechen_basis_cent > 0 && !s.reihe.some((r) => r.afa_kueche_cent > 0)
        ? h("p", { class: "muted" }, "Küche: AfA beginnt mit der Zahlung.") : null,
      // 0.13.1 (L-66/Q-8): AfA-Reihe als Tabelle mit Spalten Jahr · AfA Wohnung · AfA Küche · Restwert · Hinweis
      // (ersetzt die Liste ohne Kopf und die separate Hinweis-Liste)
      s.reihe.length ? h("table", { class: "afa-tabelle", tabindex: "0", "aria-label": "AfA-Tabelle, seitlich scrollbar" },
        h("thead", {}, h("tr", {}, h("th", {}, "Jahr"), h("th", {}, "AfA Wohnung"), h("th", {}, "AfA Küche"), h("th", {}, "Restwert"), h("th", {}, "Hinweis"))),
        h("tbody", {}, s.reihe.map((r) => h("tr", {},
          h("td", {}, String(r.jahr)), h("td", {}, euro(r.afa_wohnung_cent)), h("td", {}, euro(r.afa_kueche_cent)),
          h("td", {}, euro(r.restwert_cent)), h("td", {}, r.hinweis || ""))))) : null);
    // 0.13.1 (L-11/L-69): Info-Karte mit den Stammdaten vor dem Bearbeiten
    box.replaceChildren(h("a", { href: "#/daten/objekte" }, "← Objekte"),
      kv([["Art", o.typ], ["Bezeichnung", o.bezeichnung], ["Einheit", o.einheit], ["Adresse", o.adresse],
        ["Stellplatz", o.stellplatz], ["Keller", o.keller], ["Notiz", o.notiz]]),
      h("details", { class: "aktion" }, h("summary", {}, "Bearbeiten"), form),
      steuerBlock,
      h("h2", {}, "Mietverhältnisse"), o.mietverhaeltnisse.length ? h("div", { class: "liste" }, o.mietverhaeltnisse.map((m) => h("a", { class: "item", href: "#/mietverhaeltnis/" + m.id },
        h("div", { class: "t" }, m.mieter || "(ohne Mieter)"), h("div", { class: "s" }, `ab ${fmtD(m.beginn)}${m.ende ? " bis " + fmtD(m.ende) : ""}`), h("div", { class: "b" }, mvTag(m)))))
        : h("p", { class: "muted" }, "Keine."),
      chronikBlock(o.ereignisse, o.tickets, { objekt_id: id }, neu, "#/tickets?neu=1"), zaehlerBlock(o, neu),
      darlehenBlock(o, kontakte, neu), vertragBlock(o, kontakte, neu),
      await verlaufBlock("objekt", id));   // 0.13.1 (L-10): Löschen steht oben rechts
    springeZuEintrag();
  });
}

function ticketListe(tickets, neuLink) {
  return h("div", {}, tickets.length ? h("div", { class: "liste" }, tickets.map((t) => h("a", { class: "item", href: "#/ticket/" + t.id },
    h("div", { class: "t" }, [h("span", { class: "muted" }, t.nummer + " "), t.titel]), h("div", { class: "s" }, [h("span", { class: "tag" }, t.status), t.frist ? `Frist ${fmtD(t.frist)}` : null])))) : h("p", { class: "muted" }, "Keine."),
    h("p", {}, h("a", { href: neuLink, class: "text-action" }, "Ticket erfassen")));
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
    const k = await api("/kontakte/" + id); const msg = h("div");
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
      h("details", { class: "aktion" }, h("summary", {}, "Bearbeiten"), form),
      h("h2", {}, "Mietverhältnisse"), k.mietverhaeltnisse.length ? h("div", { class: "liste" }, k.mietverhaeltnisse.map((m) => h("a", { class: "item", href: "#/mietverhaeltnis/" + m.id },
        h("div", { class: "t" }, `${m.mieter} · ${m.objekt}`), h("div", { class: "s" }, `ab ${fmtD(m.beginn)}${m.ende ? " bis " + fmtD(m.ende) : ""}`), h("div", { class: "b" }, mvTag(m)))))
        : h("p", { class: "muted" }, "Keine."),
      h("h2", {}, "Tickets"), ticketListe(k.tickets, "#/tickets?neu=1&kontakt_id=" + id),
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
  const addMieter = () => mieterBox.append(h("div", { class: "row mieter" }, h("select", {}, opts(kontakte.map((k) => [k.id, k.name]), "", "– Kontakt wählen –")), h("button", { type: "button", class: "sek", "aria-label": "Mieter entfernen", onclick: (e) => e.target.closest(".row").remove() }, icon("close"))));
  const addMit = () => mitBox.append(h("div", { class: "row mit" }, h("input", { placeholder: "Name", class: "n" }), h("input", { placeholder: "Verhältnis (Partner, Kind …)", class: "v" }), h("button", { type: "button", class: "sek", "aria-label": "Mitbewohner entfernen", onclick: (e) => e.target.closest(".row").remove() }, icon("close"))));
  addMieter();
  return h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    const mieter = [...mieterBox.querySelectorAll(".mieter select")].filter((s) => s.value).map((s) => ({ kontakt_id: +s.value }));
    const mitbewohner = [...mitBox.querySelectorAll(".mit")].map((r) => ({ name: r.querySelector(".n").value, verhaeltnis: r.querySelector(".v").value })).filter((m) => m.name || m.verhaeltnis);
    try { const m = await api("/mietverhaeltnisse", { json: { objekt_id: +obj.value, beginn: beginn.value, ende: ende.value, grundmiete: gm.value, stellplatz: sp.value, kueche: ku.value, nebenkosten_vz: nk.value, kaution: ka.value, faellig_tag: +ft.value, mieter, mitbewohner } }); objektLabelPromise = null; location.hash = "#/mietverhaeltnis/" + m.id; }
    catch (err) { meldung(msg, err.message); }
  } }, fld("Objekt", obj, "voll"), fld("Beginn", beginn), fld("Ende (optional)", ende), fld("Grundmiete €", gm), fld("Stellplatz €", sp), fld("Küche €", ku), fld("Nebenkosten €", nk), fld("Kaution €", ka), fld("Miete fällig am (1–28)", ft),
    h("div", { class: "voll" }, h("strong", {}, "Mieter"), " (gleichberechtigt, je ein Kontakt) ", h("button", { type: "button", class: "sek", onclick: addMieter }, "Mieter hinzufügen"), mieterBox),
    h("div", { class: "voll" }, h("strong", {}, "Mitbewohner"), " (Name + Verhältnis, kein Kontakt nötig) ", h("button", { type: "button", class: "sek", onclick: addMit }, "Mitbewohner hinzufügen"), mitBox),
    h("div", { class: "voll" }, h("button", { type: "submit" }, "Mietverhältnis anlegen")));
}


const cents = (c) => (c / 100).toFixed(2).replace(".", ",");

async function viewMietverhaeltnis(id) {
  // 0.13.1 (L-10): „Mietverhältnis löschen“ oben rechts in der Titelzeile
  const aktionen = h("div", { class: "row aktionen" });
  const box = h("div"); rahmen("daten", box, "Mietverhältnis", "mietverhaeltnisse", aktionen, "…", "");
  await guard(box, async () => {
    const [m, a, kontakte] = await Promise.all([api("/mietverhaeltnisse/" + id), api(`/mietverhaeltnisse/${id}/abgleich`), api("/kontakte")]);
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = m.mieter || "Mietverhältnis";
    if (unterEl) unterEl.textContent = m.objekt || "";   // 0.13.0: Titel = Mietername(n), Untertitel = Objekt
    const objekt = await api("/objekte/" + m.objekt_id);          // Zähler des Objekts für die Zählerstände
    const msg = h("div");
    aktionen.replaceChildren(h("button", { class: "sek gefahr", type: "button", onclick: () => loesche("mietverhaeltnis", id, `Mietverhältnis ${m.mieter} · ${m.objekt}`, () => { location.hash = "#/daten/mietverhaeltnisse"; }, msg) }, "Mietverhältnis löschen"));
    const neu = () => viewMietverhaeltnis(id);
    const ersterMieter = (m.personen.find((p) => p.rolle === "Mieter") || {}).kontakt_id;
    const person = (p) => h("div", { class: "item" }, h("div", { class: "t" }, [h("span", { class: "tag" }, p.rolle), p.kontakt_id ? h("a", { href: "#/kontakt/" + p.kontakt_id }, p.name) : p.name]),
      h("div", { class: "s" }, [p.verhaeltnis, p.email, p.telefon].filter(Boolean).join(" · ")),
      h("div", { class: "b" }, h("button", { class: "sek", onclick: async () => { const b = await bestaetigen(`${p.name} entfernen?`, { grund: true, ok: "Entfernen", gefahr: true }); if (!b) return; try { await api(`/mietverhaeltnisse/${id}/personen/${p.id}?grund=${encodeURIComponent(b.grund)}`, { method: "DELETE" }); viewMietverhaeltnis(id); } catch (e) { meldung(msg, e.message); } } }, "entfernen")));
    const mk = h("select", {}, opts(kontakte.map((k) => [k.id, k.name]), "", "– Kontakt –"));
    const bn = h("input", { placeholder: "Name" }), bv = h("input", { placeholder: "Verhältnis" });
    // 0.13.1 (Q-5/L-01): Statusbegriffe wie in den Buchungen — Beglichen / Unbezahlt (teilweise bezahlt) / Unbezahlt
    const sollStatusText = (z) => z.status === "bezahlt" ? "Beglichen" : z.status === "teilbezahlt" ? "Unbezahlt (teilweise bezahlt)" : "Unbezahlt";
    const sollZeile = (z) => h("div", { class: "item" }, h("div", { class: "t" }, `${fmtP(z.periode)} ${z.art}`), h("div", { class: "s" }, [h("span", { class: "tag" + (z.status === "bezahlt" ? "" : z.mahnreif ? " rot" : " gelb") }, sollStatusText(z)), `fällig ${fmtD(z.faellig)}`]),
      h("div", { class: "b" }, euro(z.soll_cent), " ", z.ist_cent === 0 ? h("button", { class: "sek", onclick: async () => {
        const b = await bestaetigen(`Soll-Zeile ${fmtP(z.periode)} ${z.art} ändern`, { eingabe: { label: "Neuer Betrag in € — oder Prozent mit % (z. B. -10%)", placeholder: "z. B. 850,00 oder -10%" }, grund: true, ok: "Ändern" }); if (!b) return;
        const w = b.wert, g = b.grund;
        const body = w.trim().endsWith("%") ? { prozent: w.trim().slice(0, -1) } : { betrag: w }; try { await api("/sollstellungen/" + z.id, { method: "PUT", json: { ...body, grund: g } }); viewMietverhaeltnis(id); } catch (e) { meldung(msg, e.message); } } }, "ändern") : null,
        " ", h("button", { class: "sek", onclick: () => loesche("sollstellung", z.id, `Soll-Zeile ${fmtP(z.periode)} ${z.art}`, () => viewMietverhaeltnis(id), msg) }, "löschen")));
    // Vertragsdaten ändern
    const beginn = h("input", { type: "date", value: m.beginn, required: true }), ende = h("input", { type: "date", value: m.ende || "" });
    const kaution = h("input", { inputmode: "decimal", value: m.kaution_cent ? cents(m.kaution_cent) : "" }), kanl = h("input", { value: m.kaution_anlage || "" });
    const ftag = h("input", { type: "number", min: 1, max: 28, value: m.faellig_tag }), notiz = h("textarea", { rows: 3 }, m.notiz || "");
    const grund = h("input", { placeholder: "optional: Begründung" });
    const vdet = h("details", { class: "aktion" });   // 0.13.1 (L-67): heißt jetzt „Bearbeiten“ (sichtbare Aktionszeile)
    const aform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try { await api("/mietverhaeltnisse/" + id, { method: "PUT", json: { beginn: beginn.value, ende: ende.value, kaution: kaution.value, kaution_anlage: kanl.value, faellig_tag: +ftag.value, notiz: notiz.value, grund: grund.value } }); objektLabelPromise = null; viewMietverhaeltnis(id); }
      catch (err) { meldung(msg, err.message); }
    } }, fld("Beginn", beginn), fld("Ende (leer = offen)", ende), fld("Kaution €", kaution), fld("Kaution angelegt bei", kanl), fld("Fällig am (1–28)", ftag), fld("Notiz", notiz, "voll"),
      fld("Begründung", grund, "voll"), h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
        abbrechenPlatz(() => aform, () => vdet.removeAttribute("open"))));   // W3 (0.12.0: TDZ-Fix)
    // Mieterhöhung / Betragsänderung ab Monat
    const ab = h("input", { type: "month", required: true });
    const betr = [["grundmiete", "Grundmiete €", m.grundmiete_cent], ["stellplatz", "Stellplatz €", m.stellplatz_cent], ["kueche", "Küche €", m.kueche_cent], ["nebenkosten_vz", "Nebenkosten €", m.nebenkosten_vz_cent]]
      .map(([k, l, c]) => [k, l, h("input", { inputmode: "decimal", placeholder: cents(c) })]);
    const ag = h("input", { placeholder: "z. B. Mieterhöhung § 558 BGB" });
    const pform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      const body = { ab_monat: ab.value, grund: ag.value };
      for (const [k, , el] of betr) if (el.value.trim()) body[k] = el.value;
      try { await api(`/mietverhaeltnisse/${id}/anpassungen`, { json: body }); viewMietverhaeltnis(id); } catch (err) { meldung(msg, err.message); }
    } }, fld("gilt ab Monat", ab), ...betr.map(([, l, el]) => fld(l + " (leer = unverändert)", el)), fld("Grund", ag, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Anpassung speichern")));
    box.replaceChildren(h("a", { href: "#/daten/mietverhaeltnisse" }, "← Mietverhältnisse"),
      kv([["Beginn", fmtD(m.beginn)], ["Ende", fmtD(m.ende) || "offen"],
        // 0.13.1 (L-67): „Fällig am“ ändert man direkt in der Zeile — Knopf öffnet das Bearbeiten und fokussiert das Feld
        ["Fällig am", h("button", { class: "link", type: "button", title: "Fälligkeitsdatum ändern", onclick: () => { vdet.setAttribute("open", ""); ftag.focus(); } }, m.faellig_tag + ". des Monats")],
        ["Grundmiete", euro(m.grundmiete_cent)], ["Stellplatz", m.stellplatz_cent ? euro(m.stellplatz_cent) : null],
        ["Küche", m.kueche_cent ? euro(m.kueche_cent) : null], ["Nebenkosten", euro(m.nebenkosten_vz_cent)], ["Kaution", m.kaution_cent ? euro(m.kaution_cent) : null],
        // 0.13.1 (L-72): Rückstand steht nur da, wenn er tatsächlich offen ist (Warnung ab dem 15.)
        ["Rückstand (Warnung ab 15.)", a.warnung_cent > 0 ? euro(a.warnung_cent) : null]]), msg,
      chronikBlock(m.ereignisse, m.tickets, { mv: m }, neu, "#/tickets?neu=1" + (ersterMieter ? "&kontakt_id=" + ersterMieter : "")),
      zaehlerstandBlock(m, objekt.zaehler, neu),
      h("h2", {}, "Personen"), h("div", { class: "liste" }, m.personen.map(person)),
      h("div", { class: "grid" }, fld("Weiterer Mieter", mk), h("div", { class: "voll" }, h("button", { class: "sek", onclick: async () => { try { await api(`/mietverhaeltnisse/${id}/personen`, { json: { rolle: "Mieter", kontakt_id: +mk.value } }); viewMietverhaeltnis(id); } catch (e) { meldung(msg, e.message); } } }, "Mieter hinzufügen")),
        fld("Mitbewohner Name", bn), fld("Verhältnis", bv), h("div", { class: "voll" }, h("button", { class: "sek", onclick: async () => { try { await api(`/mietverhaeltnisse/${id}/personen`, { json: { rolle: "Mitbewohner", name: bn.value, verhaeltnis: bv.value } }); viewMietverhaeltnis(id); } catch (e) { meldung(msg, e.message); } } }, "Mitbewohner hinzufügen"))),
      h("h2", {}, "Soll / Ist"),
      (() => {                       // Monatsauswahl (B1/U-31): Anzeige pro Monat, Vorwahl = letzter offener Monat
        const perioden = [...new Set(a.zeilen.map((z) => z.periode))].sort().reverse();
        if (!perioden.length) return h("p", { class: "muted" }, "Noch keine Soll-Zeilen.");
        const offenPeriode = (p) => a.zeilen.some((z) => z.periode === p && z.status !== "bezahlt" && z.faellig <= lokalHeute());
        const vorgewahlt = perioden.find(offenPeriode) || perioden[0];
        const liste = h("div", { class: "liste" });
        const best = h("div");                       // 0.10.4/N7: Link folgt dem gewählten Monat
        const zeige = (p) => {
          liste.replaceChildren(...a.zeilen.filter((z) => z.periode === p).map(sollZeile));
          best.replaceChildren(...(offenPeriode(p)
            ? [h("p", {}, h("a", { class: "text-action", href: `#/mieteingang/${id}/${p}` }, `Mieteingang ${monatsName(p)} bestätigen`))] : []));
        };
        const sel = h("select", { "aria-label": "Monat", onchange: (e) => zeige(e.target.value) },
          perioden.map((p) => h("option", { value: p, selected: p === vorgewahlt }, `${monatsName(p)}${offenPeriode(p) ? " (offen)" : ""}`)));
        zeige(vorgewahlt);
        return h("div", {}, sel, best, liste);     // 0.13.1 (L-71): Link „Mieteingang bestätigen“ steht unter der Monatswahl
      })(),
      (vdet.append(h("summary", {}, "Bearbeiten"), aform), vdet),   // 0.13.1 (L-67): sichtbar „Bearbeiten“ statt „Vertragsdaten ändern“
      h("details", { class: "aktion" }, h("summary", {}, "Mieterhöhung / Betragsänderung ab Monat"), pform),
      (m.anpassungen || []).length ? h("details", { class: "aktion" }, h("summary", {}, `Mietanpassungen (${m.anpassungen.length})`),
        h("div", { class: "liste" }, m.anpassungen.map((x) => h("div", { class: "item" },
          h("div", { class: "t" }, `ab ${fmtP(x.ab_monat)}: Grundmiete ${euro(x.grundmiete_cent)}${x.grund ? " · " + x.grund : ""}`),
          h("div", { class: "b" }, h("button", { class: "sek", onclick: () => loesche("mietanpassung", x.id, `Mietanpassung ab ${fmtP(x.ab_monat)}`, () => viewMietverhaeltnis(id), msg) }, "löschen")))))) : null,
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
