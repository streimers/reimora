"use strict";
// Reimora PWA — reine Anzeige. Alle Beträge/Summen kommen fertig formatiert vom Backend.
const $app = document.getElementById("app");
const state = { jahre: [], jahr: null };

// replaceChildren nimmt Knoten/Text einzeln: verschachtelte Listen auflösen und null/false überspringen
// (sonst erscheinen „null“ oder die Link-Adresse als Text)
const _replaceChildren = Element.prototype.replaceChildren;
Element.prototype.replaceChildren = function (...kids) {
  return _replaceChildren.apply(this, kids.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
};

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "value") e.value = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(Infinity)) if (c !== null && c !== undefined && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}

async function api(path, opts = {}) {
  const o = { credentials: "same-origin", ...opts };
  if (o.json !== undefined) { o.method = o.method || "POST"; o.headers = { "Content-Type": "application/json" }; o.body = JSON.stringify(o.json); }
  const r = await fetch("/api" + path, o);
  if (r.status === 401 && path !== "/login") { showLogin(); throw new Error("Anmeldung erforderlich"); }
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : null;
  if (!r.ok) throw new Error((data && (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail))) || `Fehler ${r.status}`);
  return data;
}

function meldung(el, text, art = "err") { el.replaceChildren(h("div", { class: art }, text)); }

// ---------------------------------------------------------------- Login
function showLogin() {
  const out = h("div");
  const pw = h("input", { type: "password", placeholder: "Passwort", autocomplete: "current-password", required: true });
  const form = h("form", { class: "login", onsubmit: async (e) => {
    e.preventDefault();
    try { await api("/login", { json: { passwort: pw.value } }); location.hash = "#/dashboard"; start(); }
    catch (err) { meldung(out, err.message); }
  } }, h("h1", {}, h("img", { class: "login-logo", src: "/logo-light.svg", alt: "Reimora", width: 250, height: 100 })), pw, h("button", { type: "submit" }, "Anmelden"), out);
  document.body.classList.remove("menu-offen", "hat-unter");
  $app.replaceChildren(form);
  pw.focus();
}

// ---------------------------------------------------------------- Rahmen (Seitenliste / Schublade, Logo → Dashboard, Unterseiten-Leiste)
const BEREICHE = [["dashboard", "Dashboard", "▦"], ["tickets", "Tickets", "✎"], ["buchungen", "Buchungen", "€"], ["auswertungen", "Auswertungen", "▤"], ["daten", "Daten", "⛁"]];
const BEREICHE_UNTEN = [["suche", "Suche", "⌕"], ["admin", "Admin", "⚙"]];
const DATEN_SEITEN = [["mietverhaeltnisse", "Mietverhältnisse"], ["objekte", "Objekte"], ["kontakte", "Kontakte"], ["handwerker", "Handwerker"]];

function rahmen(bereich, inhalt, titel, datenSeite) {
  const zu = () => document.body.classList.remove("menu-offen");
  const link = ([id, t, ic]) => h("a", { href: "#/" + id, class: id === bereich ? "aktiv" : "", onclick: zu }, h("span", { class: "ic" }, ic), t);
  const kopf = h("header", { class: "kopf" },
    h("button", { class: "menu-btn", type: "button", "aria-label": "Menü", onclick: () => document.body.classList.toggle("menu-offen") }, "☰"),
    h("a", { class: "logo", href: "#/dashboard", onclick: zu }, h("img", { class: "mark", src: "/logo-mark.svg", alt: "", width: 21, height: 22 }), "Reimora"), h("span", { class: "titel" }, titel || ""));
  const seite = h("nav", { class: "seite" }, BEREICHE.map(link), h("div", { class: "trenner" }), BEREICHE_UNTEN.map(link));
  const unter = datenSeite ? h("nav", { class: "unter" }, DATEN_SEITEN.map(([id, t]) => h("a", { href: "#/daten/" + id, class: id === datenSeite ? "aktiv" : "" }, t))) : null;
  document.body.classList.remove("menu-offen");
  document.body.classList.toggle("hat-unter", !!unter);
  $app.replaceChildren(kopf, h("div", { class: "rahmen" }, seite, h("div", { class: "schatten", onclick: zu }), h("main", {}, inhalt)), unter);
  window.scrollTo(0, 0);
  if (typeof betriebBanner === "function") betriebBanner();      // roter Hinweis bei fehlgeschlagenem Dump/Export (p3.js)
}

