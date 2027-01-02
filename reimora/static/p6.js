"use strict";
// Reimora P6 (0.10.3, Block B) — Monatsvorgänge (Mieteingang, WEG-Zahlung) und der WEG-Eintrag.
// Reine Anzeige/Eingabe; Buchungen, Zuordnungen und Wirkungen macht das Backend in einer Transaktion.
const MONATSNAMEN = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const monatsName = (p) => MONATSNAMEN[+p.slice(5, 7) - 1] + " " + p.slice(0, 4);
const centEingabe = (cent) => (cent / 100).toFixed(2).replace(".", ",");

// 1.0.10 (A-231): Turnus-Position als Block im form.grid (Mieteingang, WEG-Zahlung, Kreditrate, Mieteingang-Maske).
// Ersetzt die .item-Zeilen: .item ist ein 2-Spalten-Raster (1fr auto) mit .b für ein Tag/Button — mehrere
// Eingabefelder darin quetschten die linke Spalte und liefen rechts aus dem Rand (Schriften überlagerten sich).
function turnusPosition({ haken, titel, info, felder, zusatz, akzeptiert, pgrund }) {
  const kopf = haken
    ? h("label", { class: "check turnus-titel" }, haken, h("span", {}, titel))
    : h("div", { class: "turnus-titel" }, h("span", {}, titel));
  return h("div", { class: "turnus-pos" }, kopf,
    h("div", { class: "turnus-info muted" }, info),
    h("div", { class: "turnus-felder" }, felder),
    zusatz || null,
    h("label", { class: "check turnus-akzeptiert" }, akzeptiert, " Differenz akzeptieren (Soll = gezahlt)"),
    fld("Grund (Pflicht bei Abweichung)", pgrund));
}

// Offene Monatsvorgänge als Pseudo-Zeilen für den Offen-Filter der Buchungsliste und die Kachel-Zähler
async function offeneMonatsvorgaenge() {
  const [miete, weg, darlehen] = await Promise.all([api("/mieteingang/offen"),
    api("/wege/offen").catch(() => []), api("/darlehen/offen").catch(() => [])]);
  const zeilen = [];
  for (const m of miete)
    zeilen.push({ art: "mieteingang", href: `#/mieteingang/${m.mietverhaeltnis_id}/${m.periode}`,
      titel: `Mieteingang ${m.mieter || ""}`.trim(), unter: monatsName(m.periode),   // 1.0.4 (A-219): Betrag nur in der Betragsspalte, nicht zusätzlich in der Kleinzeile
      betrag: euro(m.offen_cent), ueberfaellig: m.ueberfaellig, periode: m.periode });
  for (const w of weg)
    zeilen.push({ art: "weg", href: `#/wegzahlung/${w.weg_id}/${w.periode}`,
      titel: `WEG-Zahlung ${w.bezeichnung}`, unter: monatsName(w.periode),   // 1.0.4 (A-219): Betrag nur in der Betragsspalte
      betrag: euro(w.offen_cent), ueberfaellig: w.periode < lokalHeute().slice(0, 7), periode: w.periode });
  // 0.14.0 (dritter Turnus): Kreditraten; ueberfaellig kommt vom Server (faellig < heute), nicht aus einem Periodenvergleich
  for (const d of darlehen)
    zeilen.push({ art: "darlehen", href: `#/kreditrate/${d.darlehen_id}/${d.periode}`,
      titel: `Kreditrate ${d.bezeichnung}`, unter: monatsName(d.periode),   // 1.0.4 (A-219): Betrag nur in der Betragsspalte
      betrag: euro(d.offen_cent), ueberfaellig: d.ueberfaellig, periode: d.periode });
  return zeilen;
}

// 0.13.1 (L-33/Q-5): exakt das Buchungszeilen-Layout — Betrag fluchtet in der Betragsspalte,
// „Bestätigen“ rechts mit Icon (bleibt mobil sichtbar), Statusbegriff „Zu bestätigen“
function monatsvorgangZeile(x) {
  return h("article", { class: "booking-row" },
    h("a", { class: "booking-row-main", href: x.href },
      h("span", { class: "ic" }, icon("check")),
      h("span", { class: "booking-copy" }, h("strong", {}, x.titel), h("small", {}, x.unter),
        h("span", { class: "tag " + (x.ueberfaellig ? "rot" : "gelb") }, "Zu bestätigen")),   // Monatsvorgang = „Zu bestätigen“
      h("span", { class: "booking-amount" }, h("strong", {}, x.betrag), h("small", {}, "offen"))),   // x.betrag kommt mit „ €“ — 1.0.1: in der Betragsspalte der Hauptzeile (wie buchungZeile), sonst klebt der Betrag am Trenner und steht oben statt mittig
    h("a", { class: "again", href: x.href, "aria-label": `${x.titel} bestätigen` }, icon("check"), h("span", {}, "Bestätigen")));
}

