"use strict";
// Reimora PWA — reine Anzeige. Alle Beträge/Summen kommen fertig formatiert vom Backend.
const $app = document.getElementById("app");
const state = { jahre: [], jahr: null };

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
    try { await api("/login", { json: { passwort: pw.value } }); location.hash = "#/uebersicht"; start(); }
    catch (err) { meldung(out, err.message); }
  } }, h("h1", {}, "Reimora"), pw, h("button", { type: "submit" }, "Anmelden"), out);
  $app.replaceChildren(form);
  pw.focus();
}

// ---------------------------------------------------------------- Rahmen
const TABS = [["uebersicht", "Start"], ["vorgaenge", "Vorgänge"], ["erfassen", "Erfassen"], ["eingang", "Eingang"], ["buchungen", "Zahlen"], ["mehr", "Mehr"]];

function rahmen(aktiv, inhalt) {
  const q = h("input", { type: "search", placeholder: "Suchen …", value: aktiv === "suche" ? (hashQuery().get("q") || "") : "" });
  const kopf = h("header", {}, h("h1", {}, "Reimora"),
    h("form", { onsubmit: (e) => { e.preventDefault(); location.hash = "#/suche?q=" + encodeURIComponent(q.value); } }, q));
  const nav = h("nav", {}, TABS.map(([id, t]) => h("a", { href: "#/" + id, class: id === aktiv ? "aktiv" : "" }, t)));
  $app.replaceChildren(kopf, h("main", {}, inhalt), nav);
  if (typeof betriebBanner === "function") betriebBanner();      // roter Hinweis bei fehlgeschlagenem Dump/Spiegel/Eingang (p3.js)
}

function hashQuery() { return new URLSearchParams((location.hash.split("?")[1] || "")); }
function hashPath() { return (location.hash.slice(2).split("?")[0] || "uebersicht").split("/"); }

function fristenBlock(f) {
  if (!f || !f.offen_gesamt) return h("p", { class: "muted" }, "Keine offenen Vorgänge.");
  const zeilen = [...f.ueberfaellig, ...f.bald];
  return h("div", {}, h("h2", {}, `Vorgänge (${f.offen_gesamt} offen)`),
    zeilen.length ? h("div", { class: "liste" }, zeilen.map(vorgangZeile)) : h("p", { class: "muted" }, "Keine Frist überfällig oder in den nächsten 7 Tagen."),
    h("p", {}, h("a", { href: "#/vorgaenge" }, "alle Vorgänge →")));
}

function karte(label, wert, warn) { return h("div", { class: "card" + (warn ? " warn" : "") }, h("div", { class: "l" }, label), h("div", { class: "v" }, wert + " €")); }

// ---------------------------------------------------------------- Übersicht
async function viewUebersicht() {
  const box = h("div");
  rahmen("uebersicht", box);
  try {
    const u = await api("/uebersicht" + (state.jahr ? "?jahr=" + state.jahr : ""));
    state.jahre = u.jahre; state.jahr = u.jahr;
    const a = u.werte.anzeige;
    const sel = h("select", { onchange: (e) => { state.jahr = +e.target.value; viewUebersicht(); } },
      (u.jahre.length ? u.jahre : [u.jahr]).map((j) => h("option", { value: j, selected: j === u.jahr }, j)));
    const msg = h("div");
    const imp = h("input", { type: "file", accept: ".xlsx", class: "datei" });
    box.replaceChildren(
      fristenBlock(u.vorgaenge),
      h("div", { class: "row" }, h("h2", {}, "Zahlen "), sel),
      h("div", { class: "cards" },
        karte("bezahlt", a.bezahlt), karte("noch offen", a.offen, u.werte.offen_cent > 0), karte("AfA Basis (inkl. offener Raten)", a.afa_wohnung_leitwert), karte("davon bezahlt", a.afa_wohnung_davon_bezahlt),
        karte("Finanzierung", a.finanzierung), karte("Sofort", a.sofort), karte("Zinsen", a.zinsen), karte("Kredit Rest", a.kredit_rest), karte("Eigenkapital", a.eigenkapital)),
      h("h2", {}, "Mieteingang"),
      u.mietverhaeltnisse.length ? u.mietverhaeltnisse.map((m) => h("div", { class: "card" + (m.warnung_cent > 0 ? " warn" : "") },
        h("div", { class: "l" }, `${m.mieter} · ${m.objekt}`),
        h("div", { class: "v" }, m.warnung_cent > 0 ? `Rückstand ${m.warnung} € (mahnreif)` : m.rueckstand_cent > 0 ? `fällig ${m.rueckstand} € (Warnung ab 15.)` : "kein Rückstand"),
        m.naechste_erwartete ? h("div", { class: "muted" }, `nächste: ${m.naechste_erwartete.periode} ${m.naechste_erwartete.art}`) : null))
        : h("p", { class: "muted" }, "Noch kein Mietverhältnis angelegt."),
      h("h2", {}, "Excel"),
      h("div", { class: "row" },
        h("button", { onclick: async () => { try { const r = await api("/export/excel", { method: "POST" }); msg.replaceChildren(h("div", { class: "ok" }, "Export erstellt: ", h("a", { href: r.download }, r.datei))); } catch (e) { meldung(msg, e.message); } } }, "Excel exportieren"),
        imp,
        h("button", { class: "sek", onclick: async () => {
          if (!imp.files[0]) return meldung(msg, "Bitte zuerst eine .xlsx wählen");
          const fd = new FormData(); fd.append("datei", imp.files[0]);
          try { const r = await api("/import/excel", { method: "POST", body: fd });
            msg.replaceChildren(h("div", { class: "ok" }, `Import: ${r.neu} neu, ${r.uebersprungen} bekannt, ${r.geaendert} geändert`)); viewUebersicht(); }
          catch (e) { meldung(msg, e.message); } } }, "Importieren")),
      msg);
  } catch (e) { if (e.message !== "Anmeldung erforderlich") meldung(box, e.message); }
}

