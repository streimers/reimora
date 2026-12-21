"use strict";
// Reimora P2 — Vorgänge, Erfassen, Eingang, Stammdaten. Reine Anzeige/Eingabe; Logik und Beträge liegen im Backend.
const lokalHeute = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const fmtD = (s) => (s && /^\d{4}-\d{2}-\d{2}/.test(s)) ? `${s.slice(8, 10)}.${s.slice(5, 7)}.${s.slice(0, 4)}` : (s || "");
const fld = (label, el, cls) => h("label", { class: cls || "" }, label, el);
// Dateiauswahl mit Knopf zum Leeren (sonst bleibt die Auswahl bis zum Tabwechsel stehen)
const dateiFeld = (label, el, cls) => {
  const sync = () => { knopf.hidden = !(el.files && el.files.length); };
  const knopf = h("button", { type: "button", class: "sek datei-leeren", title: "Auswahl leeren", onclick: () => { el.value = ""; sync(); } }, "✕");
  el.addEventListener("change", sync); sync();
  return fld(label, h("div", { class: "datei-feld" }, el, knopf), cls);
};
const opts = (arr, cur, leer) => [leer !== undefined ? h("option", { value: "" }, leer) : null,
  ...arr.map((x) => (Array.isArray(x) ? h("option", { value: x[0], selected: String(x[0]) === String(cur) }, x[1]) : h("option", { value: x, selected: x === cur }, x)))];
const guard = (box, fn) => fn().catch((e) => { if (e.message !== "Anmeldung erforderlich") meldung(box, e.message); });
const fristTag = (v) => v.frist ? h("span", { class: "tag" + (v.frist_status === "überfällig" ? " rot" : v.frist_status === "bald fällig" ? " gelb" : "") },
  `Frist ${fmtD(v.frist)}` + (v.frist_status === "überfällig" ? " · überfällig" : v.frist_status === "bald fällig" ? " · bald" : "")) : null;

async function lade(vid, files, eid) {          // Anhänge/Fotos hochladen → Dokument-IDs
  const ids = [];
  for (const f of files) {
    const fd = new FormData(); fd.append("datei", f); if (eid) fd.append("eintrag_id", eid);
    const d = await api(`/vorgaenge/${vid}/anhang`, { method: "POST", body: fd }); ids.push(d.id);
  }
  return ids;
}

// ---------------------------------------------------------------- Vorgänge
function vorgangZeile(v) {
  return h("a", { class: "item", href: "#/vorgang/" + v.id },
    h("div", { class: "t" }, [h("span", { class: "muted" }, v.nummer + " "), v.titel]),
    h("div", { class: "s" }, [h("span", { class: "tag" + (v.status === "erledigt" || v.status === "geschlossen" ? "" : " blau") }, v.status), fristTag(v),
      v.kategorie ? h("span", { class: "tag" }, v.kategorie) : null, v.tags.map((t) => h("span", { class: "tag" }, "#" + t)),
      v.kontakt ? h("span", {}, v.kontakt) : h("span", { class: "muted" }, "ohne Kontakt")]),
    h("div", { class: "b" }, ""));
}

function vorgangForm(o, kontakte, fertig) {
  const kon = h("select", { name: "kontakt_id" }, opts(kontakte.map((k) => [k.id, `${k.name} (${k.rolle})`]), "", "– ohne Kontakt –"));
  const titel = h("input", { required: true, placeholder: "z. B. Heizung im Bad kalt" });
  const kat = h("select", {}, opts(o.kategorien, "", "– Kategorie –"));
  const frist = h("input", { type: "date" });
  const tags = h("input", { placeholder: "kommagetrennt, z. B. heizung, akut", list: "taglist" });
  const dl = h("datalist", { id: "taglist" }, o.tags.map((t) => h("option", { value: t.tag })));
  const besch = h("textarea", { rows: 3 });
  const msg = h("div", { class: "voll" });
  return h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    const body = { titel: titel.value, kategorie: kat.value, frist: frist.value, tags: tags.value, beschreibung: besch.value };
    if (kon.value) body.kontakt_id = +kon.value;
    try { const v = await api("/vorgaenge", { json: body }); location.hash = "#/vorgang/" + v.id; } catch (err) { meldung(msg, err.message); }
  } }, fld("Kontakt (Ansprechpartner)", kon, "voll kontakt"), fld("Titel", titel, "voll"), fld("Kategorie", kat), fld("Frist (manuell)", frist),
    fld("Tags", tags, "voll"), dl, fld("Beschreibung", besch, "voll"), h("div", { class: "voll" }, h("button", { type: "submit" }, "Vorgang anlegen")), msg);
}