// ---------------------------------------------------------------- Mieteingang bestätigen (B2, U-29)
async function viewMieteingangMonat(mvId, periode) {
  const box = h("div");
  rahmen("buchungen", box, "Mieteingang", null, null, "…", "");   // 0.13.0: Titel/Untertitel kommen unten
  await guard(box, async () => {
    const m = await api(`/mieteingang/${mvId}/${periode}`);
    const mvEintrag = await api("/mietverhaeltnisse").then((mvs) => mvs.find((x) => x.id === +mvId) || {}).catch(() => ({}));
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = `Mieteingang ${mvEintrag.mieter || ""} ${monatsName(periode)}`.replace(/\s+/g, " ").trim();
    if (unterEl) unterEl.textContent = mvEintrag.objekt || "";   // 0.13.0: Titel = Mieteingang {Mieter} {Monat}, Untertitel = Objekt
    const msg = h("div");
    const datum = h("input", { type: "date", required: true, value: lokalHeute() });
    const grund = h("input", { placeholder: "optional, z. B. Teilzahlung laut Konto" });
    const positionen = m.positionen.map((p) => {
      const haken = h("input", { type: "checkbox", checked: true });
      const gezahlt = h("input", { inputmode: "decimal", value: centEingabe(p.soll_cent) });
      const akzeptiert = h("input", { type: "checkbox" });
      const pgrund = h("input", { placeholder: "z. B. Mietminderung, Teilzahlung" });
      // 1.0.10 (A-231): Soll-Änderung im Formular entfällt — sie läuft über die Mietanpassung am Mietverhältnis;
      // hier wird nur die Turnuszahlung bestätigt (Soll = Vorgabe, niedrigerer Betrag + „Differenz akzeptieren").
      const zeile = turnusPosition({ haken, titel: `${p.art} — Soll ${euro(p.soll_cent)}${p.manuell ? " (geändert)" : ""}`,
        info: p.ist_cent ? `bereits zugeordnet: ${euro(p.ist_cent)} · Rest ${euro(p.rest_cent)}` : `fällig ${fmtD(p.faellig)}`,
        felder: fld("Gezahlt € (gesamt)", gezahlt), akzeptiert, pgrund });
      return { p, haken, gezahlt, akzeptiert, pgrund, zeile };
    });
    const form = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      const body = { mietverhaeltnis_id: m.mietverhaeltnis_id, periode: m.periode, datum: datum.value, grund: grund.value,
        positionen: positionen.map((x) => ({ sollstellung_id: x.p.id, haken: x.haken.checked, betrag: x.gezahlt.value,
          akzeptiert: x.akzeptiert.checked ? 1 : 0, grund: x.pgrund.value })) };
      try {
        const r = await api("/mieteingang/bestaetigen", { json: body });
        const offen = r.offen ? "Rest bleibt offen (Teilzahlung)." : "Monat vollständig bezahlt.";
        msg.replaceChildren(h("div", { class: "ok" }, `Mieteingang ${r.betrag} € gebucht — ${r.zuordnungen} Zuordnung(en). ${offen} `,
          h("a", { href: "#/buchung/" + r.id }, "Buchung ansehen")));
        box.replaceChildren(h("a", { href: "#/buchungen?status=offen" }, "← Buchungen"), msg);
      } catch (err) { meldung(msg, err.message); }
    } },
      fld("Zahlungseingang am", datum),
      h("div", { class: "voll turnus-liste" }, positionen.map((x) => x.zeile)),
      fld("Notiz / Grund (optional)", grund, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Mieteingang buchen"),
        " ", h("a", { class: "btn sek", href: "#/buchungen?status=offen" }, "Abbrechen")), msg);   // 0.13.1 (L-14): Abbrechen neutral; 1.0.10 (A-231): Kontext-Link zum Vertrag entfernt
    box.replaceChildren(h("a", { href: "#/buchungen?status=offen" }, "← Buchungen"),
      h("p", { class: "muted" }, `Haken weg = schuldet diese Position nicht (Soll wird mit Grund auf 0 gesetzt; nur bei unberührten Zeilen). „gezahlt“ ist der insgesamt gezahlte Betrag des Monats — gebucht wird der Rest. „Differenz akzeptieren“ setzt das Soll auf den gezahlten Betrag.`),
      form);
  });
}

// ---------------------------------------------------------------- WEG: Liste (unter Daten), Detail, Zahlung bestätigen (B4/B5)
const WEG_ARTEN = ["Jahresversammlung", "Verwalterwechsel", "Wirtschaftsplan", "Jahresabrechnung", "Sonderumlage", "Sonstiges"];

// 1.0.0 (WP7): Verwaltung-Select wie mvForm — Kontakte, „– kein Verwalter –“, „+ Neuer Kontakt …“ mit Namensfeld.
// werte() liefert verwaltung_kontakt_id ODER verwaltung_name (Backend legt den Kontakt per Name an, Rolle Verwalter).
// neuErlaubt=false: nur bestehende Kontakte (Ereignis-Formulare — dort legt das Backend keinen Kontakt an)
function verwaltungsFeld(kontakte, aktuell, neuErlaubt = true) {
  const sel = h("select", {}, opts(kontakte.map((k) => [k.id, `${k.name} (${k.rolle})`]), aktuell ?? "", "– kein Verwalter –"));
  let name = null, feld = null;
  if (neuErlaubt) {
    sel.append(h("option", { value: "neu" }, "+", " Neuer Kontakt …"));
    name = h("input", { placeholder: "Neuer Kontakt Name" });
    feld = fld("Neuer Kontakt Name", name);
    feld.hidden = true;   // ganze Zeile ausblenden, nicht nur das Eingabefeld
    sel.addEventListener("change", () => { feld.hidden = sel.value !== "neu"; if (sel.value !== "neu") name.value = ""; });
  }
  return { sel, feld, werte: () => {
    if (name && sel.value === "neu") {
      if (!name.value.trim()) throw new Error("Name des neuen Kontakts fehlt.");
      return { verwaltung_name: name.value.trim() };
    }
    return { verwaltung_kontakt_id: sel.value ? +sel.value : null };
  } };
}

