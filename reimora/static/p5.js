"use strict";
// Reimora P5 — Chronik (Ereignisse + Tickets), Zählerstände, Zähler, Verträge. Reine Anzeige/Eingabe; Regeln liegen im Backend.
// Ereignisse sind Dokumentation (kein Ticket): Mietverhältnis → Einzug, Jahresabrechnung, Auszug, Sonstiges; Objekt → Jahresversammlung.
const EREIGNIS_ARTEN = ["Einzug", "Jahresabrechnung", "Auszug", "Sonstiges"];
// A-106 (0.11.0): Vertragsart, Zähler-Einheit und Rücklagenart sind pflegbare Wertelisten (alphabetisch)
const vertragArten = () => (state.wertelisten?.vertrag_art || []).map((x) => x.text);
const einheiten = () => (state.wertelisten?.zaehler_einheit || []).map((x) => x.text);
const ruecklageArten = () => (state.wertelisten?.ruecklage_art || []).map((x) => x.text);
const zahl = (x) => Number(x).toLocaleString("de-DE", { maximumFractionDigits: 3 });

// „1.234,56“, „-12,5“, „+7“ → ganze Cent (negativ erlaubt); leer → null
function eurCent(s, feld) {
  s = String(s || "").replace(/[\s€]/g, "");
  if (!s) return null;
  if (s.includes(",")) s = s.replace(/\./g, "").replace(",", ".");
  const m = /^([+\-−]?)(\d+)(?:\.(\d{1,2}))?$/.exec(s);
  if (!m) throw new Error(`${feld}: Betrag erwartet (z. B. 123,45)`);
  const c = parseInt(m[2], 10) * 100 + parseInt((m[3] || "").padEnd(2, "0") || "0", 10);
  return m[1] === "-" || m[1] === "−" ? -c : c;
}
const ganz = (s) => { s = String(s || "").trim(); return s === "" ? null : parseInt(s, 10); };
const verweisLink = (v) => !v ? null : /^https?:\/\//i.test(v) ? h("a", { href: v, target: "_blank", rel: "noopener" }, "Link") : h("span", {}, "Ordner: " + v);

// Löschen mit Schranke (0.7.0): Vorschau → Bestätigung mit Kaskadenliste → Grund (Pflicht) → DELETE
const LOESCH_PFAD = {
  kontakt: "/kontakte/", objekt: "/objekte/", mietverhaeltnis: "/mietverhaeltnisse/", mietanpassung: "/mietanpassungen/",
  sollstellung: "/sollstellungen/", vorgang: "/vorgaenge/", eintrag: "/eintraege/", zahlung: "/zahlungen/",
  zaehler: "/zaehler/", zaehlerstand: "/zaehlerstaende/", vertrag: "/vertraege/", ereignis: "/ereignisse/", ruecklage_bewegung: "/ruecklage/",
  weg: "/wege/", weg_einheit: "/wege/einheiten/",
};
async function loesche(tabelle, id, was, nachher, msg) {
  try {
    const v = await api(`/loeschen/${tabelle}/${id}`);
    const k = (v.kaskade || []).filter((x) => x.anzahl > 0)
      .map((x) => `${x.anzahl} ${x.anzahl === 1 ? x.label : (x.label_plural || x.label)}`);
    const b = await bestaetigen(`${was} endgültig löschen?`, { text: (k.length ? `Mitgelöscht: ${k.join(", ")}. ` : "") + "Nicht wiederherstellbar; der alte Stand bleibt im Änderungsverlauf.", grund: true, ok: "Endgültig löschen", gefahr: true });
    if (!b) return;
    const grund = b.grund;
    await api(LOESCH_PFAD[tabelle] + id, { method: "DELETE", json: { grund } });
    if (tabelle === "objekt" || tabelle === "mietverhaeltnis") objektLabelPromise = null;
    nachher();
  } catch (e) { meldung(msg, e.message); }
}

function springeZuEintrag() {
  const q = hashQuery();
  for (const k of ["ereignis", "vertrag"]) {
    const id = q.get(k);
    const el = id && document.getElementById(`${k}-${id}`);
    if (el) { el.classList.add("fokus"); el.scrollIntoView({ block: "center" }); }
  }
}