function hashQuery() { return new URLSearchParams((location.hash.split("?")[1] || "")); }
function hashPath() { return (location.hash.slice(2).split("?")[0] || "dashboard").split("/"); }

function karte(label, wert, warn) { return h("div", { class: "card" + (warn ? " warn" : "") }, h("div", { class: "l" }, label), h("div", { class: "v" }, wert + " €")); }

function lageKarten(w, mehr) {
  const a = w.anzeige;
  return h("div", { class: "cards" },
    karte("bezahlt", a.bezahlt), karte("noch offen", a.offen, w.offen_cent > 0), karte("AfA Basis (inkl. offener Raten)", a.afa_wohnung_leitwert), karte("davon bezahlt", a.afa_wohnung_davon_bezahlt),
    karte("Finanzierung", a.finanzierung), karte("Sofort", a.sofort), karte("Zinsen", a.zinsen), karte("Kredit Rest", a.kredit_rest), karte("Eigenkapital", a.eigenkapital),
    mehr ? [karte("Gesamtkosten", a.gesamt), karte("AfA Küche (inkl. offener Raten)", a.afa_kueche_leitwert), karte("Tilgung", a.tilgung), karte("Rücklage", a.ruecklage)] : null);
}

function mieterKarte(m) {
  const rs = m.warnung_cent > 0 ? `Rückstand ${m.warnung} € (mahnreif)` : m.rueckstand_cent > 0 ? `fällig ${m.rueckstand} € (Warnung ab 15.)` : "kein Rückstand";
  return h("a", { class: "card" + (m.warnung_cent > 0 ? " warn" : ""), href: "#/mietverhaeltnis/" + m.id, style: "display:block;color:inherit;text-decoration:none" },
    h("div", { class: "l" }, `${m.objekt} · seit ${fmtD(m.beginn)}`), h("div", { class: "v" }, m.mieter || "–"),
    h("div", { class: "muted" }, `Miete fällig am ${m.faellig_tag}. · ${rs}`), m.naechste_erwartete ? h("div", { class: "muted" }, `nächste: ${m.naechste_erwartete.periode} ${m.naechste_erwartete.art}`) : null);
}

function ticketBlock(f) {
  if (!f || !f.offen_gesamt) return h("p", { class: "muted" }, "Keine offenen Tickets.");
  const zeilen = [...f.ueberfaellig, ...f.bald];
  return h("div", {}, zeilen.length ? h("div", { class: "liste" }, zeilen.map(ticketZeile)) : h("p", { class: "muted" }, "Keine Frist überfällig oder in den nächsten 7 Tagen."),
    h("p", {}, h("a", { href: "#/tickets" }, `alle offenen Tickets (${f.offen_gesamt}) →`)));
}

// ---------------------------------------------------------------- Dashboard
async function viewDashboard() {
  const box = h("div"); rahmen("dashboard", box, "Dashboard");
  await guard(box, async () => {
    const u = await api("/uebersicht"); state.jahre = u.jahre; state.jahr = u.jahr;
    const aktiv = u.mietverhaeltnisse.filter((m) => m.aktiv);
    const kuenftig = u.mietverhaeltnisse.filter((m) => m.status === "künftig" || (!m.status && !m.aktiv && m.beginn > u.heute));
    box.replaceChildren(h("h2", {}, `Lage ${u.jahr}`), lageKarten(u.werte),
      h("p", {}, h("a", { href: "#/auswertungen" }, "alle Auswertungen →")),
      h("h2", {}, "Aktueller Mieter"),
      aktiv.length ? aktiv.map(mieterKarte)
        : kuenftig.length ? [h("p", { class: "muted" }, "Zurzeit läuft kein Mietverhältnis."),
            h("div", { class: "liste" }, kuenftig.map((m) => h("a", { class: "item", href: "#/mietverhaeltnis/" + m.id },
              h("div", { class: "t" }, m.mieter || "–"), h("div", { class: "s" }, `${m.objekt} · ab ${fmtD(m.beginn)}`),
              h("div", { class: "b" }, h("span", { class: "tag" }, "künftig")))))]
        : h("p", { class: "muted" }, u.mietverhaeltnisse.length ? "Zurzeit läuft kein Mietverhältnis." : "Noch kein Mietverhältnis angelegt — unter Daten → Mietverhältnisse anlegen."),
      h("h2", {}, `Tickets (${u.vorgaenge.offen_gesamt} offen)`), ticketBlock(u.vorgaenge));
  });
}