async function viewVorgaenge() {
  const box = h("div"); rahmen("vorgaenge", box);
  await guard(box, async () => {
    const q = hashQuery(); const alle = q.get("alle") === "1", kat = q.get("kategorie") || "", tag = q.get("tag") || "", ohne = q.get("ohne") === "1";
    const go = (p) => { const n = new URLSearchParams({ alle: alle ? "1" : "", kategorie: kat, tag, ohne: ohne ? "1" : "", ...p }); for (const [k, v] of [...n]) if (!v) n.delete(k); location.hash = "#/vorgaenge?" + n; };
    const [o, kontakte, liste] = await Promise.all([api("/vorgaenge/optionen"), api("/kontakte"),
      api(`/vorgaenge?${alle ? "" : "offen=true&"}${kat ? "kategorie=" + encodeURIComponent(kat) + "&" : ""}${tag ? "tag=" + encodeURIComponent(tag) + "&" : ""}${ohne ? "kontakt_id=0" : ""}`)]);
    box.replaceChildren(h("h2", {}, "Vorgänge"),
      h("details", { open: !liste.length }, h("summary", {}, "Neuer Vorgang"), vorgangForm(o, kontakte)),
      h("div", { class: "row" },
        h("select", { onchange: (e) => go({ alle: e.target.value }) }, opts([["", "offene"], ["1", "alle (auch erledigte)"]], alle ? "1" : "")),
        h("select", { onchange: (e) => go({ kategorie: e.target.value }) }, opts(o.kategorien, kat, "alle Kategorien")),
        h("select", { onchange: (e) => go({ tag: e.target.value }) }, opts(o.tags.map((t) => [t.tag, `#${t.tag} (${t.anzahl})`]), tag, "alle Tags")),
        h("label", {}, h("input", { type: "checkbox", checked: ohne, onchange: (e) => go({ ohne: e.target.checked ? "1" : "" }) }), " ohne Kontakt")),
      h("div", { class: "liste" }, liste.length ? liste.map(vorgangZeile) : h("p", { class: "muted pad" }, "Keine Vorgänge.")));
  });
}

function anhangEl(a) {
  if (/^image\/(jpeg|png|webp)$/.test(a.mime)) return h("a", { href: `/api/dokumente/${a.id}/download`, class: "foto" }, h("img", { src: `/api/dokumente/${a.id}/download?inline=1`, alt: a.titel, loading: "lazy" }));
  return h("a", { class: "btn sek", href: `/api/dokumente/${a.id}/download` }, "📎 " + a.dateiname);
}

