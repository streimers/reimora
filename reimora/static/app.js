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

// 0.13.1 (L-03): Zähler mit Singular/Plural („1 Eintrag“, „2 Einträge“)
const zaehlText = (n, singular, plural) => n === 1 ? `1 ${singular}` : `${n} ${plural}`;

// 1.0.4 (A-219): einheitlicher Eintrag in Detail-Listen (Objekt, Mietverhältnis, WEG, Ticket-Verlauf):
// Titel zuerst, Label/Tag direkt darunter, dann die Details, rechts die Aktionen
// („ändern“/„löschen“ untereinander und gleich breit, auch mobil — Sören 29.12.2026).
// `label` = Text (wird Tag) oder Knoten/Liste von Knoten; `status` = Tags über den Aktionen (z. B. „Zu bestätigen“);
// `extra` = weitere Zeilen unter der Zeile (z. B. Anhänge); `klasse` = Zusatzklasse am `.item`.
function eintragZeile({ titel, label, details, aktionen, status, extra, id, klasse }) {
  const lab = label == null ? null : (label.nodeType || Array.isArray(label)) ? h("span", {}, label) : h("span", { class: "tag" }, label);
  return h("div", { class: "item" + (klasse ? " " + klasse : ""), id },
    h("div", { class: "t" }, titel, lab ? h("div", { class: "t-label" }, lab) : null),
    h("div", { class: "s" }, details),
    aktionen ? h("div", { class: "b" }, status || null, h("div", { class: "item-aktionen" }, aktionen)) : null,
    extra);
}