// ---------------------------------------------------------------- Chronik
function ereignisZeile(e, neuladen, msg, ctx) {
  const teile = [fmtD(e.datum)];
  if (e.art === "Jahresabrechnung") {
    teile.push("Jahr " + e.jahr);
    if (e.betrag_cent !== null && e.betrag_cent !== undefined) teile.push(e.betrag_cent < 0 ? "Guthaben " + euro(-e.betrag_cent) : "Nachzahlung " + euro(e.betrag_cent));
  }
  if (e.kaution_cent !== null && e.kaution_cent !== undefined) teile.push(`Kaution ${e.art === "Einzug" ? "erhalten" : "zurückgezahlt"}${e.kaution_datum ? " am " + fmtD(e.kaution_datum) : ""}: ${euro(e.kaution_cent)}`);
  else if (e.kaution_datum) teile.push("Kaution am " + fmtD(e.kaution_datum));
  const zeile2 = [h("span", {}, teile.join(" · "))];
  if (e.mietanpassung_id) zeile2.push(" ", h("span", { class: "tag blau" }, "Miete angepasst"));
  if (e.zahlung_id) zeile2.push(" ", h("a", { href: "#/buchung/" + e.zahlung_id }, "Buchung"));
  if (e.verweis) zeile2.push(" · ", verweisLink(e.verweis));
  const el = h("div", { class: "item", id: "ereignis-" + e.id },
    h("div", { class: "t" }, [h("span", { class: "tag" }, e.art), e.titel || ""]),
    h("div", { class: "s" }, zeile2, e.notiz ? h("div", {}, e.notiz) : null),
    h("div", { class: "b" },
      h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(ereignisFormular(ctx, e, neuladen)) }, "ändern"), " ",
      h("button", { class: "sek", type: "button", onclick: () => loesche("ereignis", e.id, "Ereignis", neuladen, msg) }, "löschen")));
  return el;
}

function chronikListe(ereignisse, tickets, neuladen, msg, ctx) {
  const eintraege = [...ereignisse.map((e) => ({ datum: e.datum, rang: 1, id: e.id, e })), ...tickets.map((t) => ({ datum: t.datum, rang: 0, id: t.id, t }))]
    .sort((a, b) => b.datum.localeCompare(a.datum) || b.rang - a.rang || b.id - a.id);
  if (!eintraege.length) return h("p", { class: "muted" }, "Noch keine Einträge.");
  return h("div", { class: "liste" }, eintraege.map((x) => x.e ? ereignisZeile(x.e, neuladen, msg, ctx)
    : h("a", { class: "item", href: "#/ticket/" + x.t.id },
      h("div", { class: "t" }, [h("span", { class: "tag gelb" }, "Ticket"), h("span", { class: "muted" }, x.t.nummer + " "), x.t.titel]),
      h("div", { class: "s" }, [fmtD(x.t.datum), " · ", h("span", { class: "tag" }, x.t.status), x.t.frist ? ` Frist ${fmtD(x.t.frist)}` : null]))));
}