async function viewVorgang(id) {
  const box = h("div"); rahmen("vorgaenge", box);
  await guard(box, async () => {
    const [v, o, kontakte] = await Promise.all([api("/vorgaenge/" + id), api("/vorgaenge/optionen"), api("/kontakte")]);
    const msg = h("div");
    const speichern = async (felder, grund) => { try { await api("/vorgaenge/" + id, { method: "PUT", json: { ...felder, grund } }); viewVorgang(id); } catch (e) { meldung(msg, e.message); } };
    const status = h("select", { onchange: (e) => speichern({ status: e.target.value }) }, opts(o.status, v.status));
    const kon = h("select", { onchange: (e) => speichern({ kontakt_id: e.target.value ? +e.target.value : null }) },
      opts(kontakte.map((k) => [k.id, `${k.name} (${k.rolle})`]), v.kontakt_id || "", "– ohne Kontakt –"));
    const frist = h("input", { type: "date", value: v.frist || "", onchange: (e) => speichern({ frist: e.target.value || null }) });
    const tags = h("input", { value: v.tags.join(", "), list: "taglist", onchange: (e) => speichern({ tags: e.target.value }) });
    // Eintrag
    const art = h("select", {}, opts(o.arten, "Notiz")), richt = h("select", {}, opts([["", "–"], ["ein", "eingehend"], ["aus", "ausgehend"]], ""));
    const datum = h("input", { type: "date", value: lokalHeute() }), text = h("textarea", { rows: 3, placeholder: "Was ist passiert / besprochen / vereinbart?" });
    const dateien = h("input", { type: "file", multiple: true, accept: "image/*,.pdf,.xlsx" });
    const kamera = h("input", { type: "file", accept: "image/*", capture: "environment" });
    const emsg = h("div", { class: "voll" });
    const eform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const dateienListe = [...dateien.files, ...kamera.files];
        const ids = await lade(id, dateienListe);
        await api(`/vorgaenge/${id}/eintraege`, { json: { art: art.value, richtung: richt.value, datum: datum.value, text: text.value, dokument_ids: ids } });
        viewVorgang(id);
      } catch (err) { meldung(emsg, err.message); }
    } }, fld("Art", art), fld("Richtung", richt), fld("Datum", datum), fld("Text", text, "voll"),
      dateiFeld("Foto aufnehmen (Kamera)", kamera), dateiFeld("Dateien/Fotos wählen", dateien),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Eintrag speichern")), emsg);
    box.replaceChildren(h("a", { href: "#/vorgaenge" }, "← Vorgänge"),
      h("h2", {}, [h("span", { class: "muted" }, v.nummer + " "), v.titel]),
      h("div", { class: "kontaktbox" + (v.kontakt ? "" : " leer") }, h("div", { class: "l" }, "Kontakt"), v.kontakt || "ohne Kontakt"),
      h("datalist", { id: "taglist" }, o.tags.map((t) => h("option", { value: t.tag }))),
      h("form", { class: "grid", onsubmit: (e) => e.preventDefault() }, fld("Status (nur von Hand)", status), fld("Kontakt", kon), fld("Frist", frist), fld("Tags", tags),
        v.kategorie ? fld("Kategorie", h("div", {}, v.kategorie)) : null, v.beschreibung ? fld("Beschreibung", h("div", {}, v.beschreibung), "voll") : null),
      fristTag(v) ? h("p", {}, fristTag(v)) : null, msg,
      h("h2", {}, "Verlauf"),
      v.eintraege.length ? h("div", { class: "liste" }, v.eintraege.map((e) => h("div", { class: "item eintrag" },
        h("div", { class: "t" }, [h("span", { class: "tag" }, e.art), e.richtung ? h("span", { class: "tag" }, e.richtung === "ein" ? "← ein" : "→ aus") : null, e.text]),
        h("div", { class: "s" }, `${fmtD(e.datum)} ${e.zeit || ""}`), e.anhaenge.length ? h("div", { class: "anhaenge" }, e.anhaenge.map(anhangEl)) : null)))
        : h("p", { class: "muted" }, "Noch keine Einträge."),
      h("h2", {}, "Neuer Eintrag"), eform,
      h("details", {}, h("summary", {}, "Änderungsverlauf"), h("div", { class: "liste" }, v.verlauf.map((x) =>
        h("div", { class: "item" }, h("div", { class: "t" }, x.aktion), h("div", { class: "s" }, [x.zeit, x.wer, x.grund].filter(Boolean).join(" · ")))))));
  });
}