// Inline-Bestätigung (0.9.1) statt der nativen Browser-Abfragen: klappt im Panel-Stil (section.neu-panel) direkt unter dem Auslöser auf.
// bestaetigen(titel, { text, grund, eingabe: { label, placeholder }, ok, gefahr, anker, ziel }) → Promise<{ grund, wert } | null>
// (null = Abbrechen/Escape). `grund`: optionales Begründungsfeld (0.13.1, Q-4 — überall optional, labelt „Begründung“);
// `eingabe`: zusätzliches Pflichtfeld (Rückgabe `wert`);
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
    const grund = opt.grund ? h("input", { placeholder: "Begründung (optional)", "aria-label": "Begründung" }) : null;
    const abbrechen = h("button", { type: "button", class: "sek" }, "Abbrechen");
    const panel = h("section", { class: "neu-panel bestaetigung" + (opt.gefahr ? " gefahr" : ""), role: "group", "aria-label": titel },
      h("div", { class: "listHead" }, h("h2", {}, titel)),
      opt.text ? h("p", { class: "bestaetigung-text" }, opt.text) : null,
      h("form", { class: "grid", onsubmit: (e) => {
        e.preventDefault();
        if (wert && !wert.value.trim()) { meldung(fehler, `${opt.eingabe.label} fehlt`); wert.focus(); return; }
        fertig({ grund: grund ? grund.value.trim() : "", wert: wert ? wert.value.trim() : "" });
      } },
      wert ? fld(opt.eingabe.label, wert, "voll") : null, grund ? fld("Begründung", grund, "voll") : null,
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
  }  }, h("h1", { class: "login-brand" }, logoMark("login-mark"), h("span", {},
    h("strong", {}, "Reimora", h("span", { class: "punkt" }, ".")), submarke())),   // 0.13.1 (L-18/L-19); 0.14.12: Submarke „einfach. vermieten."
    pw, h("button", { type: "submit" }, "Anmelden"), out);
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
  pfeil: [["path", { d: "m9 6 6 6-6 6" }]],     // 0.14.10 (A-208 d): „antippbar“-Pfeil hinter Link-Zahlen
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
// 0.14.12 (Sören 27.12.2026): Submarke „einfach. vermieten." — Kleinbuchstaben, beide Punkte in Logo-Gold.
const SUBMARKE = ["einfach", "vermieten"];
function submarke(tag = "small", attrs = {}) {
  return h(tag, attrs, SUBMARKE.flatMap((wort, i) => [i ? " " : null, wort, h("span", { class: "punkt" }, ".")]));
}
const BEREICHE = [["dashboard", "Dashboard", "dashboard"], ["tickets", "Tickets", "tickets"], ["buchungen", "Buchungen", "buchungen"], ["auswertungen", "Auswertungen", "auswertungen"], ["daten", "Daten", "daten"]];
const DATEN_SEITEN = [["mietverhaeltnisse", "Mietverhältnisse", "key"], ["objekte", "Objekte", "home"], ["kontakte", "Kontakte", "person"], ["wege", "WEG", "card"]];
const ADMIN_SEITEN = [["betrieb", "Betrieb", "admin"], ["einstellungen", "Einstellungen", "key"]];   // W0: #/admin = Betrieb
const NUTZER = "Sören Reimers";
const NAV_DATEN_KEY = "reimora-nav-daten";
const NAV_ADMIN_KEY = "reimora-nav-admin";
let objektLabelPromise = null;      // 0.13.1 (L-19): Submarke ist fest (seit 0.14.12 „einfach. vermieten.") — dynamisches Label entfällt;
                                     // die Variable bleibt, p4/p5 setzen sie nach Objekt-/MV-Änderungen zurück (unkritisch).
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
    href: id === "daten" ? "#/daten" : "#/" + id,      // 0.13.1 (L-21): Hauptlink „Daten“ auf die Übersicht wie die Tabbar
    class: aktuell(id) ? "active" : "",
    "aria-current": (aktuell(id) && !datenSeite) ? "page" : null,
  }, icon(ico), h("span", {}, name));
  // 0.13.1 (L-19): feste Submarke (Desktop, Login und mobil) statt dynamischem Objektnamen; 0.14.12: „einfach. vermieten."
  const objekt = submarke("div", { class: "obj" });
  // 0.13.1 (L-20): Label-Icon zeigt das Ziel-Thema — Sonne im dunklen, Mond im hellen Theme
  const themeDesktop = h("button", { class: "themeSwitch", type: "button", "data-theme-toggle": "", "aria-pressed": "false", onclick: themeWechseln },
    h("span", {}, h("i", { class: "tIcon tIcon-sonne" }, icon("sun")), h("i", { class: "tIcon tIcon-mond" }, icon("moon")), "Darstellung"),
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
      logoMark(), h("span", { class: "brand" }, h("span", {}, "Reimora", h("span", { class: "punkt" }, ".")), h("small", {}, objekt))),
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
  // 0.13.1 (L-17/L-18/L-19): Logo ist auch mobil ein Link auf die Startseite, Punkt in Logo-Gold, Submarke „einfach. vermieten." (0.14.12)
  const mobileHead = h("header", { class: "mHead" },
    h("a", { class: "mKopf-brand", href: "#/dashboard", "aria-label": "Reimora Startseite" }, logoMark(),
      h("span", {}, h("b", {}, "Reimora", h("span", { class: "punkt" }, ".")), submarke())),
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
  // 0.14.8 (A-203 e): FAB in ein Landmark (axe region) — auf Desktop blendet CSS .fab-nav aus wie .fab
  $app.replaceChildren(h("div", { class: "app-shell" }, sidebar, main), tabbar,
    fabEl ? h("nav", { class: "fab-nav", "aria-label": "Schnellaktion" }, fabEl) : null);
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
function mehrfachFeld(leerLabel, werte, gesetzt, waehlen, alleLabel = leerLabel) {
  const btn = h("button", { type: "button", class: "mselect", "aria-expanded": "false", "aria-haspopup": "true" });
  const panel = h("div", { class: "mselect-panel", hidden: true });
  // 0.13.1 (L-86): die Auswahl zeigt die Beschriftung, nicht den Rohwert (Schlüssel/ID)
  // 0.13.3 (Sören 26.12.): optionaler Text für „alles ausgewählt“ (0.14.1: WEG nutzt wie das Feld „alle WEG-Relevanz“)
  const labelFuer = (v) => { const t = werte.find(([w]) => String(w) === String(v)); return t ? t[1] : v; };
  const synch = () => btn.replaceChildren(h("span", { class: "mselect-text" }, gesetzt.size ? (gesetzt.size === werte.length ? alleLabel : [...gesetzt].map(labelFuer).join(", ")) : leerLabel), icon("chevron"));
  btn.addEventListener("click", (e) => { e.stopPropagation(); panel.hidden = !panel.hidden; btn.setAttribute("aria-expanded", String(!panel.hidden)); });
  const zeilen = werte.map(([wert, label]) => {
    const cb = h("input", { type: "checkbox", checked: gesetzt.has(wert) });
    cb.addEventListener("change", () => { if (cb.checked) gesetzt.add(wert); else gesetzt.delete(wert); synch(); waehlen(); });
    return h("label", { class: "mselect-option" }, cb, h("span", {}, label));
  });
  panel.replaceChildren(...zeilen, h("button", { type: "button", class: "sek mselect-alles", onclick: (e) => {
    e.stopPropagation(); gesetzt.clear(); for (const l of zeilen) l.firstChild.checked = false; synch(); waehlen();
  } }, alleLabel));
  const wrap = h("div", { class: "mselect-wrap" }, btn, panel);
  wrap.addEventListener("click", (e) => e.stopPropagation());
  synch();
  return wrap;
}
// Einfachauswahl im selben Klapp-Look wie mehrfachFeld (Sören 25.12.: alle Filter-Dropdowns
// gleich — Werte, unten „alle …“; ersetzt native <select> im Buchungsfilter)
function einfachFeld(alleLabel, werte, aktuell, waehlen) {
  const wert = aktuell === null || aktuell === undefined ? "" : String(aktuell);
  const btn = h("button", { type: "button", class: "mselect", "aria-expanded": "false", "aria-haspopup": "listbox" });
  const panel = h("div", { class: "mselect-panel", hidden: true });
  const treffer = werte.find(([w]) => String(w) === wert);
  const synch = () => btn.replaceChildren(h("span", { class: "mselect-text" }, treffer ? treffer[1] : alleLabel), icon("chevron"));
  btn.addEventListener("click", (e) => { e.stopPropagation(); panel.hidden = !panel.hidden; btn.setAttribute("aria-expanded", String(!panel.hidden)); });
  const waehle = (w) => { panel.hidden = true; btn.setAttribute("aria-expanded", "false"); waehlen(w); };
  const zeilen = werte.map(([w, label]) => h("button", { type: "button", class: "mselect-option" + (String(w) === wert ? " aktiv" : ""), onclick: (e) => {
    e.stopPropagation(); waehle(w);
  } }, h("span", {}, label), String(w) === wert ? icon("check") : null));
  panel.replaceChildren(...zeilen, h("button", { type: "button", class: "sek mselect-alles" + (wert === "" ? " aktiv" : ""), onclick: (e) => { e.stopPropagation(); waehle(""); } }, alleLabel));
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
  // 0.13.1 (L-22): dritter Punkt-Ton „warn“ (gelb) für „Zu bestätigen“
  return h(href ? "a" : "div", { class: "number-cell", href },
    h("div", { class: "number-label" }, punkt ? h("span", { class: "dot" + (punkt === "open" ? " open" : punkt === "warn" ? " warn" : "") }) : null, label),
    h("strong", { class: warnung ? "warn" : "" }, wert), h("small", {}, detail));
}

// Offene Posten (aktiv, unbezahlt, weder Storno noch storniert) — gleiche Definition für Kacheln, Filter und Suche
// 0.13.0: Statusbegriffe global Beglichen (grün) · Unbezahlt (rot) · Zu bestätigen (gelb, Monatsvorgänge)
const istOffen = (x) => x.status === "aktiv" && x.bezahlt === "nein" && !x.storno_von_id && !x.storniert_durch_id;
const STATUS_FILTER = {
  offen: istOffen,
  bezahlt: (x) => x.status === "aktiv" && x.bezahlt === "ja" && !x.storno_von_id && !x.storniert_durch_id,
  storno: (x) => !!(x.storno_von_id || x.storniert_durch_id),
};
const STATUS_OPTIONEN = [["offen", "Unbezahlt"], ["bezahlt", "Beglichen"], ["zu_bestaetigen", "Zu bestätigen"], ["storno", "Storno / storniert"]];
const buchungStatus = (z) => z.storniert_durch_id ? "Storniert" : z.storno_von_id ? "Stornobuchung" : z.bezahlt === "ja" ? "Beglichen" : z.bezahlt === "nein" ? "Unbezahlt" : z.bezahlt;   // 0.14.2: nur bezahlt/unbezahlt; 1.0.7 (A-224): Gegenbuchung heißt „Stornobuchung“
const stornoZeile = (z) => !!(z.storno_von_id || z.storniert_durch_id);   // 1.0.7 (A-224): Original und Gegenbuchung — neutraler Betrag
const betragAnzeige = (z) => (z.storno_von_id ? "-" : "") + z.betrag;    // 1.0.7 (A-224): Gegenbuchung mit Minus (betrag bleibt positiv, 0.14.5)

// 0.13.1 (L-08/L-09): Änderungshistorie einheitlich klappbar, Name „Historie“, h2-Optik (CSS .historie)
function historieBlock(eintraege) {
  if (!eintraege || !eintraege.length) return null;
  return h("details", { class: "historie" }, h("summary", {}, `Historie (${eintraege.length})`),
    h("div", { class: "liste" }, eintraege.map((v) => h("div", { class: "item" },
      h("div", { class: "t" }, v.aktion), h("div", { class: "s" }, [fmtZeit(v.zeit), v.wer, v.grund].filter(Boolean).join(" · "))))));
}

function zahlenReihe(...zellen) { return h("div", { class: "open-numbers" }, zellen); }

// 0.14.10 (A-208 b, Sören 26.12.2026): Kachelzahlen sind mobil nowrap — passt irgendeine Zahl
// einer Leiste nicht (scrollWidth > clientWidth), gehen alle Zahlen dieser Leiste auf 13 px
// (.zahlen-klein); die Messung läuft ohne die Klasse, also immer gegen die Grundschrift.
function zahlenKlein() {
  const mobil = window.matchMedia("(max-width:880px)").matches;    // nur mobil (17/15 px), Desktop bleibt 24 px
  document.querySelectorAll(".open-numbers").forEach((leiste) => {
    leiste.classList.remove("zahlen-klein");
    if (!mobil) return;
    const zahlen = [...leiste.querySelectorAll(".number-cell>strong")];
    if (zahlen.some((el) => el.scrollWidth > el.clientWidth + 1)) leiste.classList.add("zahlen-klein");
  });
}
window.addEventListener("resize", () => requestAnimationFrame(zahlenKlein));

function mieterKarte(m) {
  const rs = m.warnung_cent > 0 ? `Rückstand ${m.warnung} € (mahnreif)` : m.rueckstand_cent > 0 ? `fällig ${m.rueckstand} € (Warnung ab 15.)` : "kein Rückstand";
  return h("a", { class: "card card-link" + (m.warnung_cent > 0 ? " warn" : ""), href: "#/mietverhaeltnis/" + m.id },
    h("div", { class: "l" }, `${m.objekt} · seit ${fmtD(m.beginn)}`), h("div", { class: "v" }, m.mieter || "–"),
    h("div", { class: "muted" }, `Miete fällig am ${m.faellig_tag}. · ${rs}`), m.naechste_erwartete ? h("div", { class: "muted" }, `nächste: ${m.naechste_erwartete.periode} ${m.naechste_erwartete.art}`) : null);
}

// 1.0.2 (Sören 28.12.2026): Dashboard-Tickets — offene Vorgänge aus den vier Frist-Eimern,
// max. 3 sichtbar, Rest wie „Zu erledigen“ über „alle anzeigen (N)“.
// 1.0.8 (Sören 29.12.2026, A-227/A-228): nur die kritischen Tickets — überfällig, bald fällig
// oder Status „wartet auf Antwort“; Leertext konkreter („Keine kritischen Tickets.“), weil der
// Bereich gefiltert ist.
function ticketBlock(f) {
  const alle = f ? [...f.ueberfaellig, ...f.bald, ...f.spaeter, ...(f.ohne_frist || [])] : [];
  const offen = alle.filter((t) => t.frist_status === "überfällig" || t.frist_status === "bald fällig" || t.status === "wartet auf Antwort");
  if (!offen.length) return h("p", { class: "muted" }, "Keine kritischen Tickets.");
  const liste = h("div", { class: "liste" }, offen.map(ticketZeile));
  const SICHTBAR = 3;
  if (offen.length <= SICHTBAR) return liste;
  let auf = false;
  [...liste.children].forEach((el, i) => { if (i >= SICHTBAR) el.hidden = true; });
  const knopf = h("button", { type: "button", class: "sek todos-mehr", "aria-expanded": "false", onclick: () => {
    auf = !auf;
    [...liste.children].forEach((el, i) => { if (i >= SICHTBAR) el.hidden = !auf; });
    knopf.setAttribute("aria-expanded", auf ? "true" : "false");
    knopf.textContent = auf ? "weniger anzeigen" : `alle anzeigen (${offen.length})`;
  } }, `alle anzeigen (${offen.length})`);
  return h("div", {}, liste, knopf);
}

// ---------------------------------------------------------------- Dashboard
async function viewDashboard() {
  const box = h("div");
  const aktion = h("a", { class: "title-action", href: "#/buchungen?neu=1" }, "Buchung erfassen");
  rahmen("dashboard", box, "Dashboard", null, aktion, "Überblick über Mieteingänge, offene Posten und Tickets");
  await guard(box, async () => {
    const u = await api("/uebersicht"); state.jahre = u.jahre; state.jahr = u.jahr;
    // 0.13.1 (Q-1): Dashboard = Gesamtsicht über alle Jahre — Kacheln aus /uebersicht `alle`,
    // offene Posten zählen über alle Jahre; die Links bleiben ohne Jahr-Parameter
    const offen = (await api("/zahlungen?bezahlt=nein&limit=2000")).filter(istOffen);
    const alle = u.alle || { bezahlt_cent: 0, offen_cent: 0 };
    const aktiv = u.mietverhaeltnisse.filter((m) => m.aktiv);
    const kuenftig = u.mietverhaeltnisse.filter((m) => m.status === "künftig" || (!m.status && !m.aktiv && m.beginn > u.heute));
    const monate = await offeneMonatsvorgaenge().catch(() => []);       // B2/B5: offene Monatsvorgänge mitzählen
    // 0.13.0: Todo-Liste aus den Kacheln — Monatsvorgänge und unbezahlte Buchungen nach Fälligkeit
    // 0.13.1 (L-25): Fälligkeit sortierbar — Monatsvorgang über die Periode (x.faellig), Buchung über ihr ISO-Datum
    // U-41 (Sören 26.12.2026): dieselben Zeilen wie in der Buchungsliste — Monatsvorgang mit Tag
    // „Zu bestätigen“ und Knopf „Bestätigen“ (monatsvorgangZeile), offene Buchung mit Tag und
    // Betragsspalte plus Knopf „Als bezahlt“ (buchungZeile, derselbe Ablauf wie im Detail)
    // 0.14.5: alle offenen Buchungen (auch ohne Fälligkeit), max. 3 Zeilen sichtbar, Rest per Aufklapper
    const todosMsg = h("div");
    const todoDatum = (x) => String(x.faellig || x.periode || "9999-12-31");   // ohne Datum ans Ende
    const todos = [...monate.map((x) => ({ zeile: () => monatsvorgangZeile(x), href: x.href, faellig: x.faellig, periode: x.periode })),
      ...offen.map((x) => ({ zeile: () => buchungZeile(x, "bezahlen", todosMsg, () => viewDashboard()), href: "#/buchung/" + x.id, faellig: x.faellig }))]
      .sort((a, b) => String(todoDatum(a)).localeCompare(String(todoDatum(b))));   // stabil: bei gleichem Datum Monatsvorgänge vor Buchungen
    const TODOS_SICHTBAR = 3;
    let todosOffen = false;                                   // lokal: jeder viewDashboard()-Aufruf startet zugeklappt
    const todosListe = h("div", { class: "liste" }, todos.map((t) => t.zeile()));
    [...todosListe.children].forEach((el, i) => { if (i >= TODOS_SICHTBAR) el.hidden = true; });
    const todosAufklapp = todos.length > TODOS_SICHTBAR ? h("button", { type: "button", class: "sek todos-mehr", "aria-expanded": "false", onclick: () => {
      todosOffen = !todosOffen;
      [...todosListe.children].forEach((el, i) => { if (i >= TODOS_SICHTBAR) el.hidden = !todosOffen; });
      todosAufklapp.setAttribute("aria-expanded", todosOffen ? "true" : "false");
      todosAufklapp.textContent = todosOffen ? "weniger anzeigen" : `alle anzeigen (${todos.length})`;
    } }, `alle anzeigen (${todos.length})`) : null;
    const saldoJahr = u.werte.einnahmen_alle_cent - u.werte.gesamt_cent;   // 0.14.9 (A-206): Saldo des laufenden Jahres
    box.replaceChildren(
      zahlenReihe(
        zahlenZelle("Saldo", euro(saldoJahr), "in diesem Jahr", saldoJahr < 0 ? "open" : "bezahlt", saldoJahr < 0, "#/auswertungen?jahr=" + u.jahr),   // 0.14.9 (A-206): ersetzt „Beglichen über alle Jahre“
        zahlenZelle("Unbezahlt", euro(alle.offen_cent), zaehlText(offen.length, "offener Posten", "offene Posten"), "open", alle.offen_cent > 0, "#/buchungen?status=offen&jahr=alle"),
        zahlenZelle("Bestätigen", String(monate.length), "Turnus", "warn", monate.length > 0, "#/buchungen?status=zu_bestaetigen")),   // 0.14.9 (A-207): feste Detailzeile ohne Zähler; 1.0.7 (A-224): „Turnus“ statt „Monatsvorgänge“
      // 1.0.8 (Sören 29.12.2026, A-228): Bereich erscheint auch bei 0 mit konkretem Leertext
      h("section", {}, h("div", { class: "listHead" }, h("h2", {}, "Zu erledigen")),
        todos.length ? [todosMsg, todosListe, todosAufklapp] : h("p", { class: "muted" }, "Nichts zu erledigen.")),
      h("h2", {}, "Aktuelle Mieter"),     // 0.13.1 (L-23)
      aktiv.length ? aktiv.map(mieterKarte)
        : kuenftig.length ? h("div", { class: "liste" }, kuenftig.map((m) => h("a", { class: "item", href: "#/mietverhaeltnis/" + m.id },
          h("div", { class: "t" }, m.mieter || "–"), h("div", { class: "s" }, `${m.objekt} · ab ${fmtD(m.beginn)}`),
          h("div", { class: "b" }, h("span", { class: "tag" }, "künftig")))))
        : h("div", {}, h("p", { class: "muted" }, "Keine."), h("p", { class: "muted" }, "Noch kein Mietverhältnis angelegt — unter Daten → Mietverhältnisse anlegen.")),
      h("h2", {}, "Tickets"), ticketBlock(u.vorgaenge),     // 1.0.2: Überschrift ohne Zählwert, Liste aller offenen Tickets
      // 0.13.1 (Q-2): untere Karte — nur aktuelles Jahr, Einnahmen · Ausgaben · Saldo, keine Grafik
      h("section", { class: "year-values-section" },
        h("div", { class: "listHead" }, h("h2", {}, `Im Jahr ${u.jahr}`)),
        h("dl", { class: "year-values" },
          h("dt", {}, "Einnahmen"), h("dd", {}, euro(u.werte.einnahmen_alle_cent)),
          h("dt", {}, "Ausgaben"), h("dd", {}, euro(u.werte.gesamt_cent)),
          h("dt", {}, "Saldo"), h("dd", { class: u.werte.einnahmen_alle_cent - u.werte.gesamt_cent < 0 ? "negativ" : "" },
            euro(u.werte.einnahmen_alle_cent - u.werte.gesamt_cent)))));
    requestAnimationFrame(zahlenKlein);     // 0.14.10 (A-208 b): Kachelzahlen nach dem Rendern messen
  });
}

// ---------------------------------------------------------------- Auswertungen
const katTextFuer = (schluessel) => (state.wertelisten?.zahlung_kategorie || []).find((x) => x.schluessel === schluessel)?.text;

async function viewAuswertungen() {
  const box = h("div"); rahmen("auswertungen", box, "Auswertungen", null, null, "Jahreswerte der Vermietung");
  await guard(box, async () => {
    const q = hashQuery();
    await ladeWertelisten();
    const u = await api("/uebersicht");
    state.jahre = u.jahre;
    const jahr = +(q.get("jahr") || state.jahr || u.jahr);
    const [w, konfig] = await Promise.all([api("/auswertung/" + jahr), api("/einstellungen/auswertung")]);
    // 0.13.0: Jahr-Regler unter den Kacheln, kompakt, ohne eigenes Label, kein „Alle Jahre“
    const sel = h("select", { "aria-label": "Steuerjahr", onchange: (e) => { state.jahr = +e.target.value; location.hash = "#/auswertungen?jahr=" + e.target.value; } },
      (u.jahre.length ? u.jahre : [jahr]).map((j) => h("option", { value: j, selected: j === jahr }, j)));
    // 0.13.0: drei verlinkte Kacheln — Ausgaben, Einnahmen, WEG-Topf (Werte folgen dem Jahr-Filter)
    // 0.13.1 (L-03/L-32): Zähler mit Singular; Unterzeile der WEG-Kachel ohne „Bestand bis Ende …“
    const kacheln = zahlenReihe(
      zahlenZelle("Ausgaben", w.anzeige.gesamt + " €", zaehlText(w.ausgaben_zeilen, "Buchung", "Buchungen") + ` im Jahr ${jahr}`, "open", false, `#/buchungen?jahr=${jahr}&richtung=Ausgabe`),
      zahlenZelle("Einnahmen", w.anzeige.einnahmen_alle + " €", zaehlText(w.einnahmen_zeilen, "Buchung", "Buchungen") + ` im Jahr ${jahr}`, "bezahlt", false, `#/buchungen?jahr=${jahr}&richtung=Einnahme`),
      zahlenZelle("WEG-Topf", w.anzeige.weg_topf + " €", zaehlText(w.topf_zeilen, "Buchung", "Buchungen") + ` im Jahr ${jahr}`, w.weg_topf_cent >= 0 ? "bezahlt" : "open", w.weg_topf_cent < 0, `#/buchungen?jahr=${jahr}&topf=1`));
    // Anzeige-Auswahl (A-102): Abschnitte „Im Jahr <Jahr>“, „Kumuliert bis <Jahr>“, „Steuer“, „WEG-Topf“
    const auswahl = konfig.auswahl || [];
    const gruppen = konfig.gruppen || [];
    const jahrLabel = (k, name) => name === "Im Jahr" ? ` ${jahr}` : name === "Kumuliert bis" ? ` ${jahr}` : "";
    const dlBlock = (gruppe) => {
      const kandidaten = gruppe.kandidaten.filter((x) => !auswahl.length || auswahl.includes(x.schluessel));
      if (!kandidaten.length) return null;
      return h("section", { class: "year-values-section" },
        h("div", { class: "listHead" }, h("h2", {}, gruppe.name + (gruppe.name === "Im Jahr" || gruppe.name === "Kumuliert bis" ? " " + jahr : ""))),
        h("dl", { class: "year-values" }, kandidaten.flatMap((x) => {
          const betrag = w.anzeige[x.schluessel];
          if (betrag === undefined) return null;
          const link = x.schluessel === "gesamt" ? `#/buchungen?jahr=${jahr}&richtung=Ausgabe`
            : x.schluessel === "einnahmen_alle" ? `#/buchungen?jahr=${jahr}&richtung=Einnahme`
            : x.schluessel === "hausgeld" ? `#/buchungen?jahr=${jahr}&kategorie=${katTextFuer("hausgeld") || "Hausgeld"}`
            : x.schluessel === "finanzierung" ? `#/buchungen?jahr=${jahr}&steuerart=Finanzierung`
            : x.schluessel === "sofort" ? `#/buchungen?jahr=${jahr}&steuerart=Sofort`
            : x.schluessel === "zinsen" ? `#/buchungen?jahr=${jahr}&kategorie=${katTextFuer("zinsen") || "Zinsen"}`
            : x.schluessel === "tilgung" ? `#/buchungen?jahr=${jahr}&kategorie=${katTextFuer("tilgung") || "Tilgung"}`
            : x.schluessel === "weg_topf" ? `#/buchungen?jahr=${jahr}&topf=1` : null;
          return [h("dt", {}, x.label), link ? h("dd", {}, h("a", { href: link, class: "zahl-link" }, betrag + " €", icon("pfeil"))) : h("dd", {}, betrag + " €")];   // 0.14.10 (A-208 d): Pfeil als Link-Kennzeichnung
        })),
        gruppe.name === "WEG-Topf" ? h("p", { class: "muted" }, "WEG-Topf = Erhaltungsrücklage + Vorschuss WEG, abzüglich der Buchungen mit Häkchen „mindert WEG-Topf“ (Ausgaben und Einnahmen gleich). Hausgeld zählt nicht in den Topf.") : null,
        null);     // 0.13.1 (L-42): Steuer-Block zeigt genau die fünf Werte — Kategorie-Liste und Erklärsatz entfallen
    };
    // 0.13.1 (Q-6/L-37): Einnahmen-Aufschlüsselung unter „Im Jahr“ — feste Zeilen gesamt · Küche ·
    // Stellplatz · Nebenkosten · Miete · Sonstiges (Basis Buchungsjahr wie die Kachel, Summe = Kachelwert)
    const a = w.einnahmen_alle_aufschl;
    const einnahmenAufschluesselung = a ? h("section", { class: "year-values-section" },
        h("div", { class: "listHead" }, h("h2", {}, `Einnahmen ${jahr}`)),
        h("dl", { class: "year-values" },
          h("dt", {}, "Einnahmen gesamt"), h("dd", {}, w.anzeige.einnahmen_alle + " €"),
          ...[["Küche", "kueche"], ["Stellplatz", "stellplatz"], ["Nebenkosten", "nebenkosten"], ["Miete", "miete"], ["Sonstiges", "sonstiges"]]
            // Sören 26.12.2026 (A-142): nur der Betrag, keine Zeilenzahl — die anderen Blöcke zeigen auch keine
            .flatMap(([label, key]) => [h("dt", {}, label), h("dd", {}, euro(a[key].betrag_cent))]))) : null;
    const abschnitte = gruppen.map(dlBlock).filter(Boolean);
    const imJahr = abschnitte.findIndex((el) => (el.querySelector?.(".listHead h2")?.textContent || "").startsWith("Im Jahr"));
    if (imJahr >= 0) abschnitte.splice(imJahr + 1, 0, einnahmenAufschluesselung);      // unter „Im Jahr“
    else abschnitte.push(einnahmenAufschluesselung);
    box.replaceChildren(kacheln,
      h("div", { class: "year-picker" }, sel),
      ...abschnitte.filter(Boolean));
    requestAnimationFrame(zahlenKlein);     // 0.14.10 (A-208 b): Kachelzahlen nach dem Rendern messen
  });
}

// ---------------------------------------------------------------- Buchungen
// Filterfeld + Liste: wer suchen will, tippt; wer nur blättern will, scrollt (Listen statt nur Suche)
// 0.13.1 (L-03/L-04): Zähler rechts in der listHead (Singular/Plural), optional mit eigenem Titel
function filterListe(daten, zeile, suchtext, leer = null, vorbelegt, titel = null) {
  const q = h("input", { type: "search", class: "breit", placeholder: "Filtern …", autocomplete: "off", value: vorbelegt || "" });
  const liste = h("div", { class: "liste" }), zaehler = h("span", { class: "muted" });
  const zeige = () => {
    const t = q.value.trim().toLowerCase();
    const r = daten.filter((d) => !t || suchtext(d).toLowerCase().includes(t));
    liste.replaceChildren(...(r.length ? r.map(zeile) : [h("p", { class: "muted pad" }, leer || "Keine.")]));
    zaehler.textContent = t ? `${r.length} von ${zaehlText(daten.length, "Eintrag", "Einträge")}` : zaehlText(daten.length, "Eintrag", "Einträge");
  };
  q.addEventListener("input", zeige); zeige();
  return h("div", {}, h("div", { class: "listHead" }, titel ? h("h2", {}, titel) : null, zaehler), h("div", { class: "row filter-suche" }, q), liste);   // 1.0.2: Filter so breit wie die Liste
}

// A-106 (0.11.0): Buchungskategorien kommen aus der Werteliste (state.wertelisten, alphabetisch)
const STEUER = ["keine", "AfA Wohnung", "AfA Küche", "Finanzierung", "Sofort"];

async function viewBuchungen(oeffnen = false) {
  const box = h("div");
  const q = hashQuery();
  const panelOffen = oeffnen || q.get("neu") === "1";
  document.body.classList.remove("dialog-open");
  const aktion = h("a", { class: "title-action", href: "#/buchungen?neu=1" }, "Buchung erfassen");
  rahmen("buchungen", box, "Buchungen", null, aktion, "Alle Einnahmen und Ausgaben — filtern nach Jahr, Kategorie und Status");
  await guard(box, async () => {
    await ladeWertelisten();
    const KAT = kategorienTexte();
    const u = await api("/uebersicht"); state.jahre = u.jahre;
    // 0.13.1 (Q-12/L-88): sobald ein Datumsparameter gesetzt ist, gilt der Zeitraum und der
    // Jahr-Filter wird ignoriert (Jahr = „alle“, das Dropdown zeigt „alle“)
    // 0.14.3 (Sören 26.12.): ohne Datumsparameter sind von/bis mit 1.1.–31.12. des gewählten
    // Jahres vorbelegt — nur Anzeige, Filter bleibt der Jahr-Filter, bis ein Datum geändert wird
    const fVonRoh = q.get("von") || "", fBisRoh = q.get("bis") || "";
    const zeitraum = !!(fVonRoh || fBisRoh);
    // Sören 26.12.2026: alle sechs Filter sind Mehrfachauswahl wie Kategorie/Steuerart/Status (leer = alle).
    // Jahr: jahr=2026,2027 — ohne Parameter gilt das Standardjahr, jahr=alle zeigt alle Jahre.
    const jahrRoh = q.get("jahr");
    const jahrTeile = (jahrRoh || "").split(",").map((s) => s.trim()).filter((v) => /^\d{4}$/.test(v));
    const jahrSet = new Set(zeitraum ? [] : (jahrRoh === null ? [String(state.jahr || u.jahr)] : jahrTeile));
    // 0.14.3 (Sören 26.12.): Vorbelegung der Datumsfelder = 1.1. bis 31.12. des gefilterten Jahres
    // (bei mehreren Jahren der ganze Bereich); „alle Jahre“ bleibt leer
    const jahreSort = [...jahrSet].sort();
    const fVon = fVonRoh || (jahreSort.length ? `${jahreSort[0]}-01-01` : "");
    const fBis = fBisRoh || (jahreSort.length ? `${jahreSort[jahreSort.length - 1]}-12-31` : "");
    const katSet = new Set(filterWerte(q.get("kategorie"), KAT));
    const stSet = new Set(filterWerte(q.get("steuerart"), STEUER.slice(1)));
    // 0.13.1 (L-31): kanonisch bleiben status=offen|bezahlt|zu_bestaetigen|storno; die
    // Anzeige-Begriffe „unbezahlt“/„beglichen“ akzeptiert das Frontend zusätzlich als Aliasse
    const STATUS_ALIAS = { unbezahlt: "offen", beglichen: "bezahlt" };
    const statusSet = new Set((q.get("status") || "").split(",").map((s) => s.trim()).filter(Boolean)
      .map((v) => STATUS_ALIAS[v] || v).filter((v) => STATUS_OPTIONEN.some(([w]) => w === v)));
    const richtungSet = new Set(filterWerte(q.get("richtung"), ["Einnahme", "Ausgabe"]));
    // WEG-Bezug als Mehrfachauswahl: erhöht Topf (Erhaltungsrücklage/Vorschuss WEG) · mindert Topf
    // (Häkchen) · kein WEG-Bezug; alte Links topf=1/weg_topf=1 werden abgebildet
    const WEG_WERTE = [["erhoeht", "erhöht Topf"], ["mindert", "mindert Topf"], ["ohne", "kein WEG-Bezug"]];
    const wegRoh = q.get("weg");
    const wegSet = new Set(filterWerte(wegRoh, WEG_WERTE.map(([w]) => w)));
    if (wegRoh === null) {
      // beide Alt-Parameter zusammen hießen früher UND → nur „mindert“ (Luna-Befund 26.12.)
      const altTopf = q.get("topf") === "1", altMindert = q.get("weg_topf") === "1";
      if (altTopf && !altMindert) { wegSet.add("erhoeht"); wegSet.add("mindert"); }
      if (altMindert) wegSet.add("mindert");
    }
    const nurZuBestaetigen = statusSet.has("zu_bestaetigen") && statusSet.size === 1;
    // 0.13.0-Fix 2: von/bis aus den übergebenen Parametern nehmen — sonst überschreibt die Closure
    // (fVon/fBis aus der alten URL) neue Werte und ein einmal gesetztes Datum lässt sich nicht leeren
    const filterUrl = (n, p = {}) => { if (katSet.size) n.set("kategorie", [...katSet].join(","));
      if (stSet.size) n.set("steuerart", [...stSet].join(","));
      const st = "status" in p ? p.status : (statusSet.size ? [...statusSet].join(",") : "");
      if (st) n.set("status", st);
      const r = "richtung" in p ? p.richtung : (richtungSet.size ? [...richtungSet].join(",") : "");
      if (r) n.set("richtung", r);
      const w = "weg" in p ? p.weg : (wegSet.size ? [...wegSet].join(",") : "");
      if (w) n.set("weg", w);
      const jp = "jahr" in p ? p.jahr : (jahrSet.size ? [...jahrSet].join(",") : "alle");
      if (jp) n.set("jahr", jp);
      const v = "von" in p ? p.von : fVonRoh, b = "bis" in p ? p.bis : fBisRoh;
      if (v) n.set("von", v); if (b) n.set("bis", b);
      for (const [k, val] of [...n]) if (!val) n.delete(k);      // leere Parameter (von=, bis= …) raus
      return n; };
    const go = (p = {}) => { location.hash = "#/buchungen?" + filterUrl(new URLSearchParams(), p); };
    // 0.13.0-Fix 1: „alle Jahre“ ohne jahr-Parameter laden (die API kennt kein jahr=alle);
    // 0.13.1 (L-30): die Kacheln rechnen aus der gefilterten Liste — keine Jahresauswertung nötig
    const zq = new URLSearchParams();
    if (jahrSet.size === 1) zq.set("jahr", [...jahrSet][0]);   // mehrere Jahre: ohne jahr laden, oben filtern
    if (fVonRoh) zq.set("von", fVonRoh);                // 0.13.0-Fix 2: Zeitraum an die API (nur echte Parameter, nicht die Vorbelegung)
    if (fBisRoh) zq.set("bis", fBisRoh);
    zq.set("limit", "2000");                            // 0.13.1 (L-30): alles auf einer Seite, Kacheln aus der Liste
    const z = await api("/zahlungen?" + zq);
    const datum = (x) => x.datum_zahlung || x.datum_rechnung || "";
    z.sort((a, b) => datum(b).localeCompare(datum(a)) || b.id - a.id);
    const topfZufluss = (x) => x.kategorie_schluessel === "erhaltungsruecklage" || x.kategorie_schluessel === "vorschuss_weg";
    // WEG-Art disjunkt: Häkchen = mindert; Erhaltungsrücklage/Vorschuss WEG ohne Häkchen = erhöht; sonst ohne Bezug
    const wegArt = (x) => x.weg_topf ? "mindert" : topfZufluss(x) ? "erhoeht" : "ohne";
    const zGefiltert = z.filter((x) => (!jahrSet.size || jahrSet.has(String(x.jahr)))
      && (!katSet.size || katSet.has(x.kategorie)) && (!stSet.size || stSet.has(x.steuerart))
      && (!richtungSet.size || richtungSet.has(x.richtung)) && (!wegSet.size || wegSet.has(wegArt(x))));
    const zStatus = zGefiltert.filter((x) => !statusSet.size || [...statusSet].filter((v) => v !== "zu_bestaetigen").some((v) => STATUS_FILTER[v](x)));
    // 0.13.1 (L-29): Filter filtern nur — Monatsvorgänge verschwinden nicht bei Kategorie-/Steuerart-/
    // Richtungs-/WEG-Topf-Filtern (sie haben keine natürlichen Filtereigenschaften); nur der Status-Filter
    // (Kachelachse) blendet sie aus
    let monate = [];
    if (!statusSet.size || statusSet.has("offen") || statusSet.has("zu_bestaetigen")) {
      monate = await offeneMonatsvorgaenge().catch(() => []);
    }
    const gemischt = [...monate.map((x) => ({ monat: x })), ...zStatus.map((x) => ({ zahlung: x }))];
    const filter = filterListe(gemischt, (x) => x.monat ? monatsvorgangZeile(x.monat) : buchungZeile(x.zahlung),
      (x) => (x.monat ? [x.monat.titel, x.monat.unter] : [x.zahlung.verwendung, x.zahlung.empfaenger, x.zahlung.kategorie, x.zahlung.steuerart, x.zahlung.betrag, x.zahlung.rechnungsnr, x.zahlung.notiz, x.zahlung.datum_zahlung, buchungStatus(x.zahlung)]).filter(Boolean).join(" "),
      undefined, undefined, "Suche");
    // 0.13.0-Fix 4 (Sören 25.12.): alle sechs Filter-Dropdowns im selben Klapp-Look (einfachFeld/
    // mehrfachFeld) — Werte, unten „alle …“; 0.13.1 (L-35/L-87): Jahr „alle“, kurze Labels
    const jahre = (u.jahre && u.jahre.length ? u.jahre : [...jahrSet]).map(String);
    const jahrFeld = mehrfachFeld("alle Jahre", jahre.map((j) => [j, j]), jahrSet,
      () => { const j = [...jahrSet]; state.jahr = j.length === 1 ? +j[0] : null; go({ jahr: j.length ? j.join(",") : "alle", von: "", bis: "" }); });
    jahrFeld.classList.add("filter-jahr");
    const richtungFeld = mehrfachFeld("alle Richtungen",
      [["Einnahme", "Einnahmen"], ["Ausgabe", "Ausgaben"]], richtungSet, go);
    richtungFeld.classList.add("filter-richtung");
    // 0.14.1 (Sören 26.12.): „alle WEG-Relevanz“ auch als Text für „alles ausgewählt“ — gleich wie das Feld
    const topfFeld = mehrfachFeld("alle WEG-Relevanz", WEG_WERTE, wegSet, go);
    topfFeld.classList.add("filter-topf");
    // 0.13.1 (Q-12): von/bis rechts mit sichtbarer Beschriftung „von“/„bis“
    const vonFeld = fld("von", h("input", { type: "date", class: "filter-datum", value: fVon, onchange: (e) => go({ von: e.target.value, bis: fBis, jahr: "alle" }) }), "filter-von");
    const bisFeld = fld("bis", h("input", { type: "date", class: "filter-datum", value: fBis, onchange: (e) => go({ von: fVon, bis: e.target.value, jahr: "alle" }) }), "filter-bis");
    const katFeld = mehrfachFeld("alle Kategorien", KAT.map((k) => [k, k]), katSet, go);
    katFeld.classList.add("filter-kat");
    const steuerFeld = mehrfachFeld("alle Steuerarten", STEUER.slice(1).map((s) => [s, s]), stSet, go);
    steuerFeld.classList.add("filter-steuer");
    const statusFeld = mehrfachFeld("alle Status", STATUS_OPTIONEN, statusSet, go);
    statusFeld.classList.add("filter-status");
    // 0.14.8 (A-203 g, Sören 26.12.: „Aufbau harmonisch“): Zeile 1 = Jahr (fest 120 px) + von/bis rechts
    // daneben; Zeile 2 = Richtung, Kategorien, Steuerarten, Status, WEG-Relevanz. Mobil ordnet CSS die
    // vier Paare: Jahr|Richtung · Kategorien|Steuerarten · Status|WEG-Relevanz · von|bis
    const filterControls = h("div", { class: "booking-filters" },
      h("div", { class: "filter-zeile" }, jahrFeld, vonFeld, bisFeld),
      h("div", { class: "filter-zeile" }, richtungFeld, katFeld, steuerFeld, statusFeld, topfFeld));
    // 0.13.1 (L-30): Kacheln folgen Jahr/Kategorie/Steuerart/Richtung/WEG-Topf/von-bis — der Status
    // ist die Kachelachse, nicht der Filter; Storno-Paare zählen über die Einzelsicht nicht mit
    const keinStorno = (x) => !x.storno_von_id && !x.storniert_durch_id;
    const kBezahlt = zGefiltert.filter((x) => x.richtung === "Ausgabe" && x.bezahlt === "ja" && keinStorno(x));
    const kOffen = zGefiltert.filter((x) => x.richtung === "Ausgabe" && x.bezahlt === "nein" && keinStorno(x));
    const sum = (arr) => arr.reduce((s, x) => s + (x.betrag_cent || 0), 0);
    const kachelLink = (status) => "#/buchungen?" + filterUrl(new URLSearchParams(), { status });
    const zahlen = zahlenReihe(
      zahlenZelle("Beglichen", euro(sum(kBezahlt)), zaehlText(kBezahlt.length, "Buchung", "Buchungen") + " beglichen", "bezahlt", false, kachelLink("bezahlt")),
      zahlenZelle("Unbezahlt", euro(sum(kOffen)), zaehlText(kOffen.length, "offener Posten", "offene Posten"), "open", sum(kOffen) > 0, kachelLink("offen")),
      zahlenZelle("Bestätigen", String(monate.length), "Turnus", "warn", monate.length > 0, kachelLink("zu_bestaetigen")));   // 0.14.9 (A-207): feste Detailzeile ohne Zähler; 1.0.7 (A-224): „Turnus“
    // Anlegen klappt im Panel-Stil auf wie „Ticket erfassen“ (0.9.2): ?neu=1, section.neu-panel, „Abbrechen“
    const panel = panelOffen ? h("section", { class: "neu-panel" }) : null;
    const rueckweg = filterUrl(new URLSearchParams());
    for (const [key, value] of [...rueckweg]) if (!value) rueckweg.delete(key);
    let panelInitial = null;      // W3: Schnappschuss der Formulare nach dem Aufbau (nicht erst beim Klick)
    const schliessen = async () => {
      // nach erfolgreicher Buchung stehen .ok-Meldungen im Panel — dann ohne Rückfrage schließen
      if (panelInitial && !panel?.querySelector(".ok") && !(await verwerfenPruefen(panel, panelInitial))) return;
      try { sessionStorage.setItem("reimora-focus-buchung-cta", "1"); } catch (_) { /* Speicher gesperrt */ }
      location.hash = "#/buchungen" + (rueckweg.size ? "?" + rueckweg : "");
    };
    box.replaceChildren(...[panel, zahlen, filterControls,
      h("section", { class: "booking-section" }, filter)].filter(Boolean));   // „Suche“-Kopf kommt aus filterListe (L-04)
    requestAnimationFrame(zahlenKlein);     // 0.14.10 (A-208 b): Kachelzahlen nach dem Rendern messen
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

// U-41 (Sören 26.12.2026): derselbe Ablauf wie im Buchungsdetail (Dialog „Als bezahlt markieren?“ mit
// Zahlungsdatum, PUT bezahlt=ja) — als Funktion, damit Dashboard und Detail dieselbe Logik nutzen
async function alsBezahltMarkieren(z, msg, danach) {
  const b = await bestaetigen("Als bezahlt markieren?", { text: "Setzt die Buchung auf bezahlt; das Steuerjahr folgt dem gewählten Zahlungsdatum.",
    eingabe: { label: "Zahlungsdatum", type: "date", value: lokalHeute() }, grund: true, ok: "Als bezahlt markieren" });
  if (!b) return false;
  try { await api("/zahlungen/" + z.id, { method: "PUT", json: { bezahlt: "ja", datum_zahlung: b.wert, grund: b.grund } }); }
  catch (e) { if (msg) meldung(msg, e.message); return false; }
  if (danach) await danach();      // getrennt vom PUT: ein fehlgeschlagener Refresh ist kein Buchungsfehler (Luna 26.12.)
  return true;
}

function buchungZeile(z, aktion = "neu", msg = null, danach = null) {
  const status = buchungStatus(z);
  const statusClass = z.bezahlt === "ja" && !z.storno_von_id && !z.storniert_durch_id ? "paid" : "openT";
  const inaktiv = z.status !== "aktiv" || !!z.storniert_durch_id || !!z.storno_von_id;
  const ico = z.kategorie_schluessel === "reparatur" ? "tool" : z.kategorie_schluessel === "miete" || z.richtung === "Einnahme" ? "card" : "trend";   // A-124: Schlüssel statt Text
  const metadata = [fmtD(z.datum_zahlung || z.datum_rechnung), z.kategorie, z.empfaenger].filter(Boolean).join(" · ");   // 0.14.11 (A-211 a): Datum vorn, mobil sonst abgeschnitten
  return h("article", { class: "booking-row" },
    h("a", { class: "booking-row-main", href: "#/buchung/" + z.id },
      h("span", { class: "ic" }, icon(ico)),
      h("span", { class: "booking-copy" }, h("strong", {}, z.verwendung), h("small", {}, metadata),
        // 1.0.9 (A-229): Tags in einer eigenen Reihe — nebeneinander, solange Platz ist, dann Umbruch
        h("span", { class: "tag-reihe" }, h("span", { class: "tag " + statusClass }, status),
          z.vorgangsbuchung ? h("span", { class: "tag blau" }, "Turnus") : null, z.weg_topf ? h("span", { class: "tag weg" }, "WEG-Topf") : null,   // 1.0.7 (A-224): „Turnus“ statt „Monatsvorgang“
          z.richtung === "Einnahme" && z.kategorie_steuerrelevant === 0 ? h("span", { class: "tag gelb" }, "nicht steuerrelevant") : null)),
      h("span", { class: "booking-amount " + (stornoZeile(z) ? "storno" : z.richtung === "Einnahme" ? "einnahme" : "ausgabe") }, h("strong", {}, betragAnzeige(z) + " €"), z.steueranteil_prozent !== 100 ? h("small", { class: "anteil" }, z.steueranteil_prozent + " %") : null, h("small", {}, z.storno_von_id ? "Rückbuchung" : (z.richtung || "Buchung")))),   // 1.0.7 (A-224): Storno-Zeile neutral, Gegenbuchung mit Minus und „Rückbuchung“
    aktion === "bezahlen"
      ? h("button", { class: "again", type: "button", "aria-label": `Buchung „${z.verwendung}“ als bezahlt markieren`, onclick: () => alsBezahltMarkieren(z, msg, danach) }, icon("check"), h("span", {}, "Als bezahlt"))
      : h("a", { class: "again" + (inaktiv ? " is-muted" : ""), href: inaktiv ? null : "#/buchungen?neu=1&wiederholen=" + z.id, "aria-label": `Neu aus Buchung „${z.verwendung}“`, "aria-disabled": inaktiv ? "true" : null, tabindex: inaktiv ? "-1" : "0" }, icon("again"), h("span", {}, "neu aus Buchung")));
}

async function viewBuchung(id) {
  // 0.13.1 (L-10): zerstörende Aktionen (Stornieren/Löschen) oben rechts in der Titelzeile
  const aktionen = h("div", { class: "row aktionen" });
  const box = h("div"); rahmen("buchungen", box, "Buchung", null, aktionen, "…", "");   // Titel/Untertitel kommen unten mit der Buchung (0.13.0)
  try {
    await ladeWertelisten();
    const z = await api("/zahlungen/" + id);
    // 0.13.0: Detailseite — Titel = Verwendung, Untertitel = Kategorie · Jahr (nie Datum, keine Dopplung)
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = z.verwendung;
    if (unterEl) unterEl.textContent = `${z.kategorie} · ${z.jahr}`;
    const msg = h("div");
    const aktion = (pfad, text, klartext, cls = "sek") => h("button", { class: cls, onclick: async () => {
      const b = await bestaetigen(`${text}?`, { text: klartext, grund: true, ok: text, gefahr: cls === "gefahr" });
      if (!b) return;
      try { await api(`/zahlungen/${id}/${pfad}`, { json: { grund: b.grund } }); viewBuchung(id); } catch (e) { meldung(msg, e.message); } } }, text);
    // 0.13.1 (L-10): Stornieren (nur aktiv, nicht storniert) und Löschen in die Titelzeile
    aktionen.replaceChildren(
      z.status === "aktiv" && !z.storno_von_id && !z.storniert_durch_id ? aktion("storno", "Stornieren",
        "Legt eine Gegenbuchung mit umgekehrtem Betrag an. Beide Zeilen bleiben sichtbar und zählen in den Summen; die Soll-Zuordnung wird aufgehoben.", "gefahr") : null,
      h("button", { class: "gefahr", type: "button", onclick: () => loesche("zahlung", id, `Buchung „${z.verwendung}“`, () => { location.hash = "#/buchungen"; }, msg) }, "Löschen"));
    const anzeige = (v) => (typeof v === "string" && v.trim().toLowerCase() === "nicht vorhanden") ? "–" : v;
    const janein = (v) => v === "ja" ? "Ja" : v === "nein" ? "Nein" : v;   // U-30/A5; 0.14.2: nur Ja/Nein
    // B3/U-34: Mieteingangs-Buchung zeigt die vier Positionen aus den Zuordnungen und „Datum Zahlung“ —
    // ohne Steuerart, Rechnungsnummer, Fälligkeit und WEG-Topf-Zeile. Alle anderen Buchungen bleiben wie bisher.
    const mieteBuchung = z.richtung === "Einnahme" && z.kategorie_schluessel === "miete";   // A-124: Schlüssel statt Text
    const mieteRows = [["Betrag", betragAnzeige(z) + " €"], ["Steuerjahr", z.steuerjahr], ["Richtung", z.richtung],   // 1.0.7 (A-224): Storno-Gegenbuchung mit Minus
      ["Kategorie", z.kategorie], ["Jahr", z.jahr], ["von", z.empfaenger], ["Datum Rechnung", fmtD(z.datum_rechnung)],
      ["Bezahlt", janein(z.bezahlt)], ["Datum Zahlung", fmtD(z.datum_zahlung)], ["Quelle (Import)", z.quelle],
      ["Kommentar", z.notiz], ["Herkunft", z.herkunft]].concat(z.steueranteil_prozent !== 100 ? [["Steueranteil", z.steueranteil_prozent + " %"]] : []);
    const andereRows = [["Betrag", betragAnzeige(z) + " €"], ["Steuerjahr", z.steuerjahr], ["Richtung", z.richtung], ["Kategorie", z.kategorie], ["Steuerart", z.steuerart],   // 1.0.7 (A-224): Storno-Gegenbuchung mit Minus
      ...(z.steueranteil_prozent !== 100 ? [["Steueranteil", z.steueranteil_prozent + " %"]] : []), ["Jahr", z.jahr],
      ["von", z.empfaenger], ["Rechnungsnr.", z.rechnungsnr], ["Datum Rechnung", fmtD(z.datum_rechnung)], ["Fälligkeit", fmtD(z.faellig)],
      ["Bezahlt", janein(z.bezahlt)], ["Datum Zahlung", fmtD(z.datum_zahlung)], ["Quelle (Import)", z.quelle], ["Kommentar", z.notiz],
      ["WEG-Topf", z.weg_topf ? "mindert den Topf — ja" : null], ["Herkunft", z.herkunft]];
    const rows = (mieteBuchung ? mieteRows : andereRows)
      .map(([k, v]) => [k, anzeige(v)])
      .filter(([, v]) => v !== null && v !== undefined && v !== "");
    // 0.13.0: Hinweis „nicht steuerrelevant“ im Detail (Einnahmen mit Kategorie-Flag 0)
    if (z.richtung === "Einnahme" && z.kategorie_steuerrelevant === 0) rows.push(["Steuerrelevanz", "nicht steuerrelevant"]);
    // B5/N2: WEG-Buchung zeigt „gezahlt X von Soll Y“ (Hausgeld, Rücklage in Klammern) — nur wenn verknüpft
    if (z.weg)
      rows.splice(1, 0, ["WEG", `gezahlt ${euro(z.weg.gezahlt_hausgeld_cent)} von Soll ${euro(z.weg.soll_hausgeld_cent)} ` +
        `(davon Rücklage ${euro(z.weg.gezahlt_ruecklage_cent)} von ${euro(z.weg.soll_ruecklage_cent)})`]);
    // Bearbeiten (U-23/A7): alles außer der Richtung (nur über Storno + neue Buchung);
    // B5/A7: bei Vorgangsbuchungen (Mieteingang/WEG-Zahlung) sind bezahlt/Zahlungsdatum/Kategorie gesperrt;
    // 0.13.1 (Q-11): Betrag aktiver Ausgaben/Einnahmen ist hier änderbar (Vorzeichen folgt der Richtung)
    const eVw = h("input", { value: z.verwendung }), eEmp = h("input", { value: z.empfaenger || "" }), eRnr = h("input", { value: z.rechnungsnr || "" });
    const eDr = h("input", { type: "date", value: z.datum_rechnung || "" }), eFa = h("input", { type: "date", value: z.faellig || "" });
    const eBez = h("select", {}, opts(["ja", "nein"], z.bezahlt)), eDz = h("input", { type: "date", value: z.datum_zahlung || "" });
    const eKat = h("select", {}, opts(kategorienTexte(), z.kategorie)), eSt = h("select", {}, opts(STEUER, z.steuerart));
    // 0.15.0 (A-215): Steueranteil im Bearbeiten — Wert übernehmen, Sichtbarkeit je nach Richtung/Steuerart
    const eAnteil = h("input", { type: "number", min: "1", max: "100", step: "1", inputmode: "numeric", value: String(z.steueranteil_prozent ?? 100) });
    const eAnteilFeld = fld("Steueranteil %", eAnteil, "steueranteil");
    const eAnteilZeigen = () => {
      const afa = z.richtung === "Ausgabe" && (eSt.value === "AfA Wohnung" || eSt.value === "AfA Küche");
      if (afa) eAnteil.value = "100";
      const eintrag = (state.wertelisten?.zahlung_kategorie || []).find((x) => x.text === eKat.value);
      const relevant = (z.richtung === "Ausgabe" && (eSt.value === "Sofort" || eSt.value === "Finanzierung"))
        || (z.richtung === "Einnahme" && !!eintrag && eintrag.steuerrelevant !== 0);
      eAnteilFeld.hidden = !relevant;
    };
    eSt.addEventListener("change", eAnteilZeigen);
    eKat.addEventListener("change", eAnteilZeigen);
    eAnteilZeigen();
    if (z.vorgangsbuchung) { eBez.disabled = true; eDz.disabled = true; eKat.disabled = true; }
    const eBetrag = (z.vorgangsbuchung || z.storno_von_id || z.storniert_durch_id)
      ? null : h("input", { inputmode: "decimal", value: cents(Math.abs(z.betrag_cent)) });
    const eWeg = h("input", { type: "checkbox", checked: !!z.weg_topf });
    const eNotiz = h("textarea", { rows: 3 }, z.notiz || "");
    // W4 (A-109): Buchungsjahr nur im Bearbeiten von Hand setzbar (leer = automatisch); 0.13.0: Grund optional
    const eJahr = h("input", { type: "number", min: 1980, max: 2100, placeholder: "leer = folgt dem Zahlungsdatum" });
    if (z.vorgangsbuchung) eJahr.disabled = true;   // 1.0.6 (A-223): Jahr folgt bei Monatsvorgängen dem Vorgang
    const eGrund = h("input", { placeholder: "optional: Begründung" });
    // 1.0.5 (A-220/A-222): kurzer Hinweis nur, wenn Felder gesperrt sind; Storno zuerst (auch eine
    // stornierte Turnusbuchung trägt vorgangsbuchung=1 und ist über Storno schon erledigt)
    const gesperrtHinweis = (z.storno_von_id || z.storniert_durch_id)
      ? "Betrag gesperrt — Storno-Buchungen bleiben unverändert."
      : z.vorgangsbuchung
      ? "Einige Felder gesperrt — für Änderungen den Eintrag stornieren und neu bestätigen." : null;
    const bearbForm = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      const body = { verwendung: eVw.value, empfaenger: eEmp.value, rechnungsnr: eRnr.value, datum_rechnung: eDr.value, faellig: eFa.value,
        bezahlt: eBez.value, datum_zahlung: eDz.value, kategorie: eKat.value, steuerart: eSt.value, steueranteil_prozent: +eAnteil.value || 100, notiz: eNotiz.value, grund: eGrund.value };
      if (eBetrag && eBetrag.value.trim()) body.betrag = eBetrag.value;      // 0.13.1 (Q-11): Betrag senden
      if (eJahr.value && !z.vorgangsbuchung) body.jahr = +eJahr.value;   // 1.0.6 (A-223): bei Turnusbuchungen nie mitsenden
      body.weg_topf = eWeg.checked ? 1 : 0;
      try { await api("/zahlungen/" + id, { method: "PUT", json: body }); viewBuchung(id); } catch (err) { meldung(msg, err.message); }
    } }, fld("Verwendung", eVw, "voll"), eBetrag ? fld("Betrag (€)", eBetrag) : null, fld("Empfänger", eEmp), fld("Rechnungsnr.", eRnr), fld("Datum Rechnung", eDr), fld("Fälligkeit", eFa),
      fld("bezahlt", eBez), fld("Datum Zahlung", eDz), fld("Kategorie", eKat), fld("Steuerart", eSt), eAnteilFeld, fld("Buchungsjahr", eJahr),
      h("label", { class: "check voll" }, eWeg, " mindert WEG-Topf (Ausgaben und Einnahmen gleich)"),
      fld("Notiz", eNotiz, "voll"), fld("Begründung", eGrund, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
        abbrechenPlatz(() => bearbForm, () => { bearbForm.closest("details")?.removeAttribute("open"); }),
        gesperrtHinweis ? h("p", { class: "muted" }, gesperrtHinweis) : null), msg);
    // „als bezahlt markieren“ (U-24/A7): offene Buchung, Datum mit Vorbelegung heute; 0.13.1 (Q-4): Begründung optional
    const bezahltKnopf = istOffen(z) ? h("button", { class: "sek", type: "button",
      onclick: () => alsBezahltMarkieren(z, msg, () => viewBuchung(id)) }, "als bezahlt markieren") : null;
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
    // 0.13.1 (L-08/L-09/L-10): Reihenfolge Ding → Bearbeiten/als bezahlt → Beleg → Historie (klappbar);
    // Stornieren/Löschen stehen oben rechts in der Titelzeile
    box.replaceChildren(
      h("a", { href: "#/buchungen" }, "← Buchungen"),
      h("dl", { class: "kv" }, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
      positionen,
      vorschl,
      z.richtung === "Ausgabe" && z.steuerjahr && z.datum_zahlung && /-(12-(2[2-9]|3[01])|01-(0[1-9]|10))$/.test(z.datum_zahlung)
        ? steuerjahrWahl({ id: z.id, steuerjahr_hinweis: { hinweis: "Zahlung im 10-Tage-Fenster um den Jahreswechsel (§ 11 Abs. 2 EStG) – Steuerjahr bewusst wählen.", standard: +z.datum_zahlung.slice(0, 4), alternative: z.datum_zahlung.slice(5, 7) === "12" ? +z.datum_zahlung.slice(0, 4) + 1 : +z.datum_zahlung.slice(0, 4) - 1 } }) : null,
      h("details", { class: "aktion" }, h("summary", {}, "Bearbeiten"), bearbForm),
      bezahltKnopf ? h("div", { class: "row" }, bezahltKnopf) : null,
      msg,
      z.dokumente.length ? [h("h2", {}, "Beleg"), h("div", { class: "anhaenge" }, z.dokumente.map((a) => anhangEl(a, () => viewBuchung(id))))] : null,
      historieBlock(z.verlauf));
  } catch (e) { if (e.message !== "Anmeldung erforderlich") meldung(box, e.message); }
}

// ---------------------------------------------------------------- Suche
const TREFFER = { zahlung: ["Buchung", (x) => "#/buchung/" + x.id], vorgang: ["Ticket", (x) => "#/ticket/" + x.id], eintrag: ["Eintrag", (x) => "#/ticket/" + x.vorgang_id],
  kontakt: ["Kontakt", (x) => "#/kontakt/" + x.id], objekt: ["Objekt", (x) => "#/objekt/" + x.id], mietverhaeltnis: ["Mietverhältnis", (x) => "#/mietverhaeltnis/" + x.id],
  weg: ["WEG", (x) => "#/weg/" + x.id],
  ereignis: ["Ereignis", (x) => (x.weg_id ? "#/weg/" + x.weg_id : x.mietverhaeltnis_id ? "#/mietverhaeltnis/" + x.mietverhaeltnis_id : "#/objekt/" + x.objekt_id) + "?ereignis=" + x.id],
  vertrag: ["Vertrag", (x) => "#/objekt/" + x.objekt_id + "?vertrag=" + x.id],
  darlehen: ["Finanzierung", (x) => "#/objekt/" + x.objekt_id + "?darlehen=" + x.id],   // 0.14.0: Kreditraten-Turnus
  // 0.13.1 (L-46/U-28): Soll-Zeilen verlinken auf das Mietverhältnis, Verlaufs-Begründungen auf den Datensatz
  sollstellung: ["Soll-Zeile", (x) => "#/mietverhaeltnis/" + x.mietverhaeltnis_id],
  aenderung: ["Verlauf", (x) => x.zahlung_id ? "#/buchung/" + x.zahlung_id : x.vorgang_id ? "#/ticket/" + x.vorgang_id
    : x.mietverhaeltnis_id ? "#/mietverhaeltnis/" + x.mietverhaeltnis_id : x.kontakt_id ? "#/kontakt/" + x.kontakt_id
    : x.objekt_id ? "#/objekt/" + x.objekt_id : x.weg_id ? "#/weg/" + x.weg_id : "#/suche"] };

async function viewSuche() {
  const q = hashQuery().get("q") || "";
  const box = h("div", { class: "search-treffer" }); const feld = h("input", { type: "search", class: "breit", placeholder: "Buchungen, Tickets, Kontakte, Objekte, Mietverhältnisse, Ereignisse, Verträge, Finanzierungen …", value: q, autocomplete: "off", "aria-label": "Suchbegriff" });
  let nr = 0, timer = null;
  // Live-Suche: 300 ms nach dem letzten Tastendruck; nur die jüngste Antwort zählt, Enter/Knopf suchen sofort
  const suche = async () => {
    clearTimeout(timer);
    if (!box.isConnected) return;
    const text = feld.value.trim(); const mein = ++nr;
    history.replaceState(null, "", "#/suche" + (text ? "?q=" + encodeURIComponent(text) : ""));
    if (!text) { box.removeAttribute("aria-busy"); return box.replaceChildren(h("p", { class: "muted" }, "Suchbegriff eingeben — die Treffer erscheinen beim Tippen.")); }
    box.setAttribute("aria-busy", "true");
    try {
      const r = await api("/suche?q=" + encodeURIComponent(text));
      if (mein !== nr) return;
      box.replaceChildren(h("h2", {}, `Treffer für „${text}“ (${r.length})`), h("div", { class: "liste" }, r.length ? r.map((x) => {
        const t = TREFFER[x.typ] || [x.typ, () => "#/suche"];
        return h("a", { class: "item", href: t[1](x) }, h("div", { class: "t" }, x.titel), h("div", { class: "s" }, [h("span", { class: "tag" }, t[0]), x.auszug.replace(/[\[\]]/g, "")]));
      }) : h("p", { class: "muted pad" }, "Keine.")));
    } catch (e) { if (mein === nr && e.message !== "Anmeldung erforderlich") meldung(box, e.message); }
    finally { if (mein === nr) box.removeAttribute("aria-busy"); }
  };
  feld.addEventListener("input", () => { clearTimeout(timer); nr++; timer = setTimeout(suche, 300); });   // nr++ sofort: laufende Antworten werden schon beim Tippen verworfen
  rahmen("suche", h("div", {}, h("form", { class: "row search-form", onsubmit: (e) => { e.preventDefault(); suche(); } }, feld), box), "Suche", null, null, "App-Daten durchsuchen");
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
    case "kreditrate": { const p = hashPath(); return p[2] ? viewKreditrate(+p[1], p[2]) : um("#/buchungen?status=zu_bestaetigen"); }   // 0.14.0: Kreditrate bestätigen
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

// 0.14.13 (A-213): Die PWA lädt sich selbst neu, wenn eine neue Fassung da ist.
// controllerchange feuert auch beim allerersten SW-Install (clients.claim) — dieser erste Wechsel
// wird übersprungen, jeder spätere lädt neu (Luna-Befund 0.14.13: Flag nicht auf den Startwert einfrieren).
if ("serviceWorker" in navigator) {
  let ersterWechsel = !navigator.serviceWorker.controller;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (ersterWechsel) { ersterWechsel = false; return; }
    location.reload();
  });
  navigator.serviceWorker.register("/sw.js").catch(() => {});
  // iOS-PWA bleibt beim Zurückkehren im alten DOM: beim Sichtbarwerden nach einem SW-Update fragen
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") return;
    navigator.serviceWorker.getRegistration().then((r) => r && r.update()).catch(() => {});
  });
}