async function datenWege(box, neu) {
  const [wege, kontakte] = await Promise.all([api("/wege"), api("/kontakte")]);
  const msg = h("div");
  const b = h("input", { required: true, placeholder: "z. B. WEG Musterstraße 12" }), an = h("input", { placeholder: "Anschrift", value: "" });
  const beginn = h("input", { type: "date", required: true, value: lokalHeute() });
  const vf = verwaltungsFeld(kontakte);              // 1.0.0 (WP7): Verwaltung per Kontakt oder Name
  const iban = h("input", { placeholder: "IBAN" }), bic = h("input", { placeholder: "BIC" });   // optional
  const einheitenBox = h("div", { class: "voll" });
  const addEinheit = (e = {}) => einheitenBox.append(h("div", { class: "row einheit" },
    h("input", { class: "bez", placeholder: "z. B. Wohnung Nr. 20", required: true, value: e.bezeichnung || "" }),
    h("input", { class: "nr", placeholder: "Nr. (optional)", value: e.nummer || "" }),
    h("input", { class: "tsd", placeholder: "Tausendstel", inputmode: "numeric", value: e.anteil_tsd ?? "" }),
    h("input", { class: "hg", placeholder: "Hausgeld €", inputmode: "decimal", required: true, value: e.hausgeld || "" }),
    h("input", { class: "rl", placeholder: "davon Rücklage €", inputmode: "decimal", required: true, value: e.ruecklage || "" }),
    h("button", { type: "button", class: "sek", "aria-label": "Einheit entfernen", onclick: (e2) => e2.target.closest(".row").remove() }, icon("close"))));
  addEinheit();
  const form = h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    const einheiten = [...einheitenBox.querySelectorAll(".einheit")].map((r) => ({
      bezeichnung: r.querySelector(".bez").value, nummer: r.querySelector(".nr").value, anteil_tsd: r.querySelector(".tsd").value,
      hausgeld: r.querySelector(".hg").value, ruecklage: r.querySelector(".rl").value }));
    try { const w = await api("/wege", { json: { bezeichnung: b.value, anschrift: an.value, beginn: beginn.value,
      iban: iban.value, bic: bic.value, ...vf.werte(), einheiten } }); location.hash = "#/weg/" + w.id; }
    catch (err) { meldung(msg, err.message); }
  } }, fld("Bezeichnung", b, "voll"), fld("Anschrift", an, "voll"), fld("Beginn", beginn),
    fld("Verwaltung (Kontakt)", vf.sel, "voll"), vf.feld, fld("IBAN", iban), fld("BIC", bic),
    h("div", { class: "voll" }, h("strong", {}, "Einheiten"), " (Wohnung, Tiefgarage …) ", h("button", { type: "button", class: "sek", onclick: () => addEinheit() }, "Einheit hinzufügen"), einheitenBox),
    h("div", { class: "voll" }, h("button", { type: "submit" }, "WEG erfassen")), msg);   // 0.13.1 (L-13): einheitlich „… erfassen“
  const zeile = (w) => h("a", { class: "item mit-av", href: "#/weg/" + w.id }, avatar(w.bezeichnung), h("div", { class: "t" }, w.bezeichnung),
    h("div", { class: "s" }, `${w.einheiten} Einheit${w.einheiten === 1 ? "" : "en"}${w.offene_monate ? ` · ${zaehlText(w.offene_monate, "Monat", "Monate")} zu bestätigen` : ""}`),
    h("div", { class: "b" }, w.offene_monate ? h("span", { class: "tag gelb" }, "Zu bestätigen") : ""));   // 0.13.1 (Q-5/L-01): Monatsvorgang = „Zu bestätigen“
  box.replaceChildren(neuPanel("wege", "WEG erfassen", form, { neu, leer: !wege.length }),
    filterListe(wege, zeile, (w) => [w.bezeichnung, w.anschrift, w.verwaltung, w.iban, w.notiz].filter(Boolean).join(" "), undefined, undefined, "Suche"));
}