// ---------------------------------------------------------------- Auswertungen
async function viewAuswertungen() {
  const box = h("div"); rahmen("auswertungen", box, "Auswertungen");
  await guard(box, async () => {
    const q = hashQuery();
    const u = await api("/uebersicht"); state.jahre = u.jahre;
    const jahr = +(q.get("jahr") || state.jahr || u.jahr);
    const w = await api("/auswertung/" + jahr);
    const msg = h("div");
    const sel = h("select", { onchange: (e) => { state.jahr = +e.target.value; location.hash = "#/auswertungen?jahr=" + e.target.value; } },
      (u.jahre.length ? u.jahre : [jahr]).map((j) => h("option", { value: j, selected: j === jahr }, j)));
    box.replaceChildren(h("div", { class: "row" }, h("h2", {}, "Jahr "), sel), lageKarten(w, true),
      h("p", { class: "muted" }, `${w.anzahl_zeilen} Buchungszeilen im Jahr ${jahr}. AfA hängt an den Anschaffungskosten (inkl. offener Raten), „davon bezahlt“ ist der Zahlungsstand.`),
      h("h2", {}, "Export"),
      h("div", { class: "row" },
        h("button", { onclick: async () => { try { const r = await api("/exporte/finanz", { json: {} }); msg.replaceChildren(h("div", { class: "ok" }, "Finanz-Export erstellt: ", h("a", { href: r.download }, r.datei))); } catch (e) { meldung(msg, e.message); } } }, "Finanz-Export (Excel)"),
        h("a", { class: "btn sek", href: "#/admin" }, "weitere Exporte / Dump")), msg);
  });
}

// ---------------------------------------------------------------- Buchungen
// Filterfeld + Liste: wer suchen will, tippt; wer nur blättern will, scrollt (Listen statt nur Suche)
function filterListe(daten, zeile, suchtext, leer, vorbelegt) {
  const q = h("input", { type: "search", class: "breit", placeholder: "Filtern …", autocomplete: "off", value: vorbelegt || "" });
  const liste = h("div", { class: "liste" }), zaehler = h("p", { class: "muted zaehler" });
  const zeige = () => {
    const t = q.value.trim().toLowerCase();
    const r = daten.filter((d) => !t || suchtext(d).toLowerCase().includes(t));
    liste.replaceChildren(...(r.length ? r.map(zeile) : [h("p", { class: "muted pad" }, leer)]));
    zaehler.textContent = t ? `${r.length} von ${daten.length}` : `${daten.length} Einträge`;
  };
  q.addEventListener("input", zeige); zeige();
  return h("div", {}, h("div", { class: "row" }, q), zaehler, liste);
}

const KAT = ["Miete", "Stellplatz", "Küche", "Nebenkosten-VZ", "Hausgeld", "Erhaltungsrücklage", "Zinsen", "Tilgung", "Kaufpreis", "Erwerbsnebenkosten", "Vermietungskosten", "Darlehensrückfluss", "Reparatur", "Versicherung", "Sonstiges"];
const STEUER = ["keine", "AfA Wohnung", "AfA Küche", "Finanzierung", "Sofort"];