// ---------------------------------------------------------------- Buchungen
const KAT = ["Miete", "Stellplatz", "Küche", "Nebenkosten-VZ", "Hausgeld", "Erhaltungsrücklage", "Zinsen", "Tilgung", "Kaufpreis", "Erwerbsnebenkosten", "Vermietungskosten", "Darlehensrückfluss", "Reparatur", "Versicherung", "Sonstiges"];
const STEUER = ["keine", "AfA Wohnung", "AfA Küche", "Finanzierung", "Sofort"];

async function viewBuchungen() {
  const box = h("div"); rahmen("buchungen", box);
  const q = hashQuery();
  try {
    const u = await api("/uebersicht"); state.jahre = u.jahre;
    const jahr = q.get("jahr") || String(state.jahr || u.jahr);
    const kat = q.get("kategorie") || "", st = q.get("steuerart") || "", aus = q.get("aus") === "1";
    const go = (p) => { const n = new URLSearchParams({ jahr, kategorie: kat, steuerart: st, aus: aus ? "1" : "", ...p }); for (const [k, v] of [...n]) if (!v) n.delete(k); location.hash = "#/buchungen?" + n; };
    const opt = (arr, cur, leer) => [h("option", { value: "" }, leer), ...arr.map((x) => h("option", { value: x, selected: String(x) === cur }, x))];
    const z = await api(`/zahlungen?jahr=${jahr}${kat ? "&kategorie=" + encodeURIComponent(kat) : ""}${st ? "&steuerart=" + encodeURIComponent(st) : ""}${aus ? "&ausgeblendet=true" : ""}`);
    const w = await api("/auswertung/" + jahr);
    const form = neueBuchungForm(() => viewBuchungen());
    box.replaceChildren(
      h("div", { class: "row" },
        h("select", { onchange: (e) => { state.jahr = +e.target.value; go({ jahr: e.target.value }); } }, (u.jahre.length ? u.jahre : [jahr]).map((j) => h("option", { value: j, selected: String(j) === jahr }, j))),
        h("select", { onchange: (e) => go({ kategorie: e.target.value }) }, opt(KAT, kat, "alle Kategorien")),
        h("select", { onchange: (e) => go({ steuerart: e.target.value }) }, opt(STEUER.slice(1), st, "alle Steuerarten")),
        h("label", {}, h("input", { type: "checkbox", checked: aus, onchange: (e) => go({ aus: e.target.checked ? "1" : "" }) }), " ausgeblendete")),
      h("div", { class: "cards" }, karte("bezahlt", w.anzeige.bezahlt), karte("offen", w.anzeige.offen, w.offen_cent > 0), karte("gesamt", w.anzeige.gesamt)),
      h("details", {}, h("summary", {}, "Neue Buchung"), form),
      h("div", { class: "liste" }, z.length ? z.map(buchungZeile) : h("p", { class: "muted pad" }, "Keine Buchungen.")));
  } catch (e) { if (e.message !== "Anmeldung erforderlich") meldung(box, e.message); }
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

function neueBuchungForm(fertig) {
  const f = (name, label, el) => h("label", {}, label, el);
  const verw = h("input", { name: "verwendung", required: true });
  const betrag = h("input", { name: "betrag", inputmode: "decimal", placeholder: "1.234,56", required: true });
  const richtung = h("select", { name: "richtung" }, ["Ausgabe", "Einnahme"].map((x) => h("option", {}, x)));
  const datum = h("input", { name: "datum_zahlung", type: "date" });
  const kat = h("select", { name: "kategorie" }, KAT.slice().reverse().map((x) => h("option", { selected: x === "Sonstiges" }, x)).reverse());
  const st = h("select", { name: "steuerart" }, STEUER.map((x) => h("option", {}, x)));
  const emp = h("input", { name: "empfaenger" }), quelle = h("input", { name: "quelle" }), notiz = h("input", { name: "notiz" });
  const msg = h("div", { class: "voll" });
  return h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    const body = {};
    for (const el of [verw, betrag, richtung, datum, kat, st, emp, quelle, notiz]) if (el.value) body[el.name] = el.value;
    try { const r = await api("/zahlungen", { json: body }); location.hash = "#/buchung/" + r.id; fertig && fertig(); }
    catch (err) { meldung(msg, err.message); }
  } }, f("", "Verwendung", verw), f("", "Betrag (€)", betrag), f("", "Richtung", richtung), f("", "Zahlungsdatum", datum),
    f("", "Kategorie", kat), f("", "Steuerart", st), f("", "Empfänger", emp), f("", "Quelle", quelle), f("", "Notiz", notiz),
    h("div", { class: "voll" }, h("button", { type: "submit" }, "Buchen")), msg);
}