// Formular zum Anlegen (e = null) oder Ändern. ctx: { mv } (Mietverhältnis-Detail) oder { objekt_id }.
function ereignisFormular(ctx, e, fertig) {
  const neu = !e, objekt = !ctx.mv;
  const art = h("select", { disabled: !neu }, opts(objekt ? ["Jahresversammlung"] : EREIGNIS_ARTEN, e ? e.art : (objekt ? "Jahresversammlung" : "Einzug")));
  const datum = h("input", { type: "date", required: true, value: e ? e.datum : lokalHeute() });
  const titel = h("input", { value: e?.titel || "" }), notiz = h("textarea", { rows: 3 }, e?.notiz || ""), verweis = h("input", { placeholder: "Drive-Link oder Ordnername", value: e?.verweis || "" });
  const jahr = h("input", { type: "number", min: 1990, max: 2100, value: e?.jahr ?? (new Date().getFullYear() - 1) });
  const betrag = h("input", { inputmode: "decimal", placeholder: "+ Nachzahlung / − Guthaben", value: e && e.betrag_cent !== null && e.betrag_cent !== undefined ? cents(e.betrag_cent) : "" });
  const kdatum = h("input", { type: "date", value: e?.kaution_datum || "" });
  const kbetrag = h("input", { inputmode: "decimal", value: e && e.kaution_cent !== null && e.kaution_cent !== undefined ? cents(e.kaution_cent) : "" });
  const zid = h("input", { type: "number", min: 1, placeholder: "optional", value: e?.zahlung_id ?? "" });
  const grund = h("input", { placeholder: "optional: Grund der Änderung" });
  const msg = h("div");
  const ltitel = fld("Titel", titel), lkd = fld("", kdatum), lkb = fld("Kaution €", kbetrag);
  const felder = [
    [["Sonstiges", "Einzug", "Auszug", "Jahresabrechnung", "Jahresversammlung"], ltitel],
    [["Jahresabrechnung"], fld("Abrechnungsjahr", jahr)],
    [["Jahresabrechnung"], fld("Betrag € (+ Nachzahlung, − Guthaben)", betrag)],
    [["Einzug", "Auszug"], lkd], [["Einzug", "Auszug"], lkb],
    [["Jahresabrechnung", "Auszug"], fld("Buchung-ID (optional)", zid)],
  ];
  // Anpassung der Miete direkt am Ereignis (nur Jahresabrechnung, nur beim Anlegen)
  let anp = null;
  if (neu && ctx.mv) {
    const m = ctx.mv, j = m.miete_aktuell;
    const an = h("input", { type: "checkbox" }), ab = h("input", { type: "month" });
    const eingaben = [["grundmiete", "Grundmiete €", j.grundmiete_cent], ["stellplatz", "Stellplatz €", j.stellplatz_cent], ["kueche", "Küche €", j.kueche_cent], ["nebenkosten_vz", "Nebenkosten €", j.nebenkosten_vz_cent]]
      .map(([k, l, c]) => [k, l, c, h("input", { inputmode: "decimal", value: cents(c) })]);
    const agrund = h("input", { placeholder: "z. B. Anpassung Nebenkosten-Vorauszahlung" });
    const block = h("div", { class: "voll anpassung", hidden: true }, h("p", { class: "muted" }, "Die Miete gilt ab dem gewählten Monat. Es entsteht eine Mietanpassung, die Sollstellungen werden nachgezogen."),
      h("div", { class: "grid-innen" }, fld("gilt ab Monat", ab), ...eingaben.map(([, l, , el]) => fld(l, el)), fld("Grund", agrund, "voll")));
    an.addEventListener("change", () => { block.hidden = !an.checked; ab.required = an.checked; });
    anp = {
      zeile: h("label", { class: "voll check" }, an, `Miete ab Monat anpassen (aktuell: Grundmiete ${euro(j.grundmiete_cent)}, Nebenkosten ${euro(j.nebenkosten_vz_cent)})`),
      block,
      wert: () => {
        if (!an.checked) return undefined;
        const b = { ab_monat: ab.value, grund: agrund.value };
        for (const [k, , c, el] of eingaben) { const cc = eurCent(el.value, k); if (cc !== c) b[k] = cc === null ? "0" : cents(cc); }   // nur geänderte Beträge senden
        return b;
      },
    };
  }
  const zeige = () => {
    const a = art.value;
    for (const [arten, el] of felder) el.hidden = !arten.includes(a);
    lkd.firstChild.textContent = a === "Einzug" ? "Kaution erhalten am" : "Kaution zurückgezahlt am";
    ltitel.firstChild.textContent = a === "Sonstiges" ? "Titel (Pflicht)" : "Titel (optional)";
    titel.required = a === "Sonstiges";
    if (anp) { anp.zeile.hidden = a !== "Jahresabrechnung"; anp.block.hidden = anp.zeile.hidden || !anp.zeile.querySelector("input").checked; }
  };
  art.addEventListener("change", zeige);
  const form = h("form", { class: "grid ereignis-form", onsubmit: async (ev) => {
    ev.preventDefault();
    try {
      const a = art.value;
      const body = { datum: datum.value, titel: titel.value, notiz: notiz.value, verweis: verweis.value };
      if (a === "Jahresabrechnung") { body.jahr = ganz(jahr.value); body.betrag_cent = eurCent(betrag.value, "Betrag"); }
      if (a === "Einzug" || a === "Auszug") { body.kaution_datum = kdatum.value; body.kaution_cent = eurCent(kbetrag.value, "Kaution"); }
      if (a === "Jahresabrechnung" || a === "Auszug") body.zahlung_id = ganz(zid.value);
      let r;
      if (neu) {
        body.art = a; if (objekt) body.objekt_id = ctx.objekt_id; else body.mietverhaeltnis_id = ctx.mv.id;
        const ap = anp && a === "Jahresabrechnung" ? anp.wert() : undefined;
        if (ap) body.anpassung = ap;
        r = await api("/ereignisse", { json: body });
      } else { body.grund = grund.value; r = await api("/ereignisse/" + e.id, { method: "PUT", json: body }); }
      if (r.sollstellungen_fehler) await bestaetigen("Gespeichert, Sollstellungen offen", { hinweis: true, ok: "Verstanden", text: "Ereignis und Mietanpassung sind gespeichert, aber die Sollstellungen konnten nicht nachgezogen werden: " + r.sollstellungen_fehler + " — Bitte unter Admin/MCP „Sollstellungen erzeugen“ wiederholen." });
      fertig();
    } catch (err) { meldung(msg, err.message); }
  } }, fld("Art", art), fld("Datum", datum), ...felder.map(([, el]) => el), fld("Link zum Dokument", verweis, "voll"), fld("Notiz", notiz, "voll"),
    anp ? [anp.zeile, anp.block] : null, neu ? null : fld("Grund (Änderungsverlauf)", grund, "voll"));
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, neu ? "Ereignis speichern" : "Speichern"), " ",
    abbrechenKnopf(form, formSchnappschuss(form),
      neu ? () => form.closest("details")?.removeAttribute("open") : fertig)), msg);   // W3: Rückfrage nur bei Änderung
  zeige();
  return form;
}