async function viewWeg(id) {
  // 0.13.1 (L-10): „WEG löschen“ oben rechts in der Titelzeile
  const aktionen = h("div", { class: "row aktionen" });
  const box = h("div");
  rahmen("daten", box, "WEG", "wege", aktionen, "…", "");
  await guard(box, async () => {
    const [w, kontakte] = await Promise.all([api("/wege/" + id), api("/kontakte")]);
    // 0.13.0: Titel = WEG-Name, Untertitel = „WEG“ bzw. Anschrift
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = w.bezeichnung;
    if (unterEl) unterEl.textContent = w.anschrift || "WEG";
    const msg = h("div");
    aktionen.replaceChildren(h("button", { class: "sek gefahr", type: "button", onclick: () => loesche("weg", id, `WEG „${w.bezeichnung}“`, () => { location.hash = "#/daten/wege"; }, msg) }, "WEG löschen"));
    const neu = () => viewWeg(id);
    // 1.0.0 (WP7): Bearbeiten mit allen Stammdaten — Verwaltung wie im Anlegen (Kontakt oder neuer Name), IBAN/BIC, Notiz
    const sbez = h("input", { value: w.bezeichnung, required: true }), sans = h("input", { value: w.anschrift || "" });
    const sbeg = h("input", { type: "date", value: w.beginn || "" }), sende = h("input", { type: "date", value: w.ende || "" });
    const svf = verwaltungsFeld(kontakte, w.verwaltung_kontakt_id);
    const siban = h("input", { value: w.iban || "" }), sbic = h("input", { value: w.bic || "" });
    const snotiz = h("textarea", { rows: 3 }, w.notiz || "");
    const sgrund = h("input", { placeholder: "optional: Begründung" });
    const stammdatenForm = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try { await api("/wege/" + id, { method: "PUT", json: { bezeichnung: sbez.value, anschrift: sans.value, beginn: sbeg.value,
        ende: sende.value, iban: siban.value, bic: sbic.value, notiz: snotiz.value, ...svf.werte(), grund: sgrund.value } }); neu(); }
      catch (err) { meldung(msg, err.message); }
    } }, fld("Bezeichnung", sbez, "voll"), fld("Anschrift", sans, "voll"), fld("Beginn", sbeg), fld("Ende (leer = offen)", sende),
      fld("Verwaltung (Kontakt)", svf.sel, "voll"), svf.feld, fld("IBAN", siban), fld("BIC", sbic), fld("Notiz", snotiz, "voll"),
      fld("Begründung", sgrund, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
        abbrechenPlatz(() => stammdatenForm, () => stammdatenForm.closest("details")?.removeAttribute("open"))), msg);
    // Ereignis erfassen (B4): WEG-Arten, Wirkungen macht das Backend
    const art = h("select", {}, opts(WEG_ARTEN, "Sonstiges"));
    const edatum = h("input", { type: "date", required: true, value: lokalHeute() });
    const etitel = h("input", {}), enotiz = h("textarea", { rows: 3 }), everweis = h("input", { placeholder: "Drive-Link oder Ordnername" });
    const ejahr = h("input", { type: "number", min: 1990, max: 2100, value: new Date().getFullYear() - 1 });
    const ebetrag = h("input", { inputmode: "decimal", placeholder: "+ Nachzahlung / − Guthaben" });
    // Wirkungen (B4): Verwalterwechsel schreibt am WEG, Wirtschaftsplan setzt neue Hausgeld-Werte
    const vw = h("select", {}, opts(kontakte.map((k) => [k.id, k.name]), "", "– Verwaltung wählen –"));
    const iban = h("input", { placeholder: "IBAN" }), bic = h("input", { placeholder: "BIC" });   // 1.0.0 (WP7): kto-Feld entfällt
    const ab = h("input", { type: "month", required: true });
    const planEinheiten = h("div", { class: "voll" }, w.einheiten.map((e) => {
      const hg = h("input", { class: "hg", inputmode: "decimal", required: true, value: e.hausgeld });
      const rl = h("input", { class: "rl", inputmode: "decimal", required: true, value: e.ruecklage });
      return h("div", { class: "row", "data-einheit": e.id }, h("span", { class: "muted" }, e.bezeichnung), fld("Hausgeld €", hg), fld("davon Rücklage €", rl));
    }));
    const vwBlock = h("div", { class: "voll", hidden: true }, h("p", { class: "muted" }, "Neue Verwaltung/Bankverbindung — wird im Änderungsverlauf festgehalten (Notiz ist Pflicht)."),
      h("div", { class: "grid-innen" }, fld("Verwaltung", vw), fld("IBAN", iban), fld("BIC", bic)));
    const planBlock = h("div", { class: "voll", hidden: true }, h("p", { class: "muted" }, "Neue Werte je Einheit, gelten ab dem Monat. Bezahlte und von Hand geänderte Soll-Zeilen bleiben unverändert (Abweichung wird gemeldet); Rückdatierung wirkt nur auf Unbezahltes."),
      fld("gilt ab Monat", ab), planEinheiten);
    const eform = h("form", { class: "grid ereignis-form", onsubmit: async (e) => {
      e.preventDefault();
      const a = art.value;
      const body = { weg_id: w.id, art: a, datum: edatum.value, titel: etitel.value, notiz: enotiz.value, verweis: everweis.value };
      if (a === "Jahresabrechnung" || a === "Sonderumlage") { body.jahr = +ejahr.value; body.betrag_cent = eurCent(ebetrag.value, "Betrag"); }
      if (a === "Verwalterwechsel") { if (vw.value) body.verwaltung_kontakt_id = +vw.value;
        body.iban = iban.value; body.bic = bic.value; }
      if (a === "Wirtschaftsplan") { body.ab_monat = ab.value;
        body.einheiten = [...planEinheiten.querySelectorAll("[data-einheit]")].map((r) => ({ einheit_id: +r.dataset.einheit,
          hausgeld: r.querySelector(".hg").value, ruecklage: r.querySelector(".rl").value })); }
      try { const r = await api("/ereignisse", { json: body });
        if (r.wirkung) msg.replaceChildren(h("div", { class: "ok" }, `Wirtschaftsplan übernommen: ${r.wirkung.angepasst} Soll-Zeilen angepasst${r.wirkung.abweichung.length ? `, ${r.wirkung.abweichung.length} bezahlte bleiben unverändert` : ""}.`));
        neu(); }
      catch (err) { meldung(msg, err.message); }
    } }, fld("Art", art), fld("Datum", edatum),
      fld("Titel (Pflicht bei Sonstiges)", etitel, "voll"), fld("Link zum Dokument", everweis, "voll"), fld("Notiz", enotiz, "voll"),
      fld("Jahr (Jahresabrechnung/Sonderumlage)", ejahr), fld("Betrag € (Nachzahlung +, Guthaben −)", ebetrag),
      vwBlock, planBlock,
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Ereignis speichern")));
    const zeigeEreignis = () => { const a = art.value; etitel.required = a === "Sonstiges";
      ejahr.parentElement.hidden = !(a === "Jahresabrechnung" || a === "Sonderumlage");
      ebetrag.parentElement.hidden = ejahr.parentElement.hidden;
      vwBlock.hidden = a !== "Verwalterwechsel"; planBlock.hidden = a !== "Wirtschaftsplan";
      ab.required = a === "Wirtschaftsplan";                      // 0.10.4/N6: versteckt nicht blockieren
      enotiz.required = a === "Verwalterwechsel" || a === "Wirtschaftsplan"; };
    art.addEventListener("change", zeigeEreignis); zeigeEreignis();   // 0.10.4/N5: Tippfehler zeigeEreign behoben
    // Einheit hinzufügen / ändern
    const ebez = h("input", { required: true, placeholder: "z. B. Wohnung Nr. 20" }), enr = h("input", { placeholder: "Nr. (optional)" });
    const etsd = h("input", { placeholder: "Tausendstel", inputmode: "numeric" }), ehg = h("input", { inputmode: "decimal", required: true, placeholder: "Hausgeld €" });
    const erl = h("input", { inputmode: "decimal", required: true, placeholder: "davon Rücklage €" });
    const egr = h("input", { placeholder: "Grund (Pflicht)" });
    const einheitForm = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try { await api(`/wege/${id}/einheiten`, { json: { bezeichnung: ebez.value, nummer: enr.value, anteil_tsd: etsd.value, hausgeld: ehg.value, ruecklage: erl.value, grund: egr.value } }); neu(); }
      catch (err) { meldung(msg, err.message); } } }, fld("Bezeichnung", ebez), fld("Nummer", enr), fld("Anteil (Tausendstel)", etsd),
      fld("Hausgeld €", ehg), fld("davon Rücklage €", erl), fld("Grund", egr, "voll"), h("div", { class: "voll" }, h("button", { type: "submit" }, "Einheit hinzufügen")));
    // 1.0.4 (A-219): einheitlicher Eintrag (Titel, Label darunter, Details, Aktionen untereinander)
    const einheitZeile = (e) => {
      let el;
      el = eintragZeile({ titel: `${e.bezeichnung}${e.nummer ? " · Nr. " + e.nummer : ""}${e.anteil_tsd ? ` · ${e.anteil_tsd}‰` : ""}`,
        details: `Hausgeld ${e.hausgeld} € · davon Rücklage ${e.ruecklage} €`,
        aktionen: [h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(einheitBearbeiten(e, neu)) }, "ändern"),
          h("button", { class: "sek", type: "button", onclick: () => loesche("weg_einheit", e.id, `Einheit ${e.bezeichnung}`, neu, msg) }, "löschen")] });
      return el;
    };
    const ereignisZeile = (e) => {
      let el;
      el = eintragZeile({ id: "ereignis-" + e.id, titel: e.titel || "", label: e.art,
        details: [fmtD(e.datum), e.notiz].filter(Boolean).join(" · "),
        aktionen: [h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(ereignisBearbeiten(e, neu, msg, kontakte)) }, "ändern"),
          h("button", { class: "sek", type: "button", onclick: () => loesche("ereignis", e.id, "Ereignis", neu, msg) }, "löschen")] });
      return el;
    };
    // 1.0.0 (WP7): Reihenfolge ← WEG → Eckdaten → Bearbeiten → Einheiten → Ereignisse → Historie
    box.replaceChildren(h("a", { href: "#/daten/wege" }, "← WEG"),
      kv([["Anschrift", w.anschrift],
        ["Verwaltung", w.verwaltung_kontakt_id ? h("a", { href: "#/kontakt/" + w.verwaltung_kontakt_id },
          (kontakte.find((k) => k.id === w.verwaltung_kontakt_id) || {}).name || w.verwaltung) : null],   // WP7: kto-Zeile entfällt
        ["IBAN", w.iban], ["BIC", w.bic], ["Beginn", fmtD(w.beginn)], ["Ende", fmtD(w.ende)], ["Notiz", w.notiz]]),
      bearbeitenKlapp("Bearbeiten", stammdatenForm),
      h("h2", {}, "Einheiten"),
      w.einheiten.length ? h("div", { class: "liste" }, w.einheiten.map(einheitZeile)) : leerText(),
      bearbeitenKlapp("Einheit hinzufügen", einheitForm),   // Reihenfolge wie im Entwurf: Liste, dann Klappzeile
      h("h2", {}, "Ereignisse"),
      bearbeitenKlapp("Ereignis erfassen", eform), msg,
      w.ereignisse.length ? h("div", { class: "liste" }, w.ereignisse.map(ereignisZeile)) : leerText(),
      await verlaufBlock("weg", id));   // 1.0.0 (WP7): Historie aus dem Verlauf-Endpunkt, letztes Element
    springeZuEintrag();
  });
}