async function viewBuchung(id) {
  const box = h("div"); rahmen("buchungen", box);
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
      h("a", { href: "#/buchungen" }, "← Zahlen"), h("h2", {}, z.verwendung),
      h("dl", { class: "kv" }, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
      z.zuordnungen.length ? h("p", { class: "muted" }, "Zugeordnet: " + z.zuordnungen.map((x) => `${x.periode} ${x.art}`).join(", ")) : null,
      vorschl,
      z.richtung === "Ausgabe" && z.steuerjahr && z.datum_zahlung && /-(12-(2[2-9]|3[01])|01-(0[1-9]|10))$/.test(z.datum_zahlung)
        ? steuerjahrWahl({ id: z.id, steuerjahr_hinweis: { hinweis: "Zahlung im 10-Tage-Fenster um den Jahreswechsel (§ 11 Abs. 2 EStG) – Steuerjahr bewusst wählen.", standard: +z.datum_zahlung.slice(0, 4), alternative: z.datum_zahlung.slice(5, 7) === "12" ? +z.datum_zahlung.slice(0, 4) + 1 : +z.datum_zahlung.slice(0, 4) - 1 } }) : null,
      h("div", { class: "row" },
        z.status === "aktiv" ? [!z.storno_von_id && !z.storniert_durch_id ? aktion("storno", "Stornieren", true, "gefahr") : null,
          !z.storno_von_id && !z.storniert_durch_id ? aktion("ausblenden", "Ausblenden") : null] : aktion("wiederherstellen", "Wiederherstellen", false)),
      msg,
      h("h2", {}, "Verlauf"),
      h("div", { class: "liste" }, z.verlauf.map((v) => h("div", { class: "item" }, h("div", { class: "t" }, v.aktion), h("div", { class: "s" }, [v.zeit, v.wer, v.grund].filter(Boolean).join(" · "))))));
  } catch (e) { if (e.message !== "Anmeldung erforderlich") meldung(box, e.message); }
}