function chronikBlock(ereignisse, tickets, ctx, neuladen, neuesTicketLink) {
  const msg = h("div");
  return h("div", {}, h("h2", {}, "Chronik"),
    h("details", { class: "aktion" }, h("summary", {}, h("span", {}, "Ereignis erfassen")), ereignisFormular(ctx, null, neuladen)), msg,
    chronikListe(ereignisse, tickets, neuladen, msg, ctx),
    h("p", {}, h("a", { href: neuesTicketLink, class: "text-action" }, "Ticket erfassen")));
}

// ---------------------------------------------------------------- Zählerstände (am Mietverhältnis)
function zaehlerstandBlock(m, zaehlerListe, neuladen) {
  const msg = h("div");
  const kopf = h("h2", {}, "Zählerstände");
  if (!zaehlerListe.length) return h("div", {}, kopf, h("p", { class: "muted" }, "Am Objekt ist noch kein Zähler angelegt — ", h("a", { href: "#/objekt/" + m.objekt_id }, "im Objekt unter „Zähler“ anlegen"), "."));
  const z = h("select", { required: true }, opts(zaehlerListe.map((x) => [x.id, `${x.bezeichnung}${x.nummer ? " · " + x.nummer : ""} (${x.einheit})`])));
  const datum = h("input", { type: "date", required: true, value: lokalHeute() }), wert = h("input", { inputmode: "decimal", required: true }), notiz = h("input", { placeholder: "z. B. abgelesen von …" });
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try { await api("/zaehlerstaende", { json: { zaehler_id: +z.value, mietverhaeltnis_id: m.id, datum: datum.value, wert: wert.value, notiz: notiz.value } }); neuladen(); } catch (err) { meldung(msg, err.message); }
  } }, fld("Zähler", z), fld("Datum", datum), fld("Stand", wert), fld("Notiz", notiz, "voll"));
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Zählerstand speichern"), " ",
    abbrechenKnopf(form, formSchnappschuss(form), () => form.closest("details")?.removeAttribute("open"))));   // W3
  const zeile = (s) => {
    const el = h("div", { class: "item" }, h("div", { class: "t" }, `${s.zaehler}${s.nummer ? " · " + s.nummer : ""}: ${zahl(s.wert)} ${s.einheit}`),
      h("div", { class: "s" }, [fmtD(s.datum), s.verbrauch !== null && s.verbrauch !== undefined ? ` · Verbrauch ${zahl(s.verbrauch)} ${s.einheit}` : "", s.notiz ? " · " + s.notiz : ""]),
      h("div", { class: "b" }, h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(standBearbeiten(s, neuladen)) }, "ändern"), " ",
        h("button", { class: "sek", type: "button", onclick: () => loesche("zaehlerstand", s.id, "Zählerstand", neuladen, msg) }, "löschen")));
    return el;
  };
  return h("div", {}, kopf, h("details", { class: "aktion" }, h("summary", {}, h("span", {}, "Zählerstand erfassen")), form), msg,
    m.zaehlerstaende.length ? h("div", { class: "liste" }, m.zaehlerstaende.map(zeile)) : h("p", { class: "muted" }, "Noch keine Zählerstände."),
    h("p", { class: "muted" }, "Der Verbrauch ist nur die Differenz zum vorherigen Stand desselben Zählers."));
}

