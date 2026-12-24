"use strict";
// Reimora PWA — reine Anzeige. Alle Beträge/Summen kommen fertig formatiert vom Backend.
const $app = document.getElementById("app");
const state = { jahre: [], jahr: null, wertelisten: null };

// A-106 (0.11.0): Wertelisten einmal laden; Kategorien/Rollen/Arten kommen aus der DB (alphabetisch)
async function ladeWertelisten() {
  if (!state.wertelisten) state.wertelisten = await api("/wertelisten");
  return state.wertelisten;
}
const kategorienTexte = () => (state.wertelisten?.zahlung_kategorie || []).map((x) => x.text);

// replaceChildren nimmt Knoten/Text einzeln: verschachtelte Listen auflösen und null/false überspringen
// (sonst erscheinen „null“ oder die Link-Adresse als Text)
const _replaceChildren = Element.prototype.replaceChildren;
Element.prototype.replaceChildren = function (...kids) {
  return _replaceChildren.apply(this, kids.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
};

const SVG_NS = "http://www.w3.org/2000/svg";
const SVG_TAGS = new Set(["svg", "path", "rect", "ellipse", "circle", "polygon"]);
function h(tag, attrs, ...kids) {
  const e = SVG_TAGS.has(tag) ? document.createElementNS(SVG_NS, tag) : document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.setAttribute("class", v);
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

// Inline-Bestätigung (0.9.1) statt der nativen Browser-Abfragen: klappt im Panel-Stil (section.neu-panel) direkt unter dem Auslöser auf.
// bestaetigen(titel, { text, grund, eingabe: { label, placeholder }, ok, gefahr, anker, ziel }) → Promise<{ grund, wert } | null>
// (null = Abbrechen/Escape). `grund`: Pflicht-Grundfeld; `eingabe`: zusätzliches Pflichtfeld (Rückgabe `wert`);
// `hinweis`: nur Mitteilung, ein Knopf (kein Abbrechen); `anker`: Auslöser (Standard: zuletzt geklicktes Bedienelement), das Panel erscheint hinter dessen Zeile; `ziel`: stattdessen vorn in diesen Container.
let letzterKlick = null;
document.addEventListener("click", (e) => { letzterKlick = e.target.closest ? e.target.closest("button,a,select") : null; }, true);
let offeneBestaetigung = null;
function bestaetigen(titel, opt = {}) {
  if (offeneBestaetigung) offeneBestaetigung(null);
  return new Promise((resolve) => {
    const anker = opt.anker || letzterKlick;
    const fehler = h("div");
    const wert = opt.eingabe ? h("input", { required: true, type: opt.eingabe.type || "text", placeholder: opt.eingabe.placeholder || "", value: opt.eingabe.value || "", "aria-label": opt.eingabe.label }) : null;
    const grund = opt.grund ? h("input", { required: true, placeholder: "Grund (Pflicht)", "aria-label": "Grund (Pflicht)" }) : null;
    const abbrechen = h("button", { type: "button", class: "sek" }, "Abbrechen");
    const panel = h("section", { class: "neu-panel bestaetigung" + (opt.gefahr ? " gefahr" : ""), role: "group", "aria-label": titel },
      h("div", { class: "listHead" }, h("h2", {}, titel)),
      opt.text ? h("p", { class: "bestaetigung-text" }, opt.text) : null,
      h("form", { class: "grid", onsubmit: (e) => {
        e.preventDefault();
        if (wert && !wert.value.trim()) { meldung(fehler, `${opt.eingabe.label} fehlt`); wert.focus(); return; }
        if (grund && !grund.value.trim()) { meldung(fehler, "Der Grund ist Pflicht"); grund.focus(); return; }
        fertig({ grund: grund ? grund.value.trim() : "", wert: wert ? wert.value.trim() : "" });
      } },
      wert ? fld(opt.eingabe.label, wert, "voll") : null, grund ? fld("Grund", grund, "voll") : null,
      h("div", { class: "voll row" }, h("button", { type: "submit", class: opt.gefahr ? "gefahr" : "" }, opt.ok || "Bestätigen"), opt.hinweis ? null : abbrechen), fehler));
    const fertig = (ergebnis) => { offeneBestaetigung = null; panel.remove(); if (anker && anker.isConnected) anker.focus?.({ preventScroll: true }); resolve(ergebnis); };
    offeneBestaetigung = fertig;
    abbrechen.addEventListener("click", () => fertig(null));
    panel.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fertig(null); } });
    if (opt.ziel) opt.ziel.prepend(panel);
    else if (anker && anker.isConnected) (anker.closest(".item, .anhang, .row, p, label") || anker).after(panel);
    else $app.prepend(panel);
    panel.scrollIntoView({ block: "nearest" });
    (wert || grund || abbrechen).focus({ preventScroll: true });
  });
}

// W3 (A-107/U-18): Abbrechen-Rückfrage überall — aber nur, wenn sich ein Feld geändert hat.
// Schnappschuss = alle input/select/textarea mit value/checked, beim Öffnen erzeugt; Datei-Felder sind
// vom Browser nicht auslesbar und werden nicht verglichen. Sidebar-/Link-Navigation bleibt unberührt.
function formSchnappschuss(form) {
  return [...form.querySelectorAll("input,select,textarea")].filter((f) => f.type !== "file")
    .map((f) => [f, f.type === "checkbox" || f.type === "radio" ? f.checked : f.value]);
}
function formGeaendert(form, initial) {
  const jetzt = new Map(formSchnappschuss(form));
  return initial.some(([f, v]) => !jetzt.has(f) || jetzt.get(f) !== v);
}
async function verwerfenPruefen(form, initial) {
  if (!formGeaendert(form, initial)) return true;
  return !!await bestaetigen("Erfassen beenden?", { text: "Geänderte Eingaben werden verworfen.", ok: "Verwerfen", gefahr: true });
}
// Abbrechen-Wege der Formulare: Knopf (schließen per Funktion) oder Link (href ansteuern)
const abbrechenKnopf = (form, initial, schliessen, text = "Abbrechen") => h("button", {
  type: "button", class: "sek", onclick: async (e) => {
    e.preventDefault();
    if (await verwerfenPruefen(form, initial)) schliessen();
  } }, text);
// 0.12.0-Fix (W3-Regression aus 0.11.0): stand `abbrechenKnopf(form, …)` innerhalb des
// `const form = h(…)`-Initialisierers, warf die Seite „Cannot access 'form' before
// initialization“ (Buchungs-/Objekt-/Kontakt-/Mietverhältnis-Detail, Eintrag bearbeiten).
// Der Platzhalter wird per Mikrotask ersetzt, sobald das Formular existiert.
const abbrechenPlatz = (holeForm, schliessen, text = "Abbrechen") => {
  const platz = h("span", {});
  queueMicrotask(() => {
    const f = holeForm();
    platz.replaceWith(abbrechenKnopf(f, formSchnappschuss(f), schliessen, text));
  });
  return platz;
};
const abbrechenLink = (form, initial, href, text = "Abbrechen") => h("a", {
  class: "btn sek", href, onclick: async (e) => {
    e.preventDefault();
    if (await verwerfenPruefen(form, initial)) location.hash = href;
  } }, text);

// ---------------------------------------------------------------- Login
function showLogin() {
  const out = h("div");
  const pw = h("input", { type: "password", placeholder: "Passwort", autocomplete: "current-password", required: true });
  const form = h("form", { class: "login", onsubmit: async (e) => {
    e.preventDefault();
    try { await api("/login", { json: { passwort: pw.value } }); location.hash = "#/dashboard"; start(); }
    catch (err) { meldung(out, err.message); }
  } }, h("h1", { class: "login-brand" }, logoMark("login-mark"), h("span", {}, h("strong", {}, "Reimora"), h("small", {}, "Vermietung"))), pw, h("button", { type: "submit" }, "Anmelden"), out);
  document.body.classList.remove("menu-offen", "hat-unter", "dialog-open");
  $app.replaceChildren(form);
  pw.focus();
}