// ---------------------------------------------------------------- Dokumente
async function viewDokumente() {
  const box = h("div"); rahmen("dokumente", box);
  try {
    const verstecktAnzeigen = hashQuery().get("ausgeblendet") === "1";
    const filter = verstecktAnzeigen ? "?ausgeblendet=true" : "";
    const [liste, kats] = await Promise.all([api("/dokumente" + filter), api("/dokumente/kategorien")]);
    const msg = h("div");
    const datei = h("input", { type: "file", name: "datei", accept: ".pdf,.jpg,.jpeg,.png,.webp,.xlsx", required: true });
    const titel = h("input", { name: "titel", placeholder: "Titel (optional)" });
    const kat = h("select", { name: "kategorie" }, kats.map((k) => h("option", { selected: k === "Sonstiges" }, k)));
    const datum = h("input", { name: "datum", type: "date" });
    const form = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      const fd = new FormData(); fd.append("datei", datei.files[0]); fd.append("titel", titel.value); fd.append("kategorie", kat.value); fd.append("datum", datum.value);
      try { const r = await api("/dokumente", { method: "POST", body: fd }); if (r.duplikat) meldung(msg, "Diese Datei ist schon vorhanden: " + r.titel, "ok"); else viewDokumente(); }
      catch (err) { meldung(msg, err.message); } } },
      h("label", { class: "voll" }, "Datei (PDF, JPG, PNG, WebP, xlsx; max. 25 MB)", datei), h("label", {}, "Titel", titel), h("label", {}, "Kategorie", kat), h("label", {}, "Datum", datum),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Hochladen")), msg);
    const zeile = (d) => {
      const hidden = !!d.ausgeblendet;
      const apiQuery = hidden ? "?ausgeblendet=true" : "";
      const hashQueryHidden = hidden ? "?ausgeblendet=1" : "";
      const umschalten = hidden ? h("button", { class: "sek", onclick: async () => {
        try { await api(`/dokumente/${d.id}/einblenden`, { method: "POST" }); viewDokumente(); } catch (e) { meldung(msg, e.message); }
      } }, "einblenden") : h("button", { class: "sek", onclick: async () => {
        const grund = (prompt("Ausblenden — Grund:") || "").trim(); if (!grund) return;
        try { await api(`/dokumente/${d.id}/ausblenden`, { json: { grund } }); viewDokumente(); } catch (e) { meldung(msg, e.message); }
      } }, "ausblenden");
      return h("div", { class: "item" + (hidden ? " aus" : "") },
        h("div", { class: "t" }, d.titel), h("div", { class: "s" }, [h("span", { class: "tag" }, d.kategorie), hidden ? h("span", { class: "tag rot" }, "ausgeblendet") : null, [d.datum, d.dateiname].filter(Boolean).join(" · ")]),
        h("div", { class: "b" }, h("a", { class: "btn sek", href: `/api/dokumente/${d.id}/download${apiQuery}` }, "öffnen"), " ", h("a", { class: "btn sek", href: `#/dokument/${d.id}${hashQueryHidden}` }, "Fakten"), " ",
          umschalten, " ", h("button", { class: "gefahr", onclick: async () => {
            if (!confirm("Dokument und Fakten dauerhaft löschen? Die Datei wird entfernt, wenn sie nicht anderweitig verwendet wird.")) return;
            const grund = (prompt("Löschen — Grund:") || "").trim(); if (!grund) return;
            try { await api(`/dokumente/${d.id}`, { method: "DELETE", json: { grund } }); viewDokumente(); } catch (e) { meldung(msg, e.message); }
          } }, "echt löschen")));
    };
    box.replaceChildren(h("h2", {}, "Dokumente"),
      h("label", { class: "row" }, h("input", { type: "checkbox", checked: verstecktAnzeigen, onchange: (e) => { location.hash = "#/dokumente" + (e.target.checked ? "?ausgeblendet=1" : ""); } }), " ausgeblendete anzeigen"),
      h("details", {}, h("summary", {}, "Hochladen"), form), msg,
      h("div", { class: "liste" }, liste.length ? liste.map(zeile) : h("p", { class: "muted pad" }, "Noch keine Dokumente.")));
  } catch (e) { if (e.message !== "Anmeldung erforderlich") meldung(box, e.message); }
}

// ---------------------------------------------------------------- Suche
async function viewSuche() {
  const box = h("div"); rahmen("suche", box);
  const q = hashQuery().get("q") || "";
  if (!q.trim()) return box.replaceChildren(h("p", { class: "muted" }, "Suchbegriff oben eingeben."));
  try {
    const r = await api("/suche?q=" + encodeURIComponent(q));
    box.replaceChildren(h("h2", {}, `Treffer für „${q}“ (${r.length})`), h("div", { class: "liste" }, r.length ? r.map((x) =>
      h("a", { class: "item", href: x.typ === "zahlung" ? "#/buchung/" + x.id : x.typ === "vorgang" ? "#/vorgang/" + x.id : x.typ === "eintrag" ? "#/vorgang/" + x.vorgang_id : "#/dokumente" }, h("div", { class: "t" }, x.titel),
        h("div", { class: "s" }, [h("span", { class: "tag" }, ({ zahlung: "Buchung", vorgang: "Vorgang", eintrag: "Eintrag" })[x.typ] || "Dokument"), x.auszug.replace(/[\[\]]/g, "")]))) : h("p", { class: "muted pad" }, "Nichts gefunden.")));
  } catch (e) { if (e.message !== "Anmeldung erforderlich") meldung(box, e.message); }
}

// ---------------------------------------------------------------- Start
function route() {
  const [seite, id] = hashPath();
  if (seite === "vorgaenge") return viewVorgaenge();
  if (seite === "vorgang" && id) return viewVorgang(+id);
  if (seite === "erfassen") return viewErfassen();
  if (seite === "eingang") return viewEingang();
  if (seite === "mehr") return viewMehr();
  if (seite === "mietverhaeltnis" && id) return viewMietverhaeltnis(+id);
  if (seite === "buchungen") return viewBuchungen();
  if (seite === "buchung" && id) return viewBuchung(+id);
  if (seite === "dokumente") return viewDokumente();
  if (seite === "dokument" && id) return viewDokument(+id);
  if (seite === "admin") return viewAdmin();
  if (seite === "suche") return viewSuche();
  return viewUebersicht();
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