async function viewBuchungen() {
  const box = h("div"); rahmen("buchungen", box, "Buchungen");
  const q = hashQuery();
  await guard(box, async () => {
    const u = await api("/uebersicht"); state.jahre = u.jahre;
    const jahr = q.get("jahr") || String(state.jahr || u.jahr);
    const kat = q.get("kategorie") || "", st = q.get("steuerart") || "", aus = q.get("aus") === "1";
    const go = (p) => { const n = new URLSearchParams({ jahr, kategorie: kat, steuerart: st, aus: aus ? "1" : "", ...p }); for (const [k, v] of [...n]) if (!v) n.delete(k); location.hash = "#/buchungen?" + n; };
    const opt = (arr, cur, leer) => [h("option", { value: "" }, leer), ...arr.map((x) => h("option", { value: x, selected: String(x) === cur }, x))];
    const z = await api(`/zahlungen?jahr=${jahr}${kat ? "&kategorie=" + encodeURIComponent(kat) : ""}${st ? "&steuerart=" + encodeURIComponent(st) : ""}${aus ? "&ausgeblendet=true" : ""}`);
    const w = await api("/auswertung/" + jahr);
    // neueste zuerst (Zahlungsdatum, sonst Rechnungsdatum), dann zuletzt angelegt
    const datum = (x) => x.datum_zahlung || x.datum_rechnung || "";
    z.sort((a, b) => datum(b).localeCompare(datum(a)) || b.id - a.id);
    const filter = filterListe(z, buchungZeile, (x) => [x.verwendung, x.empfaenger, x.kategorie, x.steuerart, x.betrag, x.rechnungsnr, x.notiz, x.datum_zahlung].filter(Boolean).join(" "), "Keine Buchungen.");
    box.replaceChildren(
      h("div", { class: "row" }, h("a", { class: "btn", href: "#/buchungen/neu" }, "+ Neue Buchung")),
      h("div", { class: "row" },
        h("select", { onchange: (e) => { state.jahr = +e.target.value; go({ jahr: e.target.value }); } }, (u.jahre.length ? u.jahre : [jahr]).map((j) => h("option", { value: j, selected: String(j) === jahr }, j))),
        h("select", { onchange: (e) => go({ kategorie: e.target.value }) }, opt(KAT, kat, "alle Kategorien")),
        h("select", { onchange: (e) => go({ steuerart: e.target.value }) }, opt(STEUER.slice(1), st, "alle Steuerarten")),
        h("label", {}, h("input", { type: "checkbox", checked: aus, onchange: (e) => go({ aus: e.target.checked ? "1" : "" }) }), " ausgeblendete")),
      h("div", { class: "cards" }, karte("bezahlt", w.anzeige.bezahlt), karte("offen", w.anzeige.offen, w.offen_cent > 0), karte("gesamt", w.anzeige.gesamt)),
      h("h2", {}, `Buchungen ${jahr} (neueste zuerst)`), filter);
  });
}

function buchungZeile(z) {
  const tags = [h("span", { class: "tag" }, z.kategorie)];
  if (z.steuerart !== "keine") tags.push(h("span", { class: "tag" }, z.steuerart));
  if (z.bezahlt !== "ja") tags.push(h("span", { class: "tag rot" }, z.bezahlt === "nein" ? "offen" : z.bezahlt));
  if (z.storno_von_id) tags.push(h("span", { class: "tag rot" }, "Storno"));
  if (z.storniert_durch_id) tags.push(h("span", { class: "tag rot" }, "storniert"));
  return h("a", { class: "item" + (z.status !== "aktiv" ? " aus" : ""), href: "#/buchung/" + z.id },
    h("div", { class: "t" }, z.verwendung), h("div", { class: "s" }, tags, [z.empfaenger, z.datum_zahlung].filter(Boolean).join(" · ")),
    h("div", { class: "b" }, z.betrag + " €"));
}