function standBearbeiten(s, neuladen) {
  const msg = h("div"), datum = h("input", { type: "date", required: true, value: s.datum }), wert = h("input", { inputmode: "decimal", required: true, value: String(s.wert).replace(".", ",") });
  const notiz = h("input", { value: s.notiz || "" }), grund = h("input", { placeholder: "optional: Grund der Änderung" });
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try { await api("/zaehlerstaende/" + s.id, { method: "PUT", json: { datum: datum.value, wert: wert.value, notiz: notiz.value, grund: grund.value } }); neuladen(); } catch (err) { meldung(msg, err.message); }
  } }, h("div", { class: "voll" }, h("strong", {}, `${s.zaehler} ändern`)), fld("Datum", datum), fld("Stand", wert), fld("Notiz", notiz, "voll"), fld("Grund (Änderungsverlauf)", grund, "voll"));
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
    abbrechenKnopf(form, formSchnappschuss(form), neuladen)), msg);   // W3: Rückfrage nur bei Änderung
  return form;
}

// ---------------------------------------------------------------- Zähler (am Objekt)
function zaehlerFelder(z) {
  z = z || {};
  const b = h("input", { required: true, placeholder: "z. B. Strom Wohnung", value: z.bezeichnung || "" });
  const nr = h("input", { placeholder: "z. B. 1 DZG00 6155 5073", value: z.nummer || "" });
  const e = h("select", {}, opts(einheiten(), z.einheit || "kWh")), n = h("input", { value: z.notiz || "" });
  return { werte: () => ({ bezeichnung: b.value, nummer: nr.value, einheit: e.value, notiz: n.value }),
    felder: [fld("Bezeichnung", b), fld("Zählernummer", nr), fld("Einheit", e), fld("Notiz", n, "voll")] };
}

function zaehlerBlock(o, neuladen) {
  const msg = h("div"), f = zaehlerFelder();
  // Optional: erster Zählerstand mit Datum in derselben Transaktion (KONZEPT Fixpaket 23.12.2026)
  const mvs = o.mietverhaeltnisse || [];
  const mv = h("select", {}, opts(mvs.map((m) => [m.id, `${m.mieter || "(ohne Mieter)"} · ab ${fmtD(m.beginn)}${m.ende ? " bis " + fmtD(m.ende) : ""}`]), "", "– keiner –"));
  const sdatum = h("input", { type: "date", value: lokalHeute() }), swert = h("input", { inputmode: "decimal", placeholder: "z. B. 1500,25" }), snotiz = h("input", { placeholder: "optional, z. B. abgelesen von …" });
  const standBlock = mvs.length ? h("details", { class: "voll" }, h("summary", {}, "Erster Zählerstand (optional)"),
    h("div", { class: "grid-innen" }, fld("Mietverhältnis", mv), fld("Datum", sdatum), fld("Stand", swert), fld("Notiz", snotiz, "voll"))) : null;
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try {
      const body = { ...f.werte(), objekt_id: o.id };
      if (mv.value) { body.mietverhaeltnis_id = +mv.value; body.datum = sdatum.value; body.wert = swert.value; body.stand_notiz = snotiz.value; }
      await api("/zaehler", { json: body }); neuladen();
    } catch (err) { meldung(msg, err.message); }
  } }, ...f.felder, standBlock);
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Zähler anlegen"), " ",
    abbrechenKnopf(form, formSchnappschuss(form), () => form.closest("details")?.removeAttribute("open"))));   // W3
  const zeile = (z) => {
    const el = h("div", { class: "item" }, h("div", { class: "t" }, `${z.bezeichnung}${z.nummer ? " · " + z.nummer : ""} (${z.einheit})`), h("div", { class: "s" }, [z.staende ? `${z.staende} Zählerstand/-stände` : "keine Stände", z.notiz ? " · " + z.notiz : ""]),
      h("div", { class: "b" }, h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(zaehlerBearbeiten(z, neuladen)) }, "ändern"), " ",
        h("button", { class: "sek", type: "button", onclick: () => loesche("zaehler", z.id, "Zähler", neuladen, msg) }, "löschen")));
    return el;
  };
  return h("div", {}, h("h2", {}, "Zähler"), h("details", { class: "aktion" }, h("summary", {}, h("span", {}, "Zähler anlegen")), form), msg,
    o.zaehler.length ? h("div", { class: "liste" }, o.zaehler.map(zeile)) : h("p", { class: "muted" }, "Keine Zähler. Die Zählerstände werden im jeweiligen Mietverhältnis erfasst."));
}