// 1.0.0 (WP7): Einheit inline ändern (Muster standBearbeiten, p5.js) — PUT /wege/einheiten/{eid}
function einheitBearbeiten(e, neu) {
  const msg = h("div");
  const bez = h("input", { required: true, value: e.bezeichnung }), nr = h("input", { value: e.nummer || "" });
  const tsd = h("input", { inputmode: "numeric", value: e.anteil_tsd ?? "" });
  const hg = h("input", { inputmode: "decimal", required: true, value: e.hausgeld });
  const rl = h("input", { inputmode: "decimal", required: true, value: e.ruecklage });
  const grund = h("input", { placeholder: "optional: Begründung" });
  const form = h("form", { class: "grid", onsubmit: async (ev) => {
    ev.preventDefault();
    try { await api(`/wege/einheiten/${e.id}`, { method: "PUT",
      json: { bezeichnung: bez.value, nummer: nr.value, anteil_tsd: tsd.value, hausgeld: hg.value, ruecklage: rl.value, grund: grund.value } }); neu(); }
    catch (err) { meldung(msg, err.message); }
  } }, h("div", { class: "voll" }, h("strong", {}, `${e.bezeichnung} ändern`)), fld("Bezeichnung", bez), fld("Nummer", nr),
    fld("Anteil (Tausendstel)", tsd), fld("Hausgeld €", hg), fld("davon Rücklage €", rl), fld("Grund", grund, "voll"));
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
    abbrechenKnopf(form, formSchnappschuss(form), neu)), msg);   // Abbrechen fragt nach, wenn Felder geändert wurden
  return form;
}