// ---------------------------------------------------------------- Erfassen (Mieteingang / Ausgabe)
async function viewErfassen() {
  const box = h("div"); rahmen("erfassen", box);
  await guard(box, async () => {
    const [mvs, vorgaenge] = await Promise.all([api("/mietverhaeltnisse"), api("/vorgaenge?offen=true")]);
    const ergebnis = h("div");
    // --- Mieteingang
    const mv = h("select", {}, opts(mvs.map((m) => [m.id, `${m.mieter} · ${m.objekt}`])));
    const datum = h("input", { type: "date", value: lokalHeute(), required: true });
    const betrag = h("input", { inputmode: "decimal", placeholder: "1.480,00", required: true });
    const von = h("input", { placeholder: "optional: z. B. Max M." }), notiz = h("input", { placeholder: "optional" });
    const mform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const z = await api("/mieteingaenge", { json: { datum: datum.value, betrag: betrag.value, von: von.value, notiz: notiz.value, mietverhaeltnis_id: +mv.value } });
        const zu = z.zuordnung && z.zuordnung.zugeordnet;
        ergebnis.replaceChildren(h("div", { class: "ok" }, `Mieteingang ${z.betrag.replace("-", "")} € gebucht — ${zu ? "automatisch zugeordnet" : "noch nicht zugeordnet (Vorschlag in der Buchung)"}. `,
          h("a", { href: "#/buchung/" + z.id }, "Buchung ansehen")));
        betrag.value = ""; von.value = ""; notiz.value = "";
      } catch (err) { meldung(ergebnis, err.message); }
    } }, mvs.length > 1 ? fld("Mietverhältnis", mv, "voll") : null, fld("Eingangsdatum", datum), fld("Betrag (€)", betrag), fld("von", von), fld("Notiz", notiz),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Mieteingang buchen")));
    // --- Ausgabe
    const vw = h("input", { required: true, placeholder: "Verwendung" }), ab = h("input", { inputmode: "decimal", required: true, placeholder: "89,90" });
    const dr = h("input", { type: "date", value: lokalHeute() }), bez = h("select", {}, opts(["ja", "nein"], "nein")), dz = h("input", { type: "date" }), fa = h("input", { type: "date" });
    const kat = h("select", {}, opts(["Reparatur", "Hausgeld", "Versicherung", "Vermietungskosten", "Erwerbsnebenkosten", "Zinsen", "Tilgung", "Kaufpreis", "Küche", "Erhaltungsrücklage", "Sonstiges"], "Reparatur"));
    const st = h("select", {}, opts(["Sofort", "AfA Wohnung", "AfA Küche", "Finanzierung", "keine"], "Sofort"));
    const stOk = h("input", { type: "checkbox", required: true });
    const emp = h("input"), rnr = h("input"), vg = h("select", {}, opts(vorgaenge.map((v) => [v.id, `${v.nummer} ${v.titel}`]), "", "– ohne Vorgang –"));
    const beleg = h("input", { type: "file", accept: "image/*,.pdf" });
    const aform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const body = { verwendung: vw.value, betrag: ab.value, datum_rechnung: dr.value, bezahlt: bez.value, datum_zahlung: dz.value, faellig: fa.value,
          kategorie: kat.value, steuerart: st.value, empfaenger: emp.value, rechnungsnr: rnr.value };
        if (vg.value) body.vorgang_id = +vg.value;
        const z = await api("/ausgaben", { json: body });
        if (beleg.files[0]) { const fd = new FormData(); fd.append("datei", beleg.files[0]); await api(`/zahlungen/${z.id}/beleg`, { method: "POST", body: fd }); }
        ergebnis.replaceChildren(h("div", { class: "ok" }, `Ausgabe ${z.betrag} € gebucht (${z.steuerart}${z.steuerjahr ? ", Steuerjahr " + z.steuerjahr : ", offen"}). `, h("a", { href: "#/buchung/" + z.id }, "Buchung ansehen")),
          z.steuerjahr_hinweis ? steuerjahrWahl(z) : null);
        vw.value = ""; ab.value = ""; stOk.checked = false; beleg.value = "";
      } catch (err) { meldung(ergebnis, err.message); }
    } }, fld("Verwendung", vw, "voll"), fld("Betrag (€)", ab), fld("Datum Rechnung", dr), fld("bezahlt?", bez), fld("Zahlungsdatum (bei bezahlt)", dz), fld("Fälligkeit (bei offen)", fa),
      fld("Kategorie", kat), fld("Steuerart (vorbelegt, bitte bestätigen)", st, "steuer"), h("label", { class: "voll check" }, stOk, " Steuerart stimmt (Sofort = voll im Jahr absetzbar, AfA = über Jahre)"),
      fld("Empfänger", emp), fld("Rechnungsnr.", rnr), fld("Vorgang (optional)", vg, "voll"), dateiFeld("Beleg (PDF/Foto, optional)", beleg, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Ausgabe buchen")));
    box.replaceChildren(h("h2", {}, "Mieteingang"), mvs.length ? mform : h("p", { class: "muted" }, "Zuerst unter „Mehr“ Objekt, Kontakt und Mietverhältnis anlegen."),
      h("h2", {}, "Ausgabe"), aform, ergebnis);
  });
}