function zaehlerBearbeiten(z, neuladen) {
  const msg = h("div"), f = zaehlerFelder(z), grund = h("input", { placeholder: "optional: Grund der Änderung" });
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try { await api("/zaehler/" + z.id, { method: "PUT", json: { ...f.werte(), grund: grund.value } }); neuladen(); } catch (err) { meldung(msg, err.message); }
  } }, ...f.felder, fld("Grund (Änderungsverlauf)", grund, "voll"));
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
    abbrechenKnopf(form, formSchnappschuss(form), neuladen)), msg);   // W3: Rückfrage nur bei Änderung
  return form;
}

// ---------------------------------------------------------------- Verträge (am Objekt)
function vertragFelder(v, kontakte) {
  v = v || {};
  const art = h("select", {}, opts(vertragArten(), v.art || "Versicherung")), bez = h("input", { required: true, value: v.bezeichnung || "" });
  const partner = h("select", {}, opts(kontakte.map((k) => [k.id, k.name]), v.partner_kontakt_id ?? "", "– kein Partner –"));
  const beginn = h("input", { type: "date", value: v.beginn || "" }), ende = h("input", { type: "date", value: v.ende || "" });
  const frist = h("input", { placeholder: "z. B. 3 Monate zum Jahresende", value: v.kuendigungsfrist || "" }), verweis = h("input", { placeholder: "Drive-Link oder Ordnername", value: v.verweis || "" }), notiz = h("textarea", { rows: 3 }, v.notiz || "");
  return { werte: () => ({ art: art.value, bezeichnung: bez.value, partner_kontakt_id: partner.value ? +partner.value : null, beginn: beginn.value, ende: ende.value, kuendigungsfrist: frist.value, verweis: verweis.value, notiz: notiz.value }),
    felder: [fld("Art", art), fld("Bezeichnung", bez), fld("Partner (Kontakt)", partner), fld("Beginn", beginn), fld("Ende", ende), fld("Kündigungsfrist", frist), fld("Link zum Vertrag", verweis, "voll"), fld("Notiz", notiz, "voll")] };
}

function vertragBlock(o, kontakte, neuladen) {
  const msg = h("div"), f = vertragFelder(null, kontakte);
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try { await api("/vertraege", { json: { ...f.werte(), objekt_id: o.id } }); neuladen(); } catch (err) { meldung(msg, err.message); }
  } }, ...f.felder);
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Vertrag speichern"), " ",
    abbrechenKnopf(form, formSchnappschuss(form), () => form.closest("details")?.removeAttribute("open"))));   // W3
  const zeile = (v) => {
    const el = h("div", { class: "item", id: "vertrag-" + v.id }, h("div", { class: "t" }, [h("span", { class: "tag" }, v.art), v.bezeichnung]),
      h("div", { class: "s" }, [[v.partner, v.beginn || v.ende ? `${fmtD(v.beginn) || "?"} – ${fmtD(v.ende) || "offen"}` : null, v.kuendigungsfrist && "Kündigung: " + v.kuendigungsfrist].filter(Boolean).join(" · "),
        v.verweis ? [" · ", verweisLink(v.verweis)] : null, v.notiz ? h("div", {}, v.notiz) : null]),
      h("div", { class: "b" }, h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(vertragBearbeiten(v, kontakte, neuladen)) }, "ändern"), " ",
        h("button", { class: "sek", type: "button", onclick: () => loesche("vertrag", v.id, "Vertrag", neuladen, msg) }, "löschen")));
    return el;
  };
  return h("div", {}, h("h2", {}, "Verträge"), h("details", { class: "aktion" }, h("summary", {}, h("span", {}, "Vertrag erfassen")), form), msg,
    o.vertraege.length ? h("div", { class: "liste" }, o.vertraege.map(zeile)) : h("p", { class: "muted" }, "Keine Verträge. Die Liste hält nur fest, welche Verträge bestehen (ohne Erinnerung, ohne Beträge)."));
}