// 1.0.0 (WP7): Ereignis inline ändern — PUT /ereignisses/{eid}; Art bleibt, Wirkungen (Plan/Wechsel) nur beim Anlegen
function ereignisBearbeiten(e, neu, msg, kontakte) {
  const abrechnung = e.art === "Jahresabrechnung" || e.art === "Sonderumlage";
  const wechsel = e.art === "Verwalterwechsel";
  const fmsg = h("div");
  const datum = h("input", { type: "date", required: true, value: e.datum });
  const titel = h("input", { value: e.titel || "" });
  const verweis = h("input", { placeholder: "Drive-Link oder Ordnername", value: e.verweis || "" });
  const notiz = h("textarea", { rows: 3 }, e.notiz || "");
  const grund = h("input", { placeholder: "optional: Begründung" });
  const jahr = h("input", { type: "number", min: 1990, max: 2100, value: e.jahr ?? new Date().getFullYear() - 1 });
  const betrag = h("input", { inputmode: "decimal", placeholder: "+ Nachzahlung / − Guthaben",
    value: e.betrag_cent !== null && e.betrag_cent !== undefined ? cents(e.betrag_cent) : "" });
  const jahrFeld = fld("Jahr", jahr), betragFeld = fld("Betrag € (+ Nachzahlung, − Guthaben)", betrag);
  jahrFeld.hidden = betragFeld.hidden = !abrechnung;                 // Wirtschaftsplan: Plan-Wirkung nur beim Anlegen
  const vf = wechsel ? verwaltungsFeld(kontakte, e.verwaltung_kontakt_id, false) : null;   // Verwalterwechsel: ohne kto-Feld, nur bestehende Kontakte (PUT /ereignisse legt keinen an)
  const iban = h("input", { placeholder: "IBAN" }), bic = h("input", { placeholder: "BIC" });
  const form = h("form", { class: "grid ereignis-form", onsubmit: async (ev) => {
    ev.preventDefault();
    const body = { datum: datum.value, titel: titel.value, notiz: notiz.value, verweis: verweis.value, grund: grund.value };
    if (abrechnung) { body.jahr = +jahr.value; body.betrag_cent = eurCent(betrag.value, "Betrag"); }
    if (wechsel) Object.assign(body, vf.werte(), { iban: iban.value, bic: bic.value });
    try { await api("/ereignisse/" + e.id, { method: "PUT", json: body }); neu(); }
    catch (err) { meldung(fmsg, err.message); }
  } }, h("div", { class: "voll" }, h("strong", {}, `${e.art} ändern`)), fld("Datum", datum), fld("Titel", titel, "voll"),
    fld("Link zum Dokument", verweis, "voll"), fld("Notiz", notiz, "voll"), jahrFeld, betragFeld,
    wechsel ? [fld("Verwaltung (Kontakt)", vf.sel, "voll"), vf.feld, fld("IBAN", iban), fld("BIC", bic)] : null,
    fld("Begründung", grund, "voll"));
  form.append(h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
    abbrechenKnopf(form, formSchnappschuss(form), neu)), fmsg);
  return form;
}