function steuerjahrWahl(z) {   // 10-Tage-Regel: Entscheidung per Hand
  const h2 = z.steuerjahr_hinweis; const m = h("div");
  const setze = async (j) => { try { await api("/zahlungen/" + z.id, { method: "PUT", json: { steuerjahr: j, grund: `Steuerjahr bewusst auf ${j} gesetzt (10-Tage-Regel)` } }); meldung(m, `Steuerjahr ${j} gespeichert.`, "ok"); } catch (e) { meldung(m, e.message); } };
  return h("div", { class: "warnbox" }, h2.hinweis, h("div", { class: "row" },
    h("button", { class: "sek", onclick: () => setze(h2.standard) }, `Steuerjahr ${h2.standard} (Zahlung)`), h("button", { class: "sek", onclick: () => setze(h2.alternative) }, `Steuerjahr ${h2.alternative}`)), m);
}

// ---------------------------------------------------------------- Eingang
async function viewEingang() {
  const box = h("div"); rahmen("eingang", box);
  await guard(box, async () => {
    const [liste, kats, vorgaenge, o] = await Promise.all([api("/eingang"), api("/dokumente/kategorien"), api("/vorgaenge?offen=true"), api("/vorgaenge/optionen")]);
    const msg = h("div");
    const datei = h("input", { type: "file", multiple: true, accept: "image/*,.pdf,.xlsx" }), kamera = h("input", { type: "file", accept: "image/*", capture: "environment" });
    const hoch = async (files) => { try { for (const f of files) { const fd = new FormData(); fd.append("datei", f); await api("/eingang", { method: "POST", body: fd }); } viewEingang(); } catch (e) { meldung(msg, e.message); } };
    const karteFuer = (x) => {
      const t = h("input", { value: x.anzeigename.replace(/\.[^.]+$/, "") }), k = h("select", {}, opts(kats, "Sonstiges"));
      const vsel = h("select", {}, opts(vorgaenge.map((v) => [v.id, `${v.nummer} ${v.titel}`]))), vart = h("select", {}, opts(o.arten, "Dokument")), vtxt = h("input", { placeholder: "Text (optional)" });
      const nt = h("input", { value: x.anzeigename.replace(/\.[^.]+$/, "") }), nk = h("select", {}, opts(o.kategorien, "", "– Kategorie –"));
      const emsg = h("div");
      const los = async (pfad, json) => { try { const r = await api(`/eingang/${x.id}/${pfad}`, { json }); if (r.vorgang) location.hash = "#/vorgang/" + r.vorgang.id; else if (r.eintrag) location.hash = "#/vorgang/" + r.eintrag.vorgang_id; else viewEingang(); } catch (e) { meldung(emsg, e.message); } };
      const bildlink = /^image\/(jpeg|png|webp)$/.test(x.mime) ? h("a", { href: `/api/eingang/${x.id}/download?inline=1`, class: "foto" }, h("img", { src: `/api/eingang/${x.id}/download?inline=1`, loading: "lazy", alt: x.anzeigename })) : null;
      const kopf = h("div", { class: "item" }, h("div", { class: "t" }, x.anzeigename),
        h("div", { class: "s" }, [h("span", { class: "tag" + (x.herkunft === "Import" ? " gelb" : "") }, x.herkunft), `${fmtD(x.erstellt)} · ${Math.max(1, Math.round(x.groesse / 1024))} kB`]),
        h("div", { class: "b" }, h("a", { class: "btn sek", href: `/api/eingang/${x.id}/download` }, "ansehen")));
      if (x.herkunft === "Import") return h("div", { class: "card eing" }, kopf, h("p", { class: "muted" }, "Import-Datei: nur ansehen oder herunterladen."));
      return h("div", { class: "card eing" }, kopf, bildlink,
        h("details", {}, h("summary", {}, "Als Dokument ablegen"), h("div", { class: "grid" }, fld("Titel", t), fld("Kategorie", k), h("div", { class: "voll" }, h("button", { onclick: () => los("dokument", { titel: t.value, kategorie: k.value }) }, "Ablegen")))),
        vorgaenge.length ? h("details", {}, h("summary", {}, "An Vorgang anhängen"), h("div", { class: "grid" }, fld("Vorgang", vsel, "voll"), fld("Art", vart), fld("Text", vtxt), h("div", { class: "voll" }, h("button", { onclick: () => los("vorgang", { vorgang_id: +vsel.value, art: vart.value, text: vtxt.value }) }, "Anhängen")))) : null,
        h("details", {}, h("summary", {}, "Neuer Vorgang daraus"), h("div", { class: "grid" }, fld("Titel", nt, "voll"), fld("Kategorie", nk), h("div", { class: "voll" }, h("button", { onclick: () => los("neuer-vorgang", { titel: nt.value, kategorie: nk.value }) }, "Vorgang anlegen")))),
        h("p", { class: "muted" }, "Oder einfach liegen lassen."), emsg);
    };
    box.replaceChildren(h("h2", {}, "Eingang"), h("p", { class: "muted" }, "Puffer für Unsortiertes: Foto oder Datei hochladen, später einordnen. Ein Eingang-Dokument wird erst nach dem Ablegen gespiegelt."),
      h("div", { class: "grid" }, dateiFeld("Foto aufnehmen", kamera), dateiFeld("Dateien/Fotos wählen", datei),
        h("div", { class: "voll" }, h("button", { onclick: () => hoch([...kamera.files, ...datei.files]) }, "In den Eingang hochladen"))), msg,
      ...(liste.length ? liste.map(karteFuer) : [h("p", { class: "muted pad" }, "Der Eingang ist leer.")]));
  });
}