async function viewBuchung(id) {
  const box = h("div"); rahmen("buchungen", box, "Buchungen");
  try {
    const z = await api("/zahlungen/" + id);
    const msg = h("div");
    const aktion = (pfad, text, pflichtGrund = true, cls = "sek") => h("button", { class: cls, onclick: async () => {
      let grund = "";
      if (pflichtGrund) { grund = prompt(text + " — Grund:"); if (!grund) return; }
      try { await api(`/zahlungen/${id}/${pfad}`, { json: { grund } }); viewBuchung(id); } catch (e) { meldung(msg, e.message); } } }, text);
    const rows = [["Betrag", z.betrag + " €"], ["Steuerjahr", z.steuerjahr], ["Richtung", z.richtung], ["Kategorie", z.kategorie], ["Steuerart", z.steuerart], ["Jahr", z.jahr],
      ["Empfänger", z.empfaenger], ["Rechnungsnr.", z.rechnungsnr], ["Datum Rechnung", z.datum_rechnung], ["Fälligkeit", z.faellig],
      ["bezahlt", z.bezahlt], ["Datum Zahlung", z.datum_zahlung], ["Quelle", z.quelle], ["Kommentar", z.notiz], ["Status", z.status], ["Herkunft", z.herkunft]]
      .filter(([, v]) => v !== null && v !== undefined && v !== "");
    const vorschl = h("div");
    if (z.richtung === "Einnahme" && z.mietverhaeltnis_id && !z.zuordnungen.length && z.status === "aktiv" && !z.storno_von_id) {
      const v = await api(`/zahlungen/${id}/vorschlaege`);
      if (v.length) vorschl.replaceChildren(h("h2", {}, "Vorschlag Zuordnung"), h("div", { class: "liste" }, v.map((x) =>
        h("div", { class: "item" }, h("div", { class: "t" }, `${x.periode} ${x.art}`), h("div", { class: "s" }, x.passt_betrag ? "Betrag passt" : "Betrag weicht ab"),
          h("div", { class: "b" }, h("button", { class: "sek", onclick: async () => {
            try { await api(`/zahlungen/${id}/zuordnung`, { json: { zuordnungen: [{ sollstellung_id: x.sollstellung_id, betrag_cent: x.vorschlag_cent }] } }); viewBuchung(id); }
            catch (e) { meldung(msg, e.message); } } }, "bestätigen"))))));
    }
    box.replaceChildren(
      h("a", { href: "#/buchungen" }, "← Buchungen"), h("h2", {}, z.verwendung),
      h("dl", { class: "kv" }, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
      z.zuordnungen.length ? h("p", { class: "muted" }, "Zugeordnet: " + z.zuordnungen.map((x) => `${x.periode} ${x.art}`).join(", ")) : null,
      vorschl,
      z.richtung === "Ausgabe" && z.steuerjahr && z.datum_zahlung && /-(12-(2[2-9]|3[01])|01-(0[1-9]|10))$/.test(z.datum_zahlung)
        ? steuerjahrWahl({ id: z.id, steuerjahr_hinweis: { hinweis: "Zahlung im 10-Tage-Fenster um den Jahreswechsel (§ 11 Abs. 2 EStG) – Steuerjahr bewusst wählen.", standard: +z.datum_zahlung.slice(0, 4), alternative: z.datum_zahlung.slice(5, 7) === "12" ? +z.datum_zahlung.slice(0, 4) + 1 : +z.datum_zahlung.slice(0, 4) - 1 } }) : null,
      h("div", { class: "row" },
        z.status === "aktiv" ? [!z.storno_von_id && !z.storniert_durch_id ? aktion("storno", "Stornieren", true, "gefahr") : null,
          !z.storno_von_id && !z.storniert_durch_id ? aktion("ausblenden", "Ausblenden") : null] : aktion("wiederherstellen", "Wiederherstellen", false),
        h("button", { class: "gefahr", type: "button", onclick: () => loesche("zahlung", id, `Buchung „${z.verwendung}“`, () => { location.hash = "#/buchungen"; }, msg) }, "Löschen")),
      msg,
      z.dokumente.length ? [h("h2", {}, "Beleg"), h("div", { class: "anhaenge" }, z.dokumente.map((a) => anhangEl(a, () => viewBuchung(id))))] : null,
      h("h2", {}, "Verlauf"),
      h("div", { class: "liste" }, z.verlauf.map((v) => h("div", { class: "item" }, h("div", { class: "t" }, v.aktion), h("div", { class: "s" }, [v.zeit, v.wer, v.grund].filter(Boolean).join(" · "))))));
  } catch (e) { if (e.message !== "Anmeldung erforderlich") meldung(box, e.message); }
}

// ---------------------------------------------------------------- Suche
const TREFFER = { zahlung: ["Buchung", (x) => "#/buchung/" + x.id], vorgang: ["Ticket", (x) => "#/ticket/" + x.id], eintrag: ["Eintrag", (x) => "#/ticket/" + x.vorgang_id],
  kontakt: ["Kontakt", (x) => "#/kontakt/" + x.id], objekt: ["Objekt", (x) => "#/objekt/" + x.id], mietverhaeltnis: ["Mietverhältnis", (x) => "#/mietverhaeltnis/" + x.id],
  ereignis: ["Ereignis", (x) => (x.mietverhaeltnis_id ? "#/mietverhaeltnis/" + x.mietverhaeltnis_id : "#/objekt/" + x.objekt_id) + "?ereignis=" + x.id],
  vertrag: ["Vertrag", (x) => "#/objekt/" + x.objekt_id + "?vertrag=" + x.id] };

async function viewSuche() {
  const q = hashQuery().get("q") || "";
  const box = h("div"); const feld = h("input", { type: "search", class: "breit", placeholder: "Buchungen, Tickets, Kontakte, Objekte, Mietverhältnisse, Ereignisse, Verträge …", value: q, autocomplete: "off" });
  rahmen("suche", h("div", {}, h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); location.hash = "#/suche?q=" + encodeURIComponent(feld.value); } }, feld, h("button", { type: "submit" }, "Suchen")), box), "Suche");
  if (!q.trim()) { feld.focus(); return box.replaceChildren(h("p", { class: "muted" }, "Suchbegriff eingeben — die Suche läuft lokal über die App-Daten.")); }
  await guard(box, async () => {
    const r = await api("/suche?q=" + encodeURIComponent(q));
    box.replaceChildren(h("h2", {}, `Treffer für „${q}“ (${r.length})`), h("div", { class: "liste" }, r.length ? r.map((x) => {
      const t = TREFFER[x.typ] || [x.typ, () => "#/suche"];
      return h("a", { class: "item", href: t[1](x) }, h("div", { class: "t" }, x.titel), h("div", { class: "s" }, [h("span", { class: "tag" }, t[0]), x.auszug.replace(/[\[\]]/g, "")]));
    }) : h("p", { class: "muted pad" }, "Nichts gefunden.")));
  });
}