// ---------------------------------------------------------------- WEG-Zahlung bestätigen (B5, U-35)
async function viewWegZahlung(wid, periode) {
  const box = h("div");
  rahmen("daten", box, "WEG-Zahlung", "wege", null, "…", "");
  await guard(box, async () => {
    const s = await api(`/wege/${wid}/soll/${periode}`);
    // 0.13.0: Titel = Monat, Untertitel = WEG-Name
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = monatsName(periode);
    if (unterEl) unterEl.textContent = (await api(`/wege/${wid}`).catch(() => ({}))).bezeichnung || "WEG";
    const msg = h("div");
    const datum = h("input", { type: "date", required: true, value: lokalHeute() });
    const grund = h("input", { placeholder: "optional" });
    const einheiten = s.einheiten.map((e) => {
      const haken = h("input", { type: "checkbox", checked: !e.bezahlt });
      const restHg = Math.max(e.rest_hausgeld_cent, 0);
      const restRl = Math.max(e.rest_ruecklage_cent, 0);
      const hg = h("input", { inputmode: "decimal", value: centEingabe(restHg) });
      const rl = h("input", { inputmode: "decimal", value: centEingabe(restRl) });
      const akzeptiert = h("input", { type: "checkbox" });
      const egrund = h("input", { placeholder: "z. B. Abweichung Wirtschaftsplan" });
      // 1.0.10 (A-231): Positionsblock im form.grid statt der .item-Zeile (Felder liefen mobil rechts aus dem Rand)
      const zeile = turnusPosition({ haken,
        titel: `${e.einheit} — Hausgeld ${e.hausgeld} €${e.bezahlt ? " (bezahlt)" : e.gezahlt_hausgeld_cent ? " (teilweise bezahlt)" : ""}`,
        info: e.gezahlt_hausgeld_cent
          ? `gezahlt ${euro(e.gezahlt_hausgeld_cent)} von Soll ${e.hausgeld} € · davon Rücklage ${euro(e.gezahlt_ruecklage_cent)} von ${e.ruecklage} €`
          : `davon Rücklage (Erhaltungsrücklage) ${e.ruecklage} €`,
        felder: [fld("Hausgeld €", hg), fld("davon Rücklage €", rl)], akzeptiert, pgrund: egrund });
      return { e, haken, hg, rl, akzeptiert, egrund, zeile };
    });
    const form = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const r = await api("/wege/zahlung", { json: { weg_id: s.weg_id, periode: s.periode, datum: datum.value, grund: grund.value,
          einheiten: einheiten.filter((x) => !x.e.bezahlt).map((x) => ({ einheit_id: x.e.weg_einheit_id, haken: x.haken.checked, hausgeld: x.hg.value, ruecklage: x.rl.value,
            akzeptiert: x.akzeptiert.checked ? 1 : 0, grund: x.egrund.value })) } });
        msg.replaceChildren(h("div", { class: "ok" }, `WEG-Zahlung gebucht: ${r.buchungen.filter((b) => b.art).length} Buchungen. `,
          h("a", { href: "#/weg/" + s.weg_id }, "zum WEG-Eintrag")));
        box.replaceChildren(h("a", { href: "#/weg/" + s.weg_id }, "← WEG"), msg);
      } catch (err) { meldung(msg, err.message); }
    } },
      // 0.13.1 (L-68): keine h2-Dopplung — der Seitentitel zeigt schon den Monat, der Untertitel den WEG-Namen
      fld("Zahlung am", datum),
      h("div", { class: "voll turnus-liste" }, einheiten.map((x) => x.zeile)),
      fld("Notiz / Grund (optional)", grund, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "WEG-Zahlung buchen"),
        " ", h("a", { class: "btn sek", href: `#/weg/${wid}` }, "Abbrechen")), msg);   // 0.13.1 (L-14): Abbrechen neutral
    box.replaceChildren(h("a", { href: `#/weg/${wid}` }, "← WEG"),
      h("p", { class: "muted" }, "Je Einheit entstehen zwei Buchungen: „Hausgeld {Einheit} {Monat}“ ohne Rücklagenanteil (Sofort) und „Erhaltungsrücklage {Einheit} {Monat}“ (positiv, steuerart „keine“, zählt in den WEG-Topf). Haken weg = nichts an die WEG schulden (Soll 0 mit Grund)."),
      form);
  });
}