// ---------------------------------------------------------------- Icons und Split-Board-Rahmen
const ICONS = {
  dashboard: [["rect", { x: 3, y: 3, width: 7, height: 9, rx: 1.5 }], ["rect", { x: 14, y: 3, width: 7, height: 5, rx: 1.5 }], ["rect", { x: 14, y: 12, width: 7, height: 9, rx: 1.5 }], ["rect", { x: 3, y: 16, width: 7, height: 5, rx: 1.5 }]],
  tickets: [["path", { d: "M4 5a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-5 4V5z" }]],
  buchungen: [["path", { d: "M6 3h12v18l-2-1.5L14 21l-2-1.5L10 21l-2-1.5L6 21V3z" }], ["path", { d: "M9 8h6M9 12h6" }]],
  auswertungen: [["path", { d: "M4 20V10M10 20V4M16 20v-7M22 20H2" }]],
  daten: [["ellipse", { cx: 12, cy: 5, rx: 8, ry: 3 }], ["path", { d: "M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" }]],
  suche: [["circle", { cx: 11, cy: 11, r: 7 }], ["path", { d: "m20 20-3.5-3.5" }]],
  admin: [["circle", { cx: 12, cy: 12, r: 3 }], ["path", { d: "M19 12a7 7 0 0 0-.1-1.2l2-1.6-2-3.4-2.4 1a7 7 0 0 0-2-1.2L14 3h-4l-.5 2.6a7 7 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.6A7 7 0 0 0 5 12c0 .4 0 .8.1 1.2l-2 1.6 2 3.4 2.4-1a7 7 0 0 0 2 1.2L10 21h4l.5-2.6a7 7 0 0 0 2-1.2l2.4 1 2-3.4-2-1.6c.1-.4.1-.8.1-1.2z" }]],
  sun: [["circle", { cx: 12, cy: 12, r: 4 }], ["path", { d: "M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" }]],
  moon: [["path", { d: "M20 15.5A8.5 8.5 0 0 1 8.5 4 8.5 8.5 0 1 0 20 15.5z" }]],
  plus: [["path", { d: "M12 5v14M5 12h14" }]],
  close: [["path", { d: "m6 6 12 12M18 6 6 18" }]],
  again: [["path", { d: "M3 12a9 9 0 1 0 3-6.7L3 8" }], ["path", { d: "M3 3v5h5" }]],
  trend: [["path", { d: "M3 17l6-6 4 4 8-8" }], ["path", { d: "M14 7h7v7" }]],
  card: [["rect", { x: 3, y: 5, width: 18, height: 14, rx: 2 }], ["path", { d: "M3 10h18" }]],
  tool: [["path", { d: "M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18v3h3l6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.1-.7-.7-2.1 2.4-2.8z" }]],
  paperclip: [["path", { d: "m21.4 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l9.9-9.9a4 4 0 0 1 5.66 5.66l-9.9 9.9a2 2 0 0 1-2.83-2.83l9.2-9.19" }]],
  trash: [["path", { d: "M3 6h18M8 6V4h8v2m3 0-1 14H6L5 6m4 4v6m6-6v6" }]],
  check: [["path", { d: "m5 12 4 4L19 6" }]],
  chevron: [["path", { d: "m6 9 6 6 6-6" }]],
  key: [["circle", { cx: 8, cy: 15, r: 4 }], ["path", { d: "m11 12 9-9M16 7l3 3" }]],
  home: [["path", { d: "M3 11 12 3l9 8v10h-6v-6H9v6H3V11z" }]],
  person: [["circle", { cx: 12, cy: 8, r: 4 }], ["path", { d: "M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7" }]],
};
function icon(name, cls = "") {
  const svg = h("svg", { class: cls, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": "1.8", "aria-hidden": "true", focusable: "false" });
  svg.replaceChildren(...(ICONS[name] || []).map(([tag, attrs]) => h(tag, attrs)));
  return svg;
}
function logoMark(cls = "logoMark") {
  return h("svg", { class: cls, viewBox: "99 82 328 352", "aria-hidden": "true", focusable: "false" },
    h("polygon", { points: "141.75,126 193.75,92 193.75,118 141.75,152", fill: "var(--logo-light)" }),
    h("polygon", { points: "141.75,242 193.75,208 193.75,424 141.75,424", fill: "var(--logo-light)" }),
    h("polygon", { points: "109.25,188.4 129.25,175.2 129.25,235.2 109.25,248.4", fill: "var(--accent)" }),
    h("path", { d: "M 141.75,167 L 255.75,92 L 369.75,168 C 415.75,199 415.75,263 369.75,294 L 255.75,370 L 207.75,338 L 207.75,278 L 255.75,310 L 331.75,259 C 353.75,244 353.75,218 331.75,203 L 255.75,152 L 141.75,227 Z", fill: "var(--accent)" }),
    h("polygon", { points: "267.75,378 312.75,348 404.25,409 404.25,424 336.75,424", fill: "var(--logo-light)" }));
}
const BEREICHE = [["dashboard", "Dashboard", "dashboard"], ["tickets", "Tickets", "tickets"], ["buchungen", "Buchungen", "buchungen"], ["auswertungen", "Auswertungen", "auswertungen"], ["daten", "Daten", "daten"]];
const DATEN_SEITEN = [["mietverhaeltnisse", "Mietverhältnisse", "key"], ["objekte", "Objekte", "home"], ["kontakte", "Kontakte", "person"], ["handwerker", "Handwerker", "tool"], ["wege", "WEG", "card"]];
const ADMIN_SEITEN = [["betrieb", "Betrieb", "admin"], ["einstellungen", "Einstellungen", "key"]];   // W0: #/admin = Betrieb
const NUTZER = "Sören Reimers";
const NAV_DATEN_KEY = "reimora-nav-daten";
const NAV_ADMIN_KEY = "reimora-nav-admin";
let objektLabelPromise = null;
async function objektLabel() {
  if (!objektLabelPromise) objektLabelPromise = Promise.all([api("/mietverhaeltnisse"), api("/objekte")]).then(([mvs, objekte]) => {
    const heute = lokalHeute();
    const aktiv = mvs.find((m) => m.beginn <= heute && (!m.ende || m.ende >= heute));
    const naechstes = mvs.find((m) => m.beginn > heute);
    const mv = aktiv || naechstes || mvs[0];
    if (!mv) return "Vermietung";
    const objekt = objekte.find((o) => o.id === mv.objekt_id);
    return `${objekt?.typ === "vermietet" ? "WOHNUNG" : "OBJEKT"} · ${objekt?.bezeichnung || mv.objekt}`;
  }).catch(() => "Vermietung");
  return objektLabelPromise;
}
function aktualisiereThemeKnopf() {
  const dunkel = document.documentElement.dataset.theme === "dark";
  document.querySelectorAll("[data-theme-toggle]").forEach((b) => {
    b.setAttribute("aria-pressed", String(dunkel));
    b.setAttribute("aria-label", dunkel ? "Zum Tag-Thema wechseln" : "Zum Nacht-Thema wechseln");
  });
}
function themeWechseln() {
  const dunkel = document.documentElement.dataset.theme !== "dark";
  document.documentElement.dataset.theme = dunkel ? "dark" : "light";
  localStorage.setItem("reimora-theme", dunkel ? "dark" : "light");
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = dunkel ? "#0f1413" : "#1d2423";
  aktualisiereThemeKnopf();
}
const FAB_ZIELE = { dashboard: ["#/buchungen?neu=1", "Buchung erfassen"], buchungen: ["#/buchungen?neu=1", "Buchung erfassen"],
  auswertungen: ["#/buchungen?neu=1", "Buchung erfassen"], tickets: ["#/tickets?neu=1", "Ticket erfassen"] };

function rahmen(bereich, inhalt, titel, datenSeite, aktion = null, meta = null, fab, adminSeite) {   // fab: undefined = passend zur Seite, "" = FAB aus; adminSeite: "betrieb"|"einstellungen" (W0)
  const aktuell = (id) => bereich === id;
  const navLink = ([id, name, ico]) => h("a", {
    href: id === "daten" ? "#/daten/mietverhaeltnisse" : "#/" + id,
    class: aktuell(id) ? "active" : "",
    "aria-current": (aktuell(id) && !datenSeite) ? "page" : null,
  }, icon(ico), h("span", {}, name));
  const objekt = h("div", { class: "obj" }, "Vermietung");
  objektLabel().then((label) => { if (objekt.isConnected) objekt.textContent = label; });
  const themeDesktop = h("button", { class: "themeSwitch", type: "button", "data-theme-toggle": "", "aria-pressed": "false", onclick: themeWechseln },
    h("span", {}, icon("sun"), "Darstellung"),
    h("span", { class: "themePill", "aria-hidden": "true" }, h("i", {}, icon("sun")), h("i", {}, icon("moon"))));
  // „Daten“ als Akkordeon (nur Desktop-Sidebar): Standard zugeklappt, auf Daten-Unterseiten offen, Zustand in localStorage
  let gemerkt = false;
  try { gemerkt = localStorage.getItem(NAV_DATEN_KEY) === "1"; } catch (_) { /* Speicher gesperrt */ }
  const datenOffen = !!datenSeite || gemerkt;
  const sub = h("div", { class: "sub", id: "nav-daten-sub", hidden: !datenOffen }, DATEN_SEITEN.map(([id, name, ico]) => h("a", {
    href: "#/daten/" + id,
    class: datenSeite === id ? "active" : "",
    "aria-current": datenSeite === id ? "page" : null,
  }, icon(ico), h("span", {}, name))));
  const toggle = h("button", { class: "subToggle", type: "button", "aria-expanded": String(datenOffen), "aria-controls": "nav-daten-sub", "aria-label": "Daten-Unterseiten ein- oder ausklappen", onclick: () => {
    const offen = sub.hidden;
    sub.hidden = !offen; toggle.setAttribute("aria-expanded", String(offen));
    try { localStorage.setItem(NAV_DATEN_KEY, offen ? "1" : "0"); } catch (_) { /* Speicher gesperrt */ }
  } }, icon("chevron"));
  const nav = h("nav", { class: "nav", "aria-label": "Hauptnavigation" },
    BEREICHE.map(([id, name, ico]) => id === "daten" ? h("div", { class: "navRow" }, navLink([id, name, ico]), toggle) : navLink([id, name, ico])),
    sub);
  // W0: Admin als Akkordeon wie „Daten“ — Unterseiten Betrieb (#/admin) und Einstellungen
  let adminGem = false;
  try { adminGem = localStorage.getItem(NAV_ADMIN_KEY) === "1"; } catch (_) { /* Speicher gesperrt */ }
  const adminOffen = !!adminSeite || adminGem;
  const adminAktiv = (id) => (adminSeite || "betrieb") === id;
  const adminSub = h("div", { class: "sub", id: "nav-admin-sub", hidden: !adminOffen }, ADMIN_SEITEN.map(([id, name, ico]) => h("a", {
    href: id === "betrieb" ? "#/admin" : "#/admin/" + id,
    class: adminAktiv(id) ? "active" : "",
    "aria-current": adminAktiv(id) ? "page" : null,
  }, icon(ico), h("span", {}, name))));
  const adminToggle = h("button", { class: "subToggle", type: "button", "aria-expanded": String(adminOffen), "aria-controls": "nav-admin-sub", "aria-label": "Admin-Unterseiten ein- oder ausklappen", onclick: () => {
    const offen = adminSub.hidden;
    adminSub.hidden = !offen; adminToggle.setAttribute("aria-expanded", String(offen));
    try { localStorage.setItem(NAV_ADMIN_KEY, offen ? "1" : "0"); } catch (_) { /* Speicher gesperrt */ }
  } }, icon("chevron"));
  const sidebar = h("aside", { class: "side" },
    h("a", { class: "logoRow", href: "#/dashboard", "aria-label": "Reimora Startseite" },
      logoMark(), h("span", { class: "brand" }, h("span", {}, "Reimora"), h("small", {}, objekt))),
    nav,
    h("div", { class: "sideFoot" }, themeDesktop,
      h("a", { href: "#/suche", class: aktuell("suche") ? "active" : "", "aria-current": aktuell("suche") ? "page" : null }, icon("suche"), "Suche"),
      h("div", { class: "navRow" }, h("a", {
        href: "#/admin", class: aktuell("admin") ? "active" : "",
        "aria-current": aktuell("admin") && !adminSeite ? "page" : null,
      }, icon("admin"), h("span", {}, "Admin")), adminToggle),
      adminSub,
      h("div", { class: "user" }, h("span", { class: "avatar" }, initiale(NUTZER)), h("span", {}, h("b", {}, NUTZER), h("small", {}, "Vermieter")))));
  // W9: mobil Lupe (Suche) und Zahnrad (Admin) in den Kopf, gleicher Stil wie der Theme-Knopf
  const mobileHead = h("header", { class: "mHead" }, logoMark(), h("b", {}, "Reimora", h("span", {}, ".")),
    h("a", { class: "mKopf mKopf-suche", href: "#/suche", "aria-label": "Suche" }, icon("suche")),
    h("a", { class: "mKopf", href: "#/admin", "aria-label": "Einstellungen" }, icon("admin")),
    h("button", { class: "mobileTheme", type: "button", "data-theme-toggle": "", "aria-pressed": "false", onclick: themeWechseln }, icon("sun"), icon("moon")));
  const main = h("main", { class: "main" }, mobileHead,
    h("header", { class: "titleRow" }, h("div", { class: "title-group" }, h("h1", { class: "page-title" }, titel || "Reimora"), meta ? h("p", { class: "page-date" }, meta) : null), aktion), inhalt);
  const tabbar = h("nav", { class: "tabbar", "aria-label": "Mobilnavigation" },
    [["dashboard", "Start", "dashboard"], ["tickets", "Tickets", "tickets"], ["buchungen", "Buchungen", "buchungen"], ["auswertungen", "Auswertung", "auswertungen"], ["daten", "Daten", "daten"]].map(([id, name, ico]) =>
      h("a", { href: id === "daten" ? "#/daten" : "#/" + id, class: aktuell(id) ? "active" : "", "aria-current": aktuell(id) ? "page" : null }, icon(ico), h("span", {}, name))));
  // FAB kontextbezogen (U-20/A2): Liste/Übersicht → passendes Anlegen, Detail/Formular-Seiten → aus
  let fabZiel = fab;
  if (fabZiel === undefined) {
    if (datenSeite) fabZiel = ["#/daten/" + datenSeite + "?neu=1", NEU_TEXT[datenSeite] || "Eintrag erfassen"];
    else fabZiel = FAB_ZIELE[bereich] || null;
  }
  const fabEl = fabZiel ? h("a", { class: "fab", href: fabZiel[0], "aria-label": fabZiel[1] }, icon("plus")) : null;
  $app.querySelectorAll("[inert]").forEach((el) => el.removeAttribute("inert"));
  document.body.classList.remove("menu-offen", "dialog-open", "panel-offen");
  $app.replaceChildren(h("div", { class: "app-shell" }, sidebar, main), tabbar, fabEl);
  aktualisiereThemeKnopf();
  window.scrollTo(0, 0);
  if (typeof betriebBanner === "function") betriebBanner();
}

function hashQuery() { return new URLSearchParams((location.hash.split("?")[1] || "")); }
function hashPath() { return (location.hash.slice(2).split("?")[0] || "dashboard").split("/"); }

// Mehrfachauswahl-Filter (U-22/A8): Knopf im Select-Look öffnet ein Häkchen-Panel unter dem Feld;
// „alle …" setzt zurück. Klick außerhalb schließt alle offenen Panels.
function filterWerte(roh, erlaubt) {
  return [...new Set((roh || "").split(",").map((s) => s.trim()).filter((v) => v && erlaubt.includes(v)))];
}
function mehrfachFeld(leerLabel, werte, gesetzt, waehlen) {
  const btn = h("button", { type: "button", class: "mselect", "aria-expanded": "false", "aria-haspopup": "true" });
  const panel = h("div", { class: "mselect-panel", hidden: true });
  const synch = () => btn.replaceChildren(h("span", { class: "mselect-text" }, gesetzt.size ? [...gesetzt].join(", ") : leerLabel), icon("chevron"));
  btn.addEventListener("click", (e) => { e.stopPropagation(); panel.hidden = !panel.hidden; btn.setAttribute("aria-expanded", String(!panel.hidden)); });
  const zeilen = werte.map(([wert, label]) => {
    const cb = h("input", { type: "checkbox", checked: gesetzt.has(wert) });
    cb.addEventListener("change", () => { if (cb.checked) gesetzt.add(wert); else gesetzt.delete(wert); synch(); waehlen(); });
    return h("label", { class: "mselect-option" }, cb, h("span", {}, label));
  });
  panel.replaceChildren(...zeilen, h("button", { type: "button", class: "sek mselect-alles", onclick: (e) => {
    e.stopPropagation(); gesetzt.clear(); for (const l of zeilen) l.firstChild.checked = false; synch(); waehlen();
  } }, "alle …"));
  const wrap = h("div", { class: "mselect-wrap" }, btn, panel);
  wrap.addEventListener("click", (e) => e.stopPropagation());
  synch();
  return wrap;
}
document.addEventListener("click", () => {
  document.querySelectorAll(".mselect-panel:not([hidden])").forEach((p) => {
    p.hidden = true;
    p.parentElement?.querySelector(".mselect")?.setAttribute("aria-expanded", "false");
  });
});

function zahlenZelle(label, wert, detail, punkt = "", warnung = false, href = null) {
  return h(href ? "a" : "div", { class: "number-cell", href },
    h("div", { class: "number-label" }, punkt ? h("span", { class: "dot" + (punkt === "open" ? " open" : "") }) : null, label),
    h("strong", { class: warnung ? "warn" : "" }, wert), h("small", {}, detail));
}

// Offene Posten (aktiv, unbezahlt, weder Storno noch storniert) — gleiche Definition für Kacheln, Filter und Suche
const istOffen = (x) => x.status === "aktiv" && x.bezahlt === "nein" && !x.storno_von_id && !x.storniert_durch_id;
const STATUS_FILTER = {
  offen: istOffen,
  bezahlt: (x) => x.status === "aktiv" && x.bezahlt === "ja" && !x.storno_von_id && !x.storniert_durch_id,
  storno: (x) => !!(x.storno_von_id || x.storniert_durch_id),
};
const STATUS_OPTIONEN = [["offen", "Offen"], ["bezahlt", "Bezahlt"], ["storno", "Storno / storniert"]];
const buchungStatus = (z) => z.storniert_durch_id ? "Storniert" : z.storno_von_id ? "Storno" : z.bezahlt === "ja" ? "Bezahlt" : z.bezahlt === "nein" ? "Offen" : z.bezahlt === "n/a" ? "entfällt" : z.bezahlt;
const offenLink = (jahr) => `#/buchungen?jahr=${jahr}&status=offen`;

function zahlenReihe(...zellen) { return h("div", { class: "open-numbers" }, zellen); }

function mieterKarte(m) {
  const rs = m.warnung_cent > 0 ? `Rückstand ${m.warnung} € (mahnreif)` : m.rueckstand_cent > 0 ? `fällig ${m.rueckstand} € (Warnung ab 15.)` : "kein Rückstand";
  return h("a", { class: "card card-link" + (m.warnung_cent > 0 ? " warn" : ""), href: "#/mietverhaeltnis/" + m.id },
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
  const box = h("div");
  const heute = new Date();
  const meta = `${heute.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" })} · ${heute.toLocaleDateString("de-DE", { month: "long" })}`;
  const aktion = h("a", { class: "title-action", href: "#/buchungen?neu=1" }, "Buchung erfassen");
  rahmen("dashboard", box, "Dashboard", null, aktion, meta);
  await guard(box, async () => {
    const u = await api("/uebersicht"); state.jahre = u.jahre; state.jahr = u.jahr;
    const offeneZahlungen = await api(`/zahlungen?jahr=${u.jahr}&bezahlt=nein`);
    const offen = offeneZahlungen.filter(istOffen);
    const naechsteFaelligkeit = offen.map((x) => x.faellig).filter(Boolean).sort()[0];
    const aktiv = u.mietverhaeltnisse.filter((m) => m.aktiv);
    const kuenftig = u.mietverhaeltnisse.filter((m) => m.status === "künftig" || (!m.status && !m.aktiv && m.beginn > u.heute));
    const monate = await offeneMonatsvorgaenge().catch(() => []);       // B2/B5: offene Monatsvorgänge mitzählen
    const letzteMonate = monate.filter((x) => x.ueberfaellig);
    box.replaceChildren(h("h2", {}, `Lage ${u.jahr}`), zahlenReihe(
      zahlenZelle("Bezahlt", u.werte.anzeige.bezahlt + " €", u.jahr + " gesamt", "bezahlt", false, `#/buchungen?jahr=${u.jahr}&status=bezahlt`),
      zahlenZelle("Offen", u.werte.anzeige.offen + " €", offen.length === 1 ? "1 offener Posten" : offen.length + " offene Posten", "open", u.werte.offen_cent > 0, offenLink(u.jahr)),
      zahlenZelle("Offene Posten", String(offen.length + monate.length), monate.length ? `${monate.length} Monatsvorgang${monate.length === 1 ? "" : "e"} dabei` : "im ausgewählten Jahr", "", false, offenLink(u.jahr))),
      letzteMonate.length ? h("p", { class: "warn" }, `Offen aus vergangenen Monaten: ${letzteMonate.map((x) => x.titel.replace(/^(Mieteingang|WEG-Zahlung) /, "")).join(", ")} — `,
        h("a", { href: "#/buchungen?status=offen" }, "jetzt bestätigen")) : null,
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
const katTextFuer = (schluessel) => (state.wertelisten?.zahlung_kategorie || []).find((x) => x.schluessel === schluessel)?.text;

async function viewAuswertungen() {
  const box = h("div"); rahmen("auswertungen", box, "Auswertungen", null, null, "Jahreswerte der Vermietung");
  await guard(box, async () => {
    const q = hashQuery();
    await ladeWertelisten();
    const [u, konfig] = await Promise.all([api("/uebersicht"), api("/einstellungen/auswertung")]);
    state.jahre = u.jahre;
    const jahr = +(q.get("jahr") || state.jahr || u.jahr);
    // W2: „Selbst filtern“ ändert die Jahreswerte nicht; der Zustand steht nur in der URL
    const fKat = new Set(filterWerte(q.get("kategorien"), kategorienTexte()));
    const fVon = q.get("von") || "", fBis = q.get("bis") || "";
    const fParams = new URLSearchParams();
    if (fKat.size) fParams.set("kategorien", [...fKat].join(","));
    if (fVon) fParams.set("von", fVon);
    if (fBis) fParams.set("bis", fBis);
    const [w, offeneZahlungen, ruecklage] = await Promise.all([
      api("/auswertung/" + jahr + (fParams.size ? "?" + fParams : "")),
      api(`/zahlungen?jahr=${jahr}&bezahlt=nein`), api("/ruecklage")]);
    const offen = offeneZahlungen.filter(istOffen);
    const msg = h("div");
    const sel = h("select", { "aria-label": "Steuerjahr", onchange: (e) => { state.jahr = +e.target.value; location.hash = "#/auswertungen?jahr=" + e.target.value; } },
      (u.jahre.length ? u.jahre : [jahr]).map((j) => h("option", { value: j, selected: j === jahr }, j)));
    // W5: jede Zahl mit filterbarer Menge ist ein Link auf die gefilterte Buchungsliste
    const links = {
      gesamt: `#/buchungen?jahr=${jahr}`,
      afa_wohnung_leitwert: `#/buchungen?jahr=${jahr}&steuerart=AfA Wohnung`,
      afa_wohnung_davon_bezahlt: `#/buchungen?jahr=${jahr}&steuerart=AfA Wohnung&status=bezahlt`,
      afa_kueche_leitwert: `#/buchungen?jahr=${jahr}&steuerart=AfA Küche`,
      finanzierung: `#/buchungen?jahr=${jahr}&steuerart=Finanzierung`,
      sofort: `#/buchungen?jahr=${jahr}&steuerart=Sofort`,
      zinsen: `#/buchungen?jahr=${jahr}&kategorie=${katTextFuer("zinsen") || "Zinsen"}`,
      tilgung: `#/buchungen?jahr=${jahr}&kategorie=${katTextFuer("tilgung") || "Tilgung"}`,
      ruecklage: `#/buchungen?jahr=${jahr}&kategorie=${katTextFuer("erhaltungsruecklage") || "Erhaltungsrücklage"}`,
      weg_topf_zufluss_jahr: `#/buchungen?jahr=${jahr}&kategorie=${[katTextFuer("hausgeld"), katTextFuer("vorschuss_weg")].filter(Boolean).join(",")}`,
      ruecklage_zugefuehrt_jahr: `#/buchungen?jahr=${jahr}&kategorie=${katTextFuer("erhaltungsruecklage") || "Erhaltungsrücklage"}`,
      weg_topf_minderung_jahr: `#/buchungen?jahr=${jahr}&weg_topf=1`,
      // 0.12.0: Einnahmen — Texte aller Einnahme-Kategorien (gilt_fuer einnahme|beide), analog weg_topf_zufluss_jahr
      einnahmen: `#/buchungen?jahr=${jahr}&richtung=Einnahme&kategorie=${(state.wertelisten?.zahlung_kategorie || [])
        .filter((x) => x.gilt_fuer === "einnahme" || x.gilt_fuer === "beide").map((x) => x.text).join(",")}`,
    };
    // W2: Anzeige-Auswahl (einstellung auswertung_anzeige, fehlt/leer = alles); leere Gruppe entfällt
    const auswahl = konfig.auswahl || [];
    const gruppen = konfig.gruppen || [];
    const jahrLabel = (k) => k.endsWith("_jahr") ? ` ${jahr}` : "";
    const dlBlock = (gruppe) => {
      const kandidaten = gruppe.kandidaten.filter((x) => !auswahl.length || auswahl.includes(x.schluessel));
      if (!kandidaten.length) return null;
      return h("section", { class: "year-values-section" },
        h("div", { class: "listHead" }, h("h2", {}, gruppe.name), h("span", {}, String(jahr))),
        h("dl", { class: "year-values" }, kandidaten.flatMap((x) => {
          const betrag = w.anzeige[x.schluessel];
          if (betrag === undefined) return null;
          return [h("dt", {}, x.label + jahrLabel(x.schluessel)),
            links[x.schluessel] ? h("dd", {}, h("a", { href: links[x.schluessel] }, betrag + " €")) : h("dd", {}, betrag + " €")];
        })),
        gruppe.name === "WEG-Topf und Rücklage" ? h("p", { class: "muted" }, "WEG-Topf = Hausgeld und Vorschuss an die WEG, abzüglich der Ausgaben, die Sie in der Buchung als „mindert WEG-Topf“ markiert haben (Betrag = Ihr Anteil laut WEG). Der Vorschuss zählt in keiner Kosten- oder Steuersumme.") : null,
        gruppe.name === "Steuer" ? [
          (w.einnahmen_je_kategorie || []).length ? h("div", { class: "liste" }, w.einnahmen_je_kategorie.map((x) =>
            h("div", { class: "item" }, h("div", { class: "t" }, x.kategorie), h("div", { class: "s" }, `${x.anzahl_zeilen} Zeile${x.anzahl_zeilen === 1 ? "" : "n"}`),
              h("div", { class: "b" }, euro(x.betrag_cent))))) : null,
          h("p", { class: "muted" }, "Einkünfte = Einnahmen − Finanzierung − Sofort − AfA (Überschuss der Werbungskosten). Die AfA-Werte sind gerechnet, die gebuchten AfA-Basisbeträge stehen oben."),
        ] : null);
    };
    // W2: „Selbst filtern“ — Kategorien (Mehrfachauswahl), von/bis, Anwenden; Ergebnis unten
    const fKatFeld = mehrfachFeld("alle Kategorien", kategorienTexte().map((k) => [k, k]), fKat, () => {});
    const fVonFeld = h("input", { type: "date", value: fVon, "aria-label": "von" }), fBisFeld = h("input", { type: "date", value: fBis, "aria-label": "bis" });
    const anwenden = () => {
      const n = new URLSearchParams({ jahr: String(jahr) });
      if (fKat.size) n.set("kategorien", [...fKat].join(","));
      if (fVonFeld.value) n.set("von", fVonFeld.value);
      if (fBisFeld.value) n.set("bis", fBisFeld.value);
      location.hash = "#/auswertungen?" + n;
    };
    const f = w.filter;
    const filterBlock = h("section", { class: "year-values-section" },
      h("div", { class: "listHead" }, h("h2", {}, "Selbst filtern"), h("span", {}, String(jahr))),
      h("p", { class: "muted" }, "Filtert die Zeilen des Jahres für sich — die Jahreswerte oben bleiben unverändert."),
      h("div", { class: "booking-filters" }, fKatFeld, fVonFeld, fBisFeld, h("button", { onclick: anwenden }, "Anwenden")),
      f ? [
        zahlenReihe(
          zahlenZelle("Summe", f.gesamt_cent === 0 ? "0,00 €" : euro(f.gesamt_cent), `${f.anzahl_zeilen} Zeile${f.anzahl_zeilen === 1 ? "" : "n"}`),
          zahlenZelle("bezahlt", f.bezahlt_cent === 0 ? "0,00 €" : euro(f.bezahlt_cent), "", "bezahlt"),
          zahlenZelle("offen", f.offen_cent === 0 ? "0,00 €" : euro(f.offen_cent), "", "open", f.offen_cent > 0),
          zahlenZelle("Zeilen", String(f.anzahl_zeilen), "im Filter")),
        f.kategorien ? h("p", { class: "muted" }, `Kategorien: ${f.kategorien.join(", ")}` + (f.von || f.bis ? ` · ${f.von ? "ab " + fmtD(f.von) : ""}${f.von && f.bis ? " " : ""}${f.bis ? "bis " + fmtD(f.bis) : ""}` : "")) : null,
        f.je_kategorie.length ? h("div", { class: "liste" }, f.je_kategorie.map((x) => h("div", { class: "item" },
          h("div", { class: "t" }, x.kategorie), h("div", { class: "s" }, `${x.anzahl_zeilen} Zeile${x.anzahl_zeilen === 1 ? "" : "n"}`),
          h("div", { class: "b" }, `${euro(x.gesamt_cent)} gesamt · ${euro(x.bezahlt_cent)} bezahlt · ${euro(x.offen_cent)} offen`)))) : null,
      ] : null);
    box.replaceChildren(h("div", { class: "year-picker" }, sel),
      zahlenReihe(
        zahlenZelle("Bezahlt", w.anzeige.bezahlt + " €", `${w.anzahl_zeilen} Buchungszeilen`, "bezahlt", false, `#/buchungen?jahr=${jahr}&status=bezahlt`),
        zahlenZelle("Offen", w.anzeige.offen + " €", `im Steuerjahr ${jahr}`, "open", w.offen_cent > 0, offenLink(jahr)),
        zahlenZelle("Offene Posten", String(offen.length), "unbezahlt im Steuerjahr", "", false, offenLink(jahr))),
      h("p", { class: "muted" }, `${w.anzahl_zeilen} Buchungszeilen im Jahr ${jahr}. AfA hängt an den Anschaffungskosten (inkl. offener Raten), „davon bezahlt“ ist der Zahlungsstand.`),
      ...gruppen.map(dlBlock).filter(Boolean),
      filterBlock,
      ruecklageBlock(ruecklage, jahr, () => viewAuswertungen()),
      h("h2", {}, "Export"),
      h("div", { class: "row" },
        h("button", { onclick: async () => { try { const r = await api("/exporte/finanz", { json: {} }); msg.replaceChildren(h("div", { class: "ok" }, "Finanz-Export erstellt: ", h("a", { href: r.download }, r.datei))); } catch (e) { meldung(msg, e.message); } } }, "Finanz-Export (Excel)"),
        h("a", { class: "btn sek", href: "#/admin" }, "weitere Exporte / DB-Abzug")), msg);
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

// A-106 (0.11.0): Buchungskategorien kommen aus der Werteliste (state.wertelisten, alphabetisch)
const STEUER = ["keine", "AfA Wohnung", "AfA Küche", "Finanzierung", "Sofort"];

async function viewBuchungen(oeffnen = false) {
  const box = h("div");
  const q = hashQuery();
  const panelOffen = oeffnen || q.get("neu") === "1";
  document.body.classList.remove("dialog-open");
  const heute = new Date();
  const datumZeile = `${heute.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" })} · ${heute.toLocaleDateString("de-DE", { month: "long" })}`;
  const aktion = h("a", { class: "title-action", href: "#/buchungen?neu=1" }, "Buchung erfassen");
  rahmen("buchungen", box, "Buchungen", null, aktion, datumZeile);
  await guard(box, async () => {
    await ladeWertelisten();
    const KAT = kategorienTexte();
    const u = await api("/uebersicht"); state.jahre = u.jahre;
    const jahr = q.get("jahr") || String(state.jahr || u.jahr);
    // Mehrfachfilter (U-22/A8): URL kategorie=a,b / steuerart=a,b / status=a,b — UND zwischen den Listen, ODER innerhalb.
    // W5: weg_topf=1 ist der Schalter „nur mindert WEG-Topf“ (dieselbe Menge wie die Auswertungszahl).
    const wegTopf = q.get("weg_topf") === "1";
    const katSet = new Set(filterWerte(q.get("kategorie"), KAT));
    const stSet = new Set(filterWerte(q.get("steuerart"), STEUER.slice(1)));
    const statusSet = new Set(filterWerte(q.get("status"), STATUS_OPTIONEN.map(([v]) => v)));
    const nurEinnahmen = q.get("richtung") === "Einnahme";   // 0.12.0: Einnahmen-Link der Auswertung (beide-Kategorien enthalten auch Ausgaben)
    const filterUrl = (n, p = {}) => { if (katSet.size) n.set("kategorie", [...katSet].join(",")); if (stSet.size) n.set("steuerart", [...stSet].join(",")); if (statusSet.size) n.set("status", [...statusSet].join(",")); if (wegTopf) n.set("weg_topf", "1");
      const r = "richtung" in p ? p.richtung : (nurEinnahmen ? "Einnahme" : ""); if (r) n.set("richtung", r); return n; };
    const go = (p = {}) => { const n = new URLSearchParams({ jahr, ...p }); location.hash = "#/buchungen?" + filterUrl(n, p); };
    const [z, w, offeneZahlungen] = await Promise.all([
      api(`/zahlungen?jahr=${jahr}`),
      api("/auswertung/" + jahr),
      api(`/zahlungen?jahr=${jahr}&bezahlt=nein`),
    ]);
    const datum = (x) => x.datum_zahlung || x.datum_rechnung || "";
    z.sort((a, b) => datum(b).localeCompare(datum(a)) || b.id - a.id);
    const offen = offeneZahlungen.filter(istOffen);
    const naechsteFaelligkeit = offen.map((x) => x.faellig).filter(Boolean).sort()[0];
    const zStatus = z.filter((x) => (!katSet.size || katSet.has(x.kategorie)) && (!stSet.size || stSet.has(x.steuerart))
      && (!wegTopf || x.weg_topf) && (!nurEinnahmen || x.richtung === "Einnahme")
      && (!statusSet.size || [...statusSet].some((v) => STATUS_FILTER[v](x))));
    // Offen-Filter (B2/B5): offene Monatsvorgänge stehen als eigene Einträge oben
    let monate = [];
    if ((!statusSet.size || statusSet.has("offen")) && !wegTopf) {
      monate = await offeneMonatsvorgaenge().catch(() => []);
      if (katSet.size || stSet.size || nurEinnahmen) monate = [];      // Kategorie-/Steuerart-/Richtungs-Filter gelten für Buchungen
    }
    const offenePosten = offen.length + monate.length;   // Zähler mit Monatsvorgängen (B2/B5)
    const gemischt = [...monate.map((x) => ({ monat: x })), ...zStatus.map((x) => ({ zahlung: x }))];
    const filter = filterListe(gemischt, (x) => x.monat ? monatsvorgangZeile(x.monat) : buchungZeile(x.zahlung),
      (x) => (x.monat ? [x.monat.titel, x.monat.unter] : [x.zahlung.verwendung, x.zahlung.empfaenger, x.zahlung.kategorie, x.zahlung.steuerart, x.zahlung.betrag, x.zahlung.rechnungsnr, x.zahlung.notiz, x.zahlung.datum_zahlung, buchungStatus(x.zahlung)]).filter(Boolean).join(" "),
      "Keine Buchungen.");
    const jahrSelect = h("select", { "aria-label": "Steuerjahr", onchange: (e) => { state.jahr = +e.target.value; go({ jahr: e.target.value }); } },
      (u.jahre.length ? u.jahre : [jahr]).map((j) => h("option", { value: j, selected: String(j) === jahr }, j)));
    const filterControls = h("div", { class: "booking-filters" },
      jahrSelect,
      mehrfachFeld("alle Kategorien", KAT.map((k) => [k, k]), katSet, go),
      mehrfachFeld("alle Steuerarten", STEUER.slice(1).map((s) => [s, s]), stSet, go),
      mehrfachFeld("alle Status", STATUS_OPTIONEN, statusSet, go),
      h("label", { class: "filter-check" }, h("input", { type: "checkbox", checked: wegTopf, onchange: (e) => go({ weg_topf: e.target.checked ? "1" : "" }) }), "nur mindert WEG-Topf"),
      h("label", { class: "filter-check" }, h("input", { type: "checkbox", checked: nurEinnahmen, onchange: (e) => go({ richtung: e.target.checked ? "Einnahme" : "" }) }), "nur Einnahmen"));
    const zahlen = zahlenReihe(
      zahlenZelle("Bezahlt", w.anzeige.bezahlt + " €", jahr + " gesamt", "bezahlt", false, `#/buchungen?jahr=${jahr}&status=bezahlt`),
      zahlenZelle("Offen", w.anzeige.offen + " €", offen.length === 1 ? "1 offener Posten" : offen.length + " offene Posten", "open", w.offen_cent > 0, offenLink(jahr)),
      zahlenZelle("Offene Posten", String(offenePosten), monate.length ? `${monate.length} Monatsvorgang${monate.length === 1 ? "" : "e"} dabei` : naechsteFaelligkeit ? "nächste fällig " + fmtD(naechsteFaelligkeit) : "im ausgewählten Jahr", "", false, offenLink(jahr)));
    // Anlegen klappt im Panel-Stil auf wie „Ticket erfassen“ (0.9.2): ?neu=1, section.neu-panel, „Abbrechen“
    const panel = panelOffen ? h("section", { class: "neu-panel" }) : null;
    const rueckweg = filterUrl(new URLSearchParams({ jahr }));
    for (const [key, value] of [...rueckweg]) if (!value) rueckweg.delete(key);
    let panelInitial = null;      // W3: Schnappschuss der Formulare nach dem Aufbau (nicht erst beim Klick)
    const schliessen = async () => {
      // nach erfolgreicher Buchung stehen .ok-Meldungen im Panel — dann ohne Rückfrage schließen
      if (panelInitial && !panel?.querySelector(".ok") && !(await verwerfenPruefen(panel, panelInitial))) return;
      try { sessionStorage.setItem("reimora-focus-buchung-cta", "1"); } catch (_) { /* Speicher gesperrt */ }
      location.hash = "#/buchungen" + (rueckweg.size ? "?" + rueckweg : "");
    };
    box.replaceChildren(...[panel, zahlen, filterControls,
      h("section", { class: "booking-section" },
        h("div", { class: "listHead" }, h("h2", {}, "Zuletzt erfasst"), h("span", {}, new Intl.DateTimeFormat("de-DE", { month: "long", year: "numeric" }).format(heute))),
        filter)].filter(Boolean));
    if (panel) {
      document.body.classList.add("panel-offen");                    // FAB mobil ausblenden, solange das Panel offen ist
      await viewBuchungNeu(panel, schliessen, q.get("wiederholen"));
      panelInitial = formSchnappschuss(panel);                       // W3: Ausgangszustand nach dem Vorbelegen
      panel.querySelector("input,select,textarea")?.focus();
    }
  });
  let fokusCta = false;
  try { fokusCta = !panelOffen && !!sessionStorage.getItem("reimora-focus-buchung-cta"); if (fokusCta) sessionStorage.removeItem("reimora-focus-buchung-cta"); } catch (_) { /* Speicher gesperrt */ }
  if (fokusCta) requestAnimationFrame(() => document.querySelector(".title-action")?.focus());
}

function buchungZeile(z) {
  const status = buchungStatus(z);
  const statusClass = z.bezahlt === "ja" && !z.storno_von_id && !z.storniert_durch_id ? "paid" : "openT";
  const inaktiv = z.status !== "aktiv" || !!z.storniert_durch_id || !!z.storno_von_id;
  const ico = z.kategorie_schluessel === "reparatur" ? "tool" : z.kategorie_schluessel === "miete" || z.richtung === "Einnahme" ? "card" : "trend";   // A-124: Schlüssel statt Text
  const metadata = [z.kategorie, z.empfaenger, fmtD(z.datum_zahlung || z.datum_rechnung)].filter(Boolean).join(" · ");
  return h("article", { class: "booking-row" },
    h("a", { class: "booking-row-main", href: "#/buchung/" + z.id },
      h("span", { class: "ic" }, icon(ico)),
      h("span", { class: "booking-copy" }, h("strong", {}, z.verwendung), h("small", {}, metadata), h("span", { class: "tag " + statusClass }, status),
        z.vorgangsbuchung ? h("span", { class: "tag blau" }, "Turnus") : null, z.weg_topf ? h("span", { class: "tag weg" }, "WEG-Topf") : null),
      h("span", { class: "booking-amount" }, h("strong", {}, z.betrag + " €"), h("small", {}, z.richtung || "Buchung"))),
    h("a", { class: "again" + (inaktiv ? " is-muted" : ""), href: inaktiv ? null : "#/buchungen?neu=1&wiederholen=" + z.id, "aria-label": `Aus Buchung „${z.verwendung}“ neu anlegen`, "aria-disabled": inaktiv ? "true" : null, tabindex: inaktiv ? "-1" : "0" }, icon("again"), h("span", {}, "aus dieser Buchung neu anlegen")));
}

async function viewBuchung(id) {
  const box = h("div"); rahmen("buchungen", box, "Buchungen", null, null, null, "");   // Detail: kein FAB (U-20/A2)
  try {
    await ladeWertelisten();
    const z = await api("/zahlungen/" + id);
    const msg = h("div");
    const aktion = (pfad, text, klartext, cls = "sek") => h("button", { class: cls, onclick: async () => {
      const b = await bestaetigen(`${text}?`, { text: klartext, grund: true, ok: text, gefahr: cls === "gefahr" });
      if (!b) return;
      try { await api(`/zahlungen/${id}/${pfad}`, { json: { grund: b.grund } }); viewBuchung(id); } catch (e) { meldung(msg, e.message); } } }, text);
    const anzeige = (v) => (typeof v === "string" && v.trim().toLowerCase() === "nicht vorhanden") ? "–" : v;
    const janein = (v) => v === "ja" ? "Ja" : v === "nein" ? "Nein" : v === "n/a" ? "entfällt" : v;   // U-30/A5
    // B3/U-34: Mieteingangs-Buchung zeigt die vier Positionen aus den Zuordnungen und „Datum Zahlung“ —
    // ohne Steuerart, Rechnungsnummer, Fälligkeit und WEG-Topf-Zeile. Alle anderen Buchungen bleiben wie bisher.
    const mieteBuchung = z.richtung === "Einnahme" && z.kategorie_schluessel === "miete";   // A-124: Schlüssel statt Text
    const mieteRows = [["Betrag", z.betrag + " €"], ["Steuerjahr", z.steuerjahr], ["Richtung", z.richtung],
      ["Kategorie", z.kategorie], ["Jahr", z.jahr], ["Empfänger", z.empfaenger], ["Datum Rechnung", fmtD(z.datum_rechnung)],
      ["Bezahlt", janein(z.bezahlt)], ["Datum Zahlung", fmtD(z.datum_zahlung)], ["Quelle", z.quelle],
      ["Kommentar", z.notiz], ["Herkunft", z.herkunft]];
    const andereRows = [["Betrag", z.betrag + " €"], ["Steuerjahr", z.steuerjahr], ["Richtung", z.richtung], ["Kategorie", z.kategorie], ["Steuerart", z.steuerart], ["Jahr", z.jahr],
      ["Empfänger", z.empfaenger], ["Rechnungsnr.", z.rechnungsnr], ["Datum Rechnung", fmtD(z.datum_rechnung)], ["Fälligkeit", fmtD(z.faellig)],
      ["Bezahlt", janein(z.bezahlt)], ["Datum Zahlung", fmtD(z.datum_zahlung)], ["Quelle", z.quelle], ["Kommentar", z.notiz],
      ["WEG-Topf", z.richtung === "Ausgabe" ? (z.weg_topf ? "mindert den Topf — ja" : "mindert den Topf — nein") : null], ["Herkunft", z.herkunft]];   // U-21/A6, U-30/A5: keine Status-Zeile
    const rows = (mieteBuchung ? mieteRows : andereRows)
      .map(([k, v]) => [k, anzeige(v)])
      .filter(([, v]) => v !== null && v !== undefined && v !== "");
    // B5/N2: WEG-Buchung zeigt „gezahlt X von Soll Y“ (Hausgeld, Rücklage in Klammern) — nur wenn verknüpft
    if (z.weg)
      rows.splice(1, 0, ["WEG", `gezahlt ${euro(z.weg.gezahlt_hausgeld_cent)} von Soll ${euro(z.weg.soll_hausgeld_cent)} ` +
        `(davon Rücklage ${euro(z.weg.gezahlt_ruecklage_cent)} von ${euro(z.weg.soll_ruecklage_cent)})`]);
    // Bearbeiten (U-23/A7): alles außer Betrag/Richtung (die gehen nur über Storno + neue Buchung);
    // B5/A7: bei Vorgangsbuchungen (Mieteingang/WEG-Zahlung) sind bezahlt/Zahlungsdatum/Kategorie gesperrt
    const eVw = h("input", { value: z.verwendung }), eEmp = h("input", { value: z.empfaenger || "" }), eRnr = h("input", { value: z.rechnungsnr || "" });
    const eDr = h("input", { type: "date", value: z.datum_rechnung || "" }), eFa = h("input", { type: "date", value: z.faellig || "" });
    const eBez = h("select", {}, opts(["ja", "nein", "n/a"], z.bezahlt)), eDz = h("input", { type: "date", value: z.datum_zahlung || "" });
    const eKat = h("select", {}, opts(kategorienTexte(), z.kategorie)), eSt = h("select", {}, opts(STEUER, z.steuerart));
    if (z.vorgangsbuchung) { eBez.disabled = true; eDz.disabled = true; eKat.disabled = true; }
    const eWeg = h("input", { type: "checkbox", checked: !!z.weg_topf });
    const eNotiz = h("textarea", { rows: 3 }, z.notiz || "");
    // W4 (A-109): Buchungsjahr nur im Bearbeiten von Hand setzbar (Grund ist global Pflicht); leer = automatisch
    const eJahr = h("input", { type: "number", min: 1980, max: 2100, placeholder: "leer = folgt dem Zahlungsdatum" });
    const eGrund = h("input", { placeholder: "Grund der Änderung", required: true });
    const bearbForm = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      const body = { verwendung: eVw.value, empfaenger: eEmp.value, rechnungsnr: eRnr.value, datum_rechnung: eDr.value, faellig: eFa.value,
        bezahlt: eBez.value, datum_zahlung: eDz.value, kategorie: eKat.value, steuerart: eSt.value, notiz: eNotiz.value, grund: eGrund.value };
      if (eJahr.value) body.jahr = +eJahr.value;
      if (z.richtung === "Ausgabe") body.weg_topf = eWeg.checked ? 1 : 0;
      try { await api("/zahlungen/" + id, { method: "PUT", json: body }); viewBuchung(id); } catch (err) { meldung(msg, err.message); }
    } }, fld("Verwendung", eVw, "voll"), fld("Empfänger", eEmp), fld("Rechnungsnr.", eRnr), fld("Datum Rechnung", eDr), fld("Fälligkeit", eFa),
      fld("bezahlt", eBez), fld("Datum Zahlung", eDz), fld("Kategorie", eKat), fld("Steuerart", eSt), fld("Buchungsjahr", eJahr),
      z.richtung === "Ausgabe" ? h("label", { class: "check voll" }, eWeg, " mindert WEG-Topf (Betrag = Ihr Anteil, den die WEG mitteilt)") : null,
      fld("Notiz", eNotiz, "voll"), fld("Grund (Änderungsverlauf)", eGrund, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
        abbrechenPlatz(() => bearbForm, () => { bearbForm.closest("details")?.removeAttribute("open"); }),
        h("p", { class: "muted" }, z.vorgangsbuchung
        ? "Vorgangsbuchung (Mieteingang/WEG-Zahlung): bezahlt, Zahlungsdatum und Kategorie werden hier gesperrt — über den Monatsvorgang oder Storno korrigieren. Betrag und Richtung gehen nur über Storno."
        : "Betrag und Richtung lassen sich nicht ändern — dafür die Buchung stornieren und neu anlegen.")), msg);
    // „als bezahlt markieren" (U-24/A7): offene Buchung, Datum mit Vorbelegung heute, Grund Pflicht
    const bezahltKnopf = istOffen(z) ? h("button", { class: "sek", type: "button", onclick: async () => {
      const b = await bestaetigen("Als bezahlt markieren?", { text: "Setzt die Buchung auf bezahlt; das Steuerjahr folgt dem gewählten Zahlungsdatum.",
        eingabe: { label: "Zahlungsdatum", type: "date", value: lokalHeute() }, grund: true, ok: "Als bezahlt markieren" });
      if (!b) return;
      try { await api("/zahlungen/" + id, { method: "PUT", json: { bezahlt: "ja", datum_zahlung: b.wert, grund: b.grund } }); viewBuchung(id); }
      catch (e) { meldung(msg, e.message); }
    } }, "als bezahlt markieren") : null;
    const vorschl = h("div");
    if (z.richtung === "Einnahme" && z.mietverhaeltnis_id && !z.storno_von_id && z.status === "aktiv") {
      // U-27/B3: alle offenen Soll-Zeilen des Zahlungsmonats — auch nach Teilzuordnungen sichtbar
      const v = await api(`/zahlungen/${id}/vorschlaege?alle=1`);
      if (v.length) {
        const zuordnenAlle = async (auswahl) => {
          try { await api(`/zahlungen/${id}/zuordnung`, { json: { zuordnungen: auswahl } }); viewBuchung(id); }
          catch (e) { meldung(msg, e.message); } };
        vorschl.replaceChildren(h("h2", {}, `Offene Soll-Zeilen ${fmtP((z.datum_zahlung || "").slice(0, 7))} (${v.length})`),
          h("div", { class: "liste" }, v.map((x) =>
            h("div", { class: "item" }, h("div", { class: "t" }, `${fmtP(x.periode)} ${x.art}`),
              h("div", { class: "s" }, `${euro(x.rest_cent)} offen${x.passt_betrag ? " — Betrag passt" : ""}`),
              h("div", { class: "b" }, h("button", { class: "sek", onclick: () => zuordnenAlle([{ sollstellung_id: x.sollstellung_id, betrag_cent: x.vorschlag_cent }]) }, "bestätigen")))),
            v.length > 1 ? h("div", { class: "item" }, h("div", { class: "t" }, "Zugeordnet: " + z.zuordnungen.length + " von " + (z.zuordnungen.length + v.length)),
              h("div", { class: "b" }, h("button", { class: "sek", onclick: () => zuordnenAlle(v.map((x) => ({ sollstellung_id: x.sollstellung_id, betrag_cent: x.vorschlag_cent }))) }, "alle bestätigen"))) : null));
      }
    }
    // B3: Positionen-Block ersetzt die Textzeile „Zugeordnet: …“ — je Zuordnung die Soll-Art mit dem
    // gezahlten Betrag; nicht zugeordneter Rest als Hinweiszeile, kein Fehler.
    const zuzSum = z.zuordnungen.reduce((s, x) => s + (x.betrag_cent || 0), 0);
    const restZent = Math.abs(z.betrag_cent) - zuzSum;
    const positionen = [];
    if (mieteBuchung) {
      if (z.zuordnungen.length)
        positionen.push(h("div", { class: "liste" }, z.zuordnungen.map((x) => h("div", { class: "item" },
          h("div", { class: "t" }, `${fmtP(x.periode)} ${x.art}`),
          h("div", { class: "b" }, `${euro(x.betrag_cent)}`)))));
      if (restZent > 0)
        positionen.push(h("p", { class: "muted" }, `nicht zugeordnet: ${euro(restZent)}`));
    } else if (z.zuordnungen.length) {
      positionen.push(h("p", { class: "muted" }, "Zugeordnet: " + z.zuordnungen.map((x) => `${fmtP(x.periode)} ${x.art}`).join(", ")));
    }
    box.replaceChildren(
      h("a", { href: "#/buchungen" }, "← Buchungen"),
      h("h2", {}, z.verwendung, " ", z.vorgangsbuchung ? h("span", { class: "tag blau" }, "Turnus") : null),
      h("dl", { class: "kv" }, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
      positionen,
      vorschl,
      z.richtung === "Ausgabe" && z.steuerjahr && z.datum_zahlung && /-(12-(2[2-9]|3[01])|01-(0[1-9]|10))$/.test(z.datum_zahlung)
        ? steuerjahrWahl({ id: z.id, steuerjahr_hinweis: { hinweis: "Zahlung im 10-Tage-Fenster um den Jahreswechsel (§ 11 Abs. 2 EStG) – Steuerjahr bewusst wählen.", standard: +z.datum_zahlung.slice(0, 4), alternative: z.datum_zahlung.slice(5, 7) === "12" ? +z.datum_zahlung.slice(0, 4) + 1 : +z.datum_zahlung.slice(0, 4) - 1 } }) : null,
      h("details", { class: "aktion" }, h("summary", {}, "Bearbeiten"), bearbForm),
      // U-37/A10: nur noch Stornieren (rot) · Löschen (rot, letzter Knopf) — kein Ausblenden, kein Wiederherstellen
      h("div", { class: "row" }, bezahltKnopf,
        z.status === "aktiv" && !z.storno_von_id && !z.storniert_durch_id ? aktion("storno", "Stornieren",
          "Legt eine Gegenbuchung mit umgekehrtem Betrag an. Beide Zeilen bleiben sichtbar und zählen in den Summen; die Soll-Zuordnung wird aufgehoben.", "gefahr") : null,
        h("button", { class: "gefahr", type: "button", onclick: () => loesche("zahlung", id, `Buchung „${z.verwendung}“`, () => { location.hash = "#/buchungen"; }, msg) }, "Löschen")),
      msg,
      z.dokumente.length ? [h("h2", {}, "Beleg"), h("div", { class: "anhaenge" }, z.dokumente.map((a) => anhangEl(a, () => viewBuchung(id))))] : null,
      h("h2", {}, "Verlauf"),
      h("div", { class: "liste" }, z.verlauf.map((v) => h("div", { class: "item" }, h("div", { class: "t" }, v.aktion), h("div", { class: "s" }, [fmtZeit(v.zeit), v.wer, v.grund].filter(Boolean).join(" · "))))));
  } catch (e) { if (e.message !== "Anmeldung erforderlich") meldung(box, e.message); }
}

// ---------------------------------------------------------------- Suche
const TREFFER = { zahlung: ["Buchung", (x) => "#/buchung/" + x.id], vorgang: ["Ticket", (x) => "#/ticket/" + x.id], eintrag: ["Eintrag", (x) => "#/ticket/" + x.vorgang_id],
  kontakt: ["Kontakt", (x) => "#/kontakt/" + x.id], objekt: ["Objekt", (x) => "#/objekt/" + x.id], mietverhaeltnis: ["Mietverhältnis", (x) => "#/mietverhaeltnis/" + x.id],
  weg: ["WEG", (x) => "#/weg/" + x.id],
  ereignis: ["Ereignis", (x) => (x.weg_id ? "#/weg/" + x.weg_id : x.mietverhaeltnis_id ? "#/mietverhaeltnis/" + x.mietverhaeltnis_id : "#/objekt/" + x.objekt_id) + "?ereignis=" + x.id],
  vertrag: ["Vertrag", (x) => "#/objekt/" + x.objekt_id + "?vertrag=" + x.id] };

async function viewSuche() {
  const q = hashQuery().get("q") || "";
  const box = h("div", { class: "search-treffer" }); const feld = h("input", { type: "search", class: "breit", placeholder: "Buchungen, Tickets, Kontakte, Objekte, Mietverhältnisse, Ereignisse, Verträge …", value: q, autocomplete: "off", "aria-label": "Suchbegriff" });
  let nr = 0, timer = null;
  // Live-Suche: 300 ms nach dem letzten Tastendruck; nur die jüngste Antwort zählt, Enter/Knopf suchen sofort
  const suche = async () => {
    clearTimeout(timer);
    if (!box.isConnected) return;
    const text = feld.value.trim(); const mein = ++nr;
    history.replaceState(null, "", "#/suche" + (text ? "?q=" + encodeURIComponent(text) : ""));
    if (!text) { box.removeAttribute("aria-busy"); return box.replaceChildren(h("p", { class: "muted" }, "Suchbegriff eingeben — die Treffer erscheinen beim Tippen; Enter sucht sofort.")); }
    box.setAttribute("aria-busy", "true");
    try {
      const r = await api("/suche?q=" + encodeURIComponent(text));
      if (mein !== nr) return;
      box.replaceChildren(h("h2", {}, `Treffer für „${text}“ (${r.length})`), h("div", { class: "liste" }, r.length ? r.map((x) => {
        const t = TREFFER[x.typ] || [x.typ, () => "#/suche"];
        return h("a", { class: "item", href: t[1](x) }, h("div", { class: "t" }, x.titel), h("div", { class: "s" }, [h("span", { class: "tag" }, t[0]), x.auszug.replace(/[\[\]]/g, "")]));
      }) : h("p", { class: "muted pad" }, "Nichts gefunden.")));
    } catch (e) { if (mein === nr && e.message !== "Anmeldung erforderlich") meldung(box, e.message); }
    finally { if (mein === nr) box.removeAttribute("aria-busy"); }
  };
  feld.addEventListener("input", () => { clearTimeout(timer); nr++; timer = setTimeout(suche, 300); });   // nr++ sofort: laufende Antworten werden schon beim Tippen verworfen
  rahmen("suche", h("div", {}, h("form", { class: "row search-form", onsubmit: (e) => { e.preventDefault(); suche(); } }, feld, h("button", { type: "submit" }, icon("suche"), "Suchen")), box), "Suche", null, null, "App-Daten durchsuchen");
  if (q.trim()) suche(); else { feld.focus(); suche(); }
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
    case "erfassen": return um("#/buchungen?neu=1");
    case "buchungen": return a === "neu" ? um("#/buchungen?" + new URLSearchParams({ ...Object.fromEntries(hashQuery()), neu: "1" })) : viewBuchungen();
    case "buchung": return a ? viewBuchung(+a) : um("#/buchungen");
    case "auswertungen": return viewAuswertungen();
    case "mehr": return um("#/daten");
    case "daten": return viewDaten(a);                 // ohne Unterseite: Bereichs-Übersicht (U-19/A1)
    case "mietverhaeltnis": return a ? viewMietverhaeltnis(+a) : um("#/daten/mietverhaeltnisse");
    case "mieteingang": { const p = hashPath(); return p[2] ? viewMieteingangMonat(+p[1], p[2]) : um("#/buchungen?status=offen"); }
    case "weg": return a ? viewWeg(+a) : um("#/daten/wege");
    case "wegzahlung": { const p = hashPath(); return p[2] ? viewWegZahlung(+p[1], p[2]) : um("#/daten/wege"); }
    case "objekt": return a ? viewObjekt(+a) : um("#/daten/objekte");
    case "kontakt": return a ? viewKontakt(+a) : um("#/daten/kontakte");
    case "admin": return a === "einstellungen" ? viewAdmin("einstellungen") : viewAdmin(a === null ? null : "betrieb");
    case "suche": return viewSuche();
    default: return um("#/dashboard");
  }
}

async function start() {
  try {
    const m = await api("/me");
    if (!m.angemeldet) return showLogin();
    await ladeWertelisten();      // A-106: Rollen/Kategorien/Arten einmal je Anmeldung (alle Ansichten)
    route();
  } catch (e) { $app.replaceChildren(h("p", { class: "err" }, e.message)); }
}

window.addEventListener("hashchange", route);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
start();