// ---------------------------------------------------------------- Start
function route() {
  const [seite, a] = hashPath();
  const um = (ziel) => { location.replace(ziel); };                     // alte Lesezeichen → neue Bereiche
  switch (seite) {
    case "uebersicht": case "": case "dashboard": return viewDashboard();
    case "vorgaenge": return um("#/tickets" + (location.hash.includes("?") ? "?" + location.hash.split("?")[1] : ""));
    case "vorgang": return um(a ? "#/ticket/" + a : "#/tickets");
    case "tickets": return viewTickets();
    case "ticket": return a ? viewTicket(+a) : um("#/tickets");
    case "erfassen": return um("#/buchungen/neu");
    case "buchungen": return a === "neu" ? viewBuchungNeu() : viewBuchungen();
    case "buchung": return a ? viewBuchung(+a) : um("#/buchungen");
    case "auswertungen": return viewAuswertungen();
    case "mehr": return um("#/daten");
    case "daten": return viewDaten(a || "mietverhaeltnisse");
    case "mietverhaeltnis": return a ? viewMietverhaeltnis(+a) : um("#/daten/mietverhaeltnisse");
    case "objekt": return a ? viewObjekt(+a) : um("#/daten/objekte");
    case "kontakt": return a ? viewKontakt(+a) : um("#/daten/kontakte");
    case "admin": return viewAdmin();
    case "suche": return viewSuche();
    default: return um("#/dashboard");
  }
}

async function start() {
  try {
    const m = await api("/me");
    if (!m.angemeldet) return showLogin();
    route();
  } catch (e) { $app.replaceChildren(h("p", { class: "err" }, e.message)); }
}

window.addEventListener("hashchange", route);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
start();