// ---------------------------------------------------------------- Kreditrate bestätigen (0.14.0, dritter Turnus)
async function viewKreditrate(did, periode) {
  const box = h("div");
  rahmen("buchungen", box, "Kreditrate", null, null, "…", "");
  await guard(box, async () => {
    const s = await api(`/darlehen/${did}/soll/${periode}`);
    // Titel = Monat, Untertitel = Darlehensname
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = monatsName(periode);
    if (unterEl) unterEl.textContent = s.bezeichnung;
    const msg = h("div");
    const datum = h("input", { type: "date", required: true, value: lokalHeute() });
    // 1.0.10 (A-232): Vorbelegung = Aufteilung der letzten Zahlung; ist der Monat schon teilweise gezahlt,
    // nur der offene Rest (Zinsanteil = letzte Zinsen minus bereits gebuchte Zinsen, Rest in die Tilgung).
    const schonGezahlt = s.gezahlt_zins_cent + s.gezahlt_tilgung_cent;
    const vorZins = schonGezahlt > 0
      ? Math.max(s.vorbelegung.zins_cent - s.gezahlt_zins_cent, 0)
      : s.vorbelegung.zins_cent;
    const vorTilgung = schonGezahlt > 0
      ? Math.max(s.offen_cent - vorZins, 0)
      : s.vorbelegung.tilgung_cent;
    const zins = h("input", { inputmode: "decimal", value: centEingabe(vorZins) });
    const tilgung = h("input", { inputmode: "decimal", value: centEingabe(vorTilgung) });
    const akzeptiert = h("input", { type: "checkbox" });
    const notiz = h("input", { placeholder: "z. B. nur Teilbetrag gebucht" });
    const liveSumme = h("span", { class: "muted" }, "");
    const summe = () => {
      try { const z = eurCent(zins.value, "Zinsen"), t = eurCent(tilgung.value, "Tilgung");
        liveSumme.textContent = `Summe: ${euro((z || 0) + (t || 0))} von Rate ${s.rate} · offen ${euro(s.offen_cent)}`; }
      catch (_) { liveSumme.textContent = "Summe: Betrag erwartet (z. B. 123,45)"; }
    };
    zins.addEventListener("input", summe); tilgung.addEventListener("input", summe); summe();
    const form = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const r = await api("/darlehen/rate", { json: { darlehen_id: did, periode: s.periode, datum: datum.value,
          zins: zins.value, tilgung: tilgung.value, akzeptiert: akzeptiert.checked ? 1 : 0, notiz: notiz.value } });
        msg.replaceChildren(h("div", { class: "ok" }, `Kreditrate gebucht: ${r.buchungen.length} Buchung(en). `,
          h("a", { href: "#/objekt/" + r.objekt_id }, "zum Objekt")));
        box.replaceChildren(h("a", { href: "#/objekt/" + r.objekt_id }, "← Objekt"), msg);
      } catch (err) { meldung(msg, err.message); }
    } },
      fld("Zahlung am", datum),
      // 1.0.10 (A-231): gleicher Positionsblock wie Miete und WEG (eine Position, kein Positions-Haken)
      h("div", { class: "voll turnus-liste" }, turnusPosition({ haken: null,
        titel: `Kreditrate — Soll ${s.rate} €`,
        info: s.bezahlt
          ? `bezahlt: ${euro(schonGezahlt)} · Soll ${s.rate} €`
          : schonGezahlt > 0
            ? `gezahlt ${euro(schonGezahlt)} · offen ${euro(s.offen_cent)} · fällig ${fmtD(s.faellig)}`
            : `fällig ${fmtD(s.faellig)}`,
        felder: [fld("Zinsen €", zins), fld("Tilgung €", tilgung)],
        zusatz: h("div", { class: "turnus-info muted" }, liveSumme),
        akzeptiert, pgrund: notiz })),
      s.bezahlt ? null : h("div", { class: "voll" }, h("button", { type: "submit" }, "Kreditrate buchen"), " ",
        h("a", { class: "btn sek", href: `#/objekt/${s.objekt_id}` }, "Abbrechen")), msg);
    box.replaceChildren(h("a", { href: `#/objekt/${s.objekt_id}` }, "← Objekt"),
      h("p", { class: "muted" }, `Rate ${s.rate} € — Zinsen + Tilgung, Summe = Rate. „Differenz akzeptiert“ mit Grund setzt das Soll dieses Monats auf die gebuchten Beträge; ein Posten 0 wird nicht gebucht.`),
      s.bezahlt ? h("p", {}, "Dieser Monat ist bezahlt — ein Storno macht ihn wieder offen.") : form);
  });
}

// ---------------------------------------------------------------- Verlauf (B6): Änderungshistorie je Datensatz
// 0.13.1 (L-09): Änderungshistorie heißt überall „Historie“ und ist einheitlich klappbar
async function verlaufBlock(tabelle, id, titel = "Historie") {
  let eintraege = [], fehler = false;
  try { eintraege = await api(`/verlauf?tabelle=${tabelle}&id=${id}`); }
  catch (e) { if (e.message === "Anmeldung erforderlich") throw e; fehler = true; }   // Anmeldung nicht als Ladefehler verschlucken
  // 1.0.0: Fehler nicht als leeren Verlauf ausgeben; leere Historie sichtbar „Keine." (Sören 27.12.2026)
  if (fehler) return h("section", {}, h("h2", {}, titel), h("p", { class: "muted" }, "Historie konnte nicht geladen werden."));
  if (!eintraege.length) return h("section", {}, h("h2", {}, titel), h("p", { class: "muted" }, "Keine."));
  return h("details", { class: "historie" }, h("summary", {}, `${titel} (${eintraege.length})`),
    h("div", { class: "liste" }, eintraege.map((v) => h("div", { class: "item" },
      h("div", { class: "t" }, v.aktion), h("div", { class: "s" }, [fmtZeit(v.zeit), v.wer, v.grund].filter(Boolean).join(" · "))))));
}