// ---------------------------------------------------------------- Mehr / Stammdaten
async function viewMehr() {
  const box = h("div"); rahmen("mehr", box);
  await guard(box, async () => {
    const [kontakte, objekte, mvs, faell] = await Promise.all([api("/kontakte"), api("/objekte"), api("/mietverhaeltnisse"), api("/einstellungen/faelligkeitstag")]);
    const msg = h("div");
    const kform = (() => {
      const n = h("input", { required: true }), r = h("select", {}, opts(["Mieter", "Verwalter", "Bauträger", "Handwerker", "Behörde", "Bank", "Versicherung", "Sonstiges"], "Mieter")),
        em = h("input", { type: "email" }), te = h("input", { type: "tel" }), ad = h("input"), no = h("input");
      return h("form", { class: "grid", onsubmit: async (e) => { e.preventDefault(); try { await api("/kontakte", { json: { name: n.value, rolle: r.value, email: em.value, telefon: te.value, adresse: ad.value, notiz: no.value } }); viewMehr(); } catch (err) { meldung(msg, err.message); } } },
        fld("Name", n), fld("Rolle", r), fld("E-Mail", em), fld("Telefon", te), fld("Adresse", ad, "voll"), fld("Notiz", no, "voll"), h("div", { class: "voll" }, h("button", { type: "submit" }, "Kontakt anlegen")));
    })();
    const oform = (() => {
      const b = h("input", { required: true, placeholder: "z. B. Wohnung 12" }), ei = h("input"), ad = h("input"), sp = h("input"), ke = h("input");
      return h("form", { class: "grid", onsubmit: async (e) => { e.preventDefault(); try { await api("/objekte", { json: { bezeichnung: b.value, einheit: ei.value, adresse: ad.value, stellplatz: sp.value, keller: ke.value } }); viewMehr(); } catch (err) { meldung(msg, err.message); } } },
        fld("Bezeichnung", b), fld("Einheit", ei), fld("Adresse", ad, "voll"), fld("Stellplatz", sp), fld("Keller", ke), h("div", { class: "voll" }, h("button", { type: "submit" }, "Objekt anlegen")));
    })();
    const mform = mvForm(kontakte, objekte, msg);
    const ftag = h("input", { type: "number", min: 1, max: 28, value: faell.faelligkeitstag, style: "width:80px" });
    box.replaceChildren(h("h2", {}, "Mehr"),
      h("div", { class: "row" }, h("a", { class: "btn sek", href: "#/dokumente" }, "Dokumente"), h("a", { class: "btn sek", href: "#/buchungen" }, "Alle Buchungen / Excel"), h("a", { class: "btn sek", href: "#/admin" }, "Admin / Betrieb")), msg,
      h("h2", {}, "Mietverhältnisse"),
      mvs.length ? h("div", { class: "liste" }, mvs.map((m) => h("a", { class: "item", href: "#/mietverhaeltnis/" + m.id }, h("div", { class: "t" }, `${m.mieter} · ${m.objekt}`),
        h("div", { class: "s" }, `ab ${fmtD(m.beginn)}${m.ende ? " bis " + fmtD(m.ende) : ""} · ${m.personen.length} Personen`)))) : h("p", { class: "muted" }, "Noch keins."),
      h("details", {}, h("summary", {}, "Neues Mietverhältnis"), mform),
      h("h2", {}, "Objekte"), h("div", { class: "liste" }, objekte.map((o) => h("div", { class: "item" }, h("div", { class: "t" }, o.bezeichnung), h("div", { class: "s" }, [o.einheit, o.adresse].filter(Boolean).join(" · "))))),
      h("details", {}, h("summary", {}, "Neues Objekt"), oform),
      h("h2", {}, "Kontakte"), h("div", { class: "liste" }, kontakte.map((k) => h("div", { class: "item" }, h("div", { class: "t" }, k.name), h("div", { class: "s" }, [h("span", { class: "tag" }, k.rolle), [k.email, k.telefon].filter(Boolean).join(" · ")])))),
      h("details", {}, h("summary", {}, "Neuer Kontakt"), kform),
      h("h2", {}, "Einstellung"), h("div", { class: "row" }, "Miete fällig am ", ftag, ". des Monats ",
        h("button", { class: "sek", onclick: async () => { try { await api("/einstellungen/faelligkeitstag", { method: "PUT", json: { faelligkeitstag: +ftag.value } }); meldung(msg, "Gespeichert (gilt für neue Mietverhältnisse).", "ok"); } catch (e) { meldung(msg, e.message); } } }, "speichern")));
  });
}