// 0.14.13 (A-213, Sören 27.12.2026): Herunterziehen zum Aktualisieren — nur in der installierten PWA
// (im Browser-Tab gibt es die native Geste), kein eigener Button. Auslösen ab 80 px Zug.
// Optik nur über Klassen (CSP style-src 'self': keine Inline-Styles im Skript).
function herunterziehen() {
  const pwa = (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || navigator.standalone === true;
  if (!pwa) return;
  document.documentElement.classList.add("pwa");
  const SCHWELLE = 80, MAX = 110;
  const text = h("span", {}, "Ziehen zum Aktualisieren");
  const zeiger = h("div", { class: "ptr", "aria-hidden": "true" }, text);
  document.body.append(zeiger);
  let startY = null, zug = 0;
  const zurueck = () => {
    startY = null; zug = 0;
    zeiger.classList.remove("an", "bereit", "laedt");
    text.textContent = "Ziehen zum Aktualisieren";
  };
  document.addEventListener("touchstart", (e) => {
    if (e.touches.length !== 1 || window.scrollY > 0) return;
    if (e.target.closest && e.target.closest("input, textarea, select")) return;
    startY = e.touches[0].clientY;
  }, { passive: true });
  document.addEventListener("touchmove", (e) => {
    if (startY === null) return;
    const dy = e.touches[0].clientY - startY;
    if (dy <= 0 || window.scrollY > 0) { zurueck(); return; }   // Luna-Befund: zurück über den Startpunkt → Zug verwerfen
    if (e.cancelable) e.preventDefault();          // Safari soll nicht mitscrollen
    if (zeiger.classList.contains("laedt")) return;
    zug = Math.min(MAX, dy);
    zeiger.classList.add("an");
    zeiger.classList.toggle("bereit", zug >= SCHWELLE);
    text.textContent = zug >= SCHWELLE ? "Loslassen zum Aktualisieren" : "Ziehen zum Aktualisieren";
  }, { passive: false });
  document.addEventListener("touchend", () => {
    if (startY === null) return;
    if (zug >= SCHWELLE) {
      zeiger.classList.add("laedt");
      text.textContent = "Aktualisiere …";
      location.reload();
      return;
    }
    zurueck();
  });
  document.addEventListener("touchcancel", zurueck);
}

herunterziehen();
start();