function vertragBearbeiten(v, kontakte, neuladen) {
  const msg = h("div"), f = vertragFelder(v, kontakte), grund = h("input", { placeholder: "optional: Grund der Änderung" });
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try { await api("/vertraege/" + v.id, { method: "PUT", json: { ...f.werte(), grund: grund.value } }); neuladen(); } catch (err) { meldung(msg, err.message); }
  } }, ...f.felder, fld("Grund (Änderungsverlauf)", grund, "voll"));
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
    abbrechenKnopf(form, formSchnappschuss(form), neuladen)), msg);   // W3: Rückfrage nur bei Änderung
  return form;
}

// ---------------------------------------------------------------- Erhaltungsrücklage (0.9.0): manuelle Bewegungen; der Bestand rechnet das Backend
// Zuführungen aus dem Hausgeld stehen schon in den Buchungen (Kategorie Erhaltungsrücklage) und kommen automatisch hinzu.
function ruecklageFormular(b, jahr, fertig) {
  const msg = h("div");
  const j = h("input", { type: "number", min: 1990, max: 2100, required: true, value: b ? b.jahr : jahr });
  const art = h("select", { required: true }, opts(ruecklageArten(), b ? b.art : "Anfangsbestand"));
  const betrag = h("input", { inputmode: "decimal", required: true, placeholder: "z. B. 100,00 oder -20,00", value: b ? cents(b.betrag_cent) : "" });
  const datum = h("input", { type: "date", value: b && b.datum ? b.datum : "" }), notiz = h("input", { placeholder: "optional", value: b && b.notiz ? b.notiz : "" });
  const grund = h("input", { placeholder: "Grund der Änderung", required: !!b });
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    try {
      const body = { jahr: ganz(j.value), art: art.value, betrag_cent: eurCent(betrag.value, "Betrag"), datum: datum.value, notiz: notiz.value };
      if (b) await api("/ruecklage/" + b.id, { method: "PUT", json: { ...body, grund: grund.value } });
      else await api("/ruecklage", { json: body });
      fertig();
    } catch (err) { meldung(msg, err.message); }
  } }, b ? h("div", { class: "voll" }, h("strong", {}, "Bewegung ändern")) : null,
    fld("Jahr", j), fld("Art", art), fld("Betrag € (+ Zugang, − Abgang)", betrag), fld("Datum (optional)", datum), fld("Notiz", notiz, "voll"),
    b ? fld("Grund (Änderungsverlauf)", grund, "voll") : null);
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, b ? "Speichern" : "Bewegung speichern"), " ",
    abbrechenKnopf(form, formSchnappschuss(form),
      b ? fertig : () => form.closest("details")?.removeAttribute("open"))), msg);   // W3: Rückfrage nur bei Änderung
  return form;
}

function ruecklageBlock(bewegungen, jahr, neuladen) {
  const msg = h("div");
  const zeile = (b) => {
    const el = h("div", { class: "item" }, h("div", { class: "t" }, `${b.art}: ${b.betrag} €`),
      h("div", { class: "s" }, [`Jahr ${b.jahr}`, b.datum ? fmtD(b.datum) : null, b.notiz].filter(Boolean).join(" · ")),
      h("div", { class: "b" }, h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(ruecklageFormular(b, jahr, neuladen)) }, "ändern"), " ",
        h("button", { class: "sek", type: "button", onclick: () => loesche("ruecklage_bewegung", b.id, `Rücklagen-Bewegung „${b.art} ${b.betrag} €“`, neuladen, msg) }, "löschen")));
    return el;
  };
  return h("div", {}, h("h2", {}, "Erhaltungsrücklage pflegen"),
    h("p", { class: "muted" }, "Hier stehen nur Bewegungen von Hand (Anfangsbestand, Zinsen, Entnahmen …). Die Zuführungen aus dem Hausgeld kommen automatisch aus den Buchungen der Kategorie Erhaltungsrücklage."),
    h("details", { class: "aktion" }, h("summary", {}, h("span", {}, "Bewegung erfassen")), ruecklageFormular(null, jahr, neuladen)), msg,
    bewegungen.length ? h("div", { class: "liste" }, bewegungen.map(zeile)) : h("p", { class: "muted" }, "Noch keine manuellen Bewegungen."));
}