function mvForm(kontakte, objekte, msg) {
  const obj = h("select", {}, opts(objekte.map((o) => [o.id, o.bezeichnung]))), beginn = h("input", { type: "date", required: true }), ende = h("input", { type: "date" });
  const gm = h("input", { inputmode: "decimal", placeholder: "Grundmiete" }), sp = h("input", { inputmode: "decimal", placeholder: "Stellplatz" }), ku = h("input", { inputmode: "decimal", placeholder: "Küche" }),
    nk = h("input", { inputmode: "decimal", placeholder: "Nebenkosten-VZ" }), ka = h("input", { inputmode: "decimal", placeholder: "Kaution" });
  const mieterBox = h("div", { class: "voll" }), mitBox = h("div", { class: "voll" });
  const addMieter = () => mieterBox.append(h("div", { class: "row mieter" }, h("select", {}, opts(kontakte.map((k) => [k.id, k.name]), "", "– Kontakt wählen –")), h("button", { type: "button", class: "sek", onclick: (e) => e.target.closest(".row").remove() }, "✕")));
  const addMit = () => mitBox.append(h("div", { class: "row mit" }, h("input", { placeholder: "Name", class: "n" }), h("input", { placeholder: "Verhältnis (Partner, Kind …)", class: "v" }), h("button", { type: "button", class: "sek", onclick: (e) => e.target.closest(".row").remove() }, "✕")));
  addMieter();
  return h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    const mieter = [...mieterBox.querySelectorAll(".mieter select")].filter((s) => s.value).map((s) => ({ kontakt_id: +s.value }));
    const mitbewohner = [...mitBox.querySelectorAll(".mit")].map((r) => ({ name: r.querySelector(".n").value, verhaeltnis: r.querySelector(".v").value })).filter((m) => m.name || m.verhaeltnis);
    try { const m = await api("/mietverhaeltnisse", { json: { objekt_id: +obj.value, beginn: beginn.value, ende: ende.value, grundmiete: gm.value, stellplatz: sp.value, kueche: ku.value, nebenkosten_vz: nk.value, kaution: ka.value, mieter, mitbewohner } }); location.hash = "#/mietverhaeltnis/" + m.id; }
    catch (err) { meldung(msg, err.message); }
  } }, fld("Objekt", obj, "voll"), fld("Beginn", beginn), fld("Ende (optional)", ende), fld("Grundmiete €", gm), fld("Stellplatz €", sp), fld("Küche €", ku), fld("Nebenkosten-VZ €", nk), fld("Kaution €", ka),
    h("div", { class: "voll" }, h("strong", {}, "Mieter"), " (gleichberechtigt, je ein Kontakt) ", h("button", { type: "button", class: "sek", onclick: addMieter }, "+ Mieter"), mieterBox),
    h("div", { class: "voll" }, h("strong", {}, "Mitbewohner"), " (Name + Verhältnis, kein Kontakt nötig) ", h("button", { type: "button", class: "sek", onclick: addMit }, "+ Mitbewohner"), mitBox),
    h("div", { class: "voll" }, h("button", { type: "submit" }, "Mietverhältnis anlegen")));
}

async function viewMietverhaeltnis(id) {
  const box = h("div"); rahmen("mehr", box);
  await guard(box, async () => {
    const [m, a, kontakte] = await Promise.all([api("/mietverhaeltnisse/" + id), api(`/mietverhaeltnisse/${id}/abgleich`), api("/kontakte")]);
    const msg = h("div");
    const person = (p) => h("div", { class: "item" }, h("div", { class: "t" }, [h("span", { class: "tag" }, p.rolle), p.name]), h("div", { class: "s" }, [p.verhaeltnis, p.email, p.telefon].filter(Boolean).join(" · ")),
      h("div", { class: "b" }, h("button", { class: "sek", onclick: async () => { const g = prompt(`${p.name} entfernen — Grund:`); if (!g) return; try { await api(`/mietverhaeltnisse/${id}/personen/${p.id}?grund=${encodeURIComponent(g)}`, { method: "DELETE" }); viewMietverhaeltnis(id); } catch (e) { meldung(msg, e.message); } } }, "entfernen")));
    const mk = h("select", {}, opts(kontakte.map((k) => [k.id, k.name]), "", "– Kontakt –"));
    const bn = h("input", { placeholder: "Name" }), bv = h("input", { placeholder: "Verhältnis" });
    const sollZeile = (z) => h("div", { class: "item" }, h("div", { class: "t" }, `${z.periode} ${z.art}`), h("div", { class: "s" }, [h("span", { class: "tag" + (z.mahnreif ? " rot" : z.status === "bezahlt" ? "" : " gelb") }, z.status), `fällig ${fmtD(z.faellig)}`]),
      h("div", { class: "b" }, `${(z.soll_cent / 100).toLocaleString("de-DE", { minimumFractionDigits: 2 })} €`, " ", z.ist_cent === 0 ? h("button", { class: "sek", onclick: async () => {
        const w = prompt("Neuer Betrag in € — oder Prozent mit % (z. B. -10%):"); if (!w) return; const g = prompt("Grund (Pflicht):"); if (!g) return;
        const body = w.trim().endsWith("%") ? { prozent: w.trim().slice(0, -1) } : { betrag: w }; try { await api("/sollstellungen/" + z.id, { method: "PUT", json: { ...body, grund: g } }); viewMietverhaeltnis(id); } catch (e) { meldung(msg, e.message); } } }, "ändern") : null));
    box.replaceChildren(h("a", { href: "#/mehr" }, "← Mehr"), h("h2", {}, `${m.mieter} · ${m.objekt}`),
      h("dl", { class: "kv" }, [["Beginn", fmtD(m.beginn)], ["Ende", fmtD(m.ende) || "offen"], ["Fällig am", m.faellig_tag + ". des Monats"], ["Rückstand (Warnung ab 15.)", (a.warnung_cent / 100).toLocaleString("de-DE", { minimumFractionDigits: 2 }) + " €"]]
        .flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])), msg,
      h("h2", {}, "Personen"), h("div", { class: "liste" }, m.personen.map(person)),
      h("div", { class: "grid" }, fld("Weiterer Mieter", mk), h("div", { class: "voll" }, h("button", { class: "sek", onclick: async () => { try { await api(`/mietverhaeltnisse/${id}/personen`, { json: { rolle: "Mieter", kontakt_id: +mk.value } }); viewMietverhaeltnis(id); } catch (e) { meldung(msg, e.message); } } }, "Mieter hinzufügen")),
        fld("Mitbewohner Name", bn), fld("Verhältnis", bv), h("div", { class: "voll" }, h("button", { class: "sek", onclick: async () => { try { await api(`/mietverhaeltnisse/${id}/personen`, { json: { rolle: "Mitbewohner", name: bn.value, verhaeltnis: bv.value } }); viewMietverhaeltnis(id); } catch (e) { meldung(msg, e.message); } } }, "Mitbewohner hinzufügen"))),
      h("h2", {}, "Soll / Ist"), h("div", { class: "liste" }, a.zeilen.slice(-18).map(sollZeile)));
  });
}
