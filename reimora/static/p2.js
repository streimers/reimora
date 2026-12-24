"use strict";
// Reimora P2 — Tickets, Neue Buchung (Ausgabe / Mieteingang / andere Einnahme). Reine Anzeige/Eingabe; Logik und Beträge liegen im Backend.
// Tickets heißen nur in der Oberfläche so; API und Datenbank behalten „vorgang“.
const lokalHeute = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const fmtD = (s) => (s && /^\d{4}-\d{2}-\d{2}/.test(s)) ? `${s.slice(8, 10)}.${s.slice(5, 7)}.${s.slice(0, 4)}` : (s || "");
const fmtP = (p) => /^\d{4}-\d{2}$/.test(p || "") ? `${p.slice(5)}.${p.slice(0, 4)}` : (p || "");   // Periode/Monat 2026-12 → 12.2026
const fld = (label, el, cls) => h("label", { class: cls || "" }, label, el);
// Dateiauswahl: eigener Knopf mit deutschen Texten statt nativem „Choose File“; jede gewählte Datei steht einzeln darunter (A-086);
// ohne DataTransfer (alte Browser) leert x die ganze Auswahl. texte: { knopf, leer }
const dateiFeld = (label, el, cls, texte = {}) => {
  const knopfText = texte.knopf || (el.multiple ? "Dateien wählen" : "Datei wählen");
  const status = h("span", { class: "datei-status" }, texte.leer || "keine Datei gewählt");
  const liste = h("div", { class: "datei-liste" });
  const sync = () => {
    const dateien = [...(el.files || [])];
    status.hidden = dateien.length > 0;
    liste.replaceChildren(...dateien.map((f, i) =>
      h("span", { class: "datei-chip" }, f.name, h("button", { type: "button", class: "sek datei-leeren", title: "Datei entfernen", "aria-label": `${f.name} entfernen`, onclick: () => entferne(i) }, icon("close")))));
  };
  const entferne = (i) => {
    try { const dt = new DataTransfer(); [...el.files].forEach((f, j) => { if (j !== i) dt.items.add(f); }); el.files = dt.files; }
    catch (_) { el.value = ""; }
    sync();
  };
  el.addEventListener("change", sync); sync();
  return fld(label, h("div", { class: "datei-feld" }, el, h("span", { class: "datei-zeile" }, h("button", { type: "button", class: "datei-knopf", onclick: () => el.click() }, icon("paperclip"), knopfText), status), liste), cls);
};
const opts = (arr, cur, leer) => [leer !== undefined ? h("option", { value: "" }, leer) : null,
  ...arr.map((x) => (Array.isArray(x) ? h("option", { value: x[0], selected: String(x[0]) === String(cur) }, x[1]) : h("option", { value: x, selected: x === cur }, x)))];
const guard = (box, fn) => fn().catch((e) => { if (e.message !== "Anmeldung erforderlich") meldung(box, e.message); });
const fristTag = (v) => v.frist ? h("span", { class: "tag" + (v.frist_status === "überfällig" ? " rot" : v.frist_status === "bald fällig" ? " gelb" : "") },
  `Frist ${fmtD(v.frist)}` + (v.frist_status === "überfällig" ? " · überfällig" : v.frist_status === "bald fällig" ? " · bald" : "")) : null;

async function lade(vid, files, eid) {          // Anhänge/Fotos an ein Ticket hochladen → Dokument-IDs
  const ids = [];
  for (const f of files) {
    const fd = new FormData(); fd.append("datei", f); if (eid) fd.append("eintrag_id", eid);
    const d = await api(`/vorgaenge/${vid}/anhang`, { method: "POST", body: fd }); ids.push(d.id);
  }
  return ids;
}

// Anhang anzeigen; mit `nachLoeschen` zusätzlich Löschknopf (Grund-Abfrage → Datei, Zeile und Verlauf)
function anhangEl(a, nachLoeschen) {
  const el = /^image\/(jpeg|png|webp)$/.test(a.mime)
    ? h("a", { href: `/api/anhaenge/${a.id}`, class: "foto" }, h("img", { src: `/api/anhaenge/${a.id}?inline=1`, alt: a.titel, loading: "lazy" }))
    : h("a", { class: "btn sek", href: `/api/anhaenge/${a.id}` }, icon("paperclip"), h("span", {}, a.dateiname));
  if (!nachLoeschen) return el;
  const meld = h("div");
  return h("div", { class: "anhang" }, el, h("button", { type: "button", class: "sek", title: "Anhang endgültig löschen", onclick: async () => {
    const b = await bestaetigen(`„${a.dateiname}“ löschen?`, { text: "Datei, Zeile und Verlauf werden endgültig entfernt.", grund: true, ok: "Löschen", gefahr: true });
    if (!b) return;
    try { await api("/anhaenge/" + a.id, { method: "DELETE", json: { grund: b.grund } }); nachLoeschen(); } catch (e) { meldung(meld, e.message); }
  } }, icon("trash"), "Endgültig löschen"), meld);
}

// ---------------------------------------------------------------- Tickets
function ticketZeile(v) {
  const erledigt = v.status === "erledigt" || v.status === "geschlossen";
  return h("a", { class: "item ticket-row", href: "#/ticket/" + v.id },
    h("span", { class: "ticket-icon" + (erledigt ? " done" : "") }, icon(erledigt ? "check" : "tickets")),
    h("span", { class: "ticket-main" },
      h("strong", {}, h("span", { class: "ticket-number" }, v.nummer), v.titel),
      h("span", { class: "ticket-meta" },
        h("span", { class: "tag" + (erledigt ? " closed" : " active") }, v.status), fristTag(v),
        v.kategorie ? h("span", { class: "tag" }, v.kategorie) : null, v.tags.map((t) => h("span", { class: "tag" }, "#" + t)),
        v.kontakt ? h("span", { class: "muted" }, v.kontakt) : h("span", { class: "muted" }, "ohne Kontakt"))));
}

// Neues Ticket — Anhang/Foto direkt im selben Schritt (A-094)
function ticketForm(o, kontakte, vorKontakt) {
  const kon = h("select", { name: "kontakt_id" }, opts(kontakte.map((k) => [k.id, `${k.name} (${k.rolle})`]), vorKontakt || "", "– ohne Kontakt –"));
  const titel = h("input", { required: true, placeholder: "z. B. Heizung im Bad kalt" });
  const kat = h("select", {}, opts(o.kategorien, "", "– Kategorie –"));
  const frist = h("input", { type: "date" });
  const tags = h("input", { placeholder: "kommagetrennt, z. B. heizung, akut", list: "taglist" });
  const dl = h("datalist", { id: "taglist" }, o.tags.map((t) => h("option", { value: t.tag })));
  const besch = h("textarea", { rows: 3 });
  const dateien = h("input", { type: "file", multiple: true, accept: "image/*,.pdf,.xlsx" });
  const kamera = h("input", { type: "file", accept: "image/*", capture: "environment" });
  const msg = h("div", { class: "voll" });
  const knopf = h("button", { type: "submit" }, "Ticket anlegen");
  return h("form", { class: "grid", onsubmit: async (e) => {
    e.preventDefault();
    const fd = new FormData();
    fd.append("titel", titel.value); fd.append("kategorie", kat.value); fd.append("frist", frist.value); fd.append("tags", tags.value); fd.append("beschreibung", besch.value);
    if (kon.value) fd.append("kontakt_id", kon.value);
    for (const f of [...kamera.files, ...dateien.files]) fd.append("datei", f);
    knopf.disabled = true;
    try { const v = await api("/vorgaenge", { method: "POST", body: fd }); location.hash = "#/ticket/" + v.id; }
    catch (err) { meldung(msg, err.message); } finally { knopf.disabled = false; }
  } }, fld("Kontakt (Ansprechpartner)", kon, "voll kontakt"), fld("Titel", titel, "voll"), fld("Kategorie", kat), fld("Frist (manuell)", frist),
    fld("Tags", tags, "voll"), dl, fld("Beschreibung", besch, "voll"),
    dateiFeld("Foto aufnehmen (Kamera, nur Handy)", kamera, "nur-touch", { knopf: "Foto aufnehmen", leer: "kein Foto aufgenommen" }), dateiFeld("Dateien/Fotos wählen", dateien),
    h("div", { class: "voll" }, knopf), msg);
}

async function viewTickets() {
  const box = h("div");
  const heute = new Date();
  const meta = `${heute.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" })} · ${heute.toLocaleDateString("de-DE", { month: "long" })}`;
  const aktion = h("a", { class: "title-action", href: "#/tickets?neu=1" }, "Ticket erfassen");
  rahmen("tickets", box, "Tickets", null, aktion, meta);
  await guard(box, async () => {
    const q = hashQuery();    const alle = q.get("alle") === "1", ohne = q.get("ohne") === "1";
    let suchtext = q.get("q") || "";
    const neu = q.get("neu") === "1";
    const listeUrl = (text) => `/vorgaenge?${alle ? "" : "offen=true&"}${text ? "q=" + encodeURIComponent(text) + "&" : ""}${ohne ? "kontakt_id=0" : ""}`;
    const [o, kontakte, liste] = await Promise.all([api("/vorgaenge/optionen"), api("/kontakte"), api(listeUrl(suchtext))]);
    // Mehrfachfilter (U-22/A8): Kategorie und Tag als Häkchen-Liste, UND zwischen den Filtern, ODER innerhalb
    const katSet = new Set(filterWerte(q.get("kategorie"), o.kategorien));
    const tagSet = new Set(filterWerte(q.get("tag"), o.tags.map((t) => t.tag)));
    const params = (p = {}) => { const n = new URLSearchParams({ alle: alle ? "1" : "", ohne: ohne ? "1" : "", q: suchtext, ...p }); if (katSet.size) n.set("kategorie", [...katSet].join(",")); if (tagSet.size) n.set("tag", [...tagSet].join(",")); for (const [k, v] of [...n]) if (!v) n.delete(k); return n; };
    const go = (p) => { location.hash = "#/tickets?" + params(p); };
    const istGefiltert = (v) => (!katSet.size || katSet.has(v.kategorie)) && (!tagSet.size || (v.tags || []).some((t) => tagSet.has(t)));
    const qf = h("input", { type: "search", class: "breit", placeholder: "Tickets durchsuchen …", value: suchtext, autocomplete: "off", "aria-label": "Tickets durchsuchen" });
    const zaehler = h("span", {}, `${liste.length} Einträge`);
    const listeBox = h("div", { class: "liste" });
    const zeige = (l) => { const f = l.filter(istGefiltert);
      listeBox.replaceChildren(f.length ? f.map(ticketZeile) : h("p", { class: "muted pad" }, "Keine Tickets.")); zaehler.textContent = `${f.length} Einträge`; };
    zeige(liste);
    // Live-Suche: 300 ms nach dem letzten Tastendruck; nur die jüngste Antwort zählt, Enter/Knopf suchen sofort
    let nr = 0, timer = null;
    const suche = async () => {
      clearTimeout(timer);
      if (!listeBox.isConnected) return;
      suchtext = qf.value.trim(); const mein = ++nr;
      history.replaceState(null, "", "#/tickets" + (params().size ? "?" + params() : ""));
      listeBox.setAttribute("aria-busy", "true"); zaehler.textContent = "Suche läuft …";
      try { const l = await api(listeUrl(suchtext)); if (mein === nr) zeige(l); }
      catch (e) { if (mein === nr && e.message !== "Anmeldung erforderlich") { listeBox.replaceChildren(h("div", { class: "err" }, e.message)); zaehler.textContent = "Fehler"; } }
      finally { if (mein === nr) listeBox.removeAttribute("aria-busy"); }
    };
    qf.addEventListener("input", () => { clearTimeout(timer); nr++; timer = setTimeout(suche, 300); });   // nr++ sofort: laufende Antworten werden schon beim Tippen verworfen
    // Ein Einstieg: Titel-Aktion „Ticket erfassen“ (?neu=1); ohne Tickets und ohne Suche öffnet das Formular von selbst
    const zeigeForm = neu || (!liste.length && !suchtext && !alle);
    const tform = ticketForm(o, kontakte, q.get("kontakt_id") || "");
    // W3 (A-107): Abbrechen fragt nach, wenn Felder geändert wurden (leeres Formular schließt sofort)
    const abbruchZiel = "#/tickets" + (params().size ? "?" + params() : "");
    const panel = zeigeForm ? h("section", { class: "neu-panel" }, h("div", { class: "listHead" }, h("h2", {}, "Neues Ticket"),
      neu ? abbrechenLink(tform, formSchnappschuss(tform), abbruchZiel) : null), tform) : null;
    box.replaceChildren(
      panel,
      h("form", { class: "row ticket-search", onsubmit: (e) => { e.preventDefault(); suche(); } }, qf, h("button", { type: "submit", class: "sek" }, icon("suche"), "Suchen")),
      h("div", { class: "ticket-filters" },
        h("select", { "aria-label": "Status", onchange: (e) => go({ alle: e.target.value }) }, opts([["", "offene"], ["1", "alle (auch erledigte)"]], alle ? "1" : "")),
        mehrfachFeld("alle Kategorien", o.kategorien.map((k) => [k, k]), katSet, () => go()),
        mehrfachFeld("alle Tags", o.tags.map((t) => [t.tag, `#${t.tag} (${t.anzahl})`]), tagSet, () => go()),
        h("label", { class: "filter-check" }, h("input", { type: "checkbox", checked: ohne, onchange: (e) => go({ ohne: e.target.checked ? "1" : "" }) }), "Ohne Kontakt")),
      h("section", { class: "ticket-section" },
        h("div", { class: "listHead" }, h("h2", {}, alle ? "Alle Tickets" : "Offene Tickets"), zaehler),
        listeBox));
    if (neu) panel?.querySelector("input,select,textarea")?.focus();
  });
}

// Eintrag bearbeiten (U-23/A7): Datum, Zeit, Art, Richtung, Text; Grund Pflicht (landet im Verlauf).
// W3 (A-107): Abbrechen fragt nach, wenn sich ein Feld geändert hat.
function eintragBearbeiten(e, o, neuladen) {
  const msg = h("div");
  const art = h("select", {}, opts(o.arten, e.art)), richt = h("select", {}, opts([["", "–"], ["ein", "eingehend"], ["aus", "ausgehend"]], e.richtung || ""));
  const datum = h("input", { type: "date", required: true, value: e.datum }), zeit = h("input", { type: "time", value: (e.zeit || "").slice(0, 5) });
  const text = h("textarea", { rows: 3 }, e.text || "");
  const grund = h("input", { placeholder: "Grund der Änderung", required: true });
  const form = h("form", { class: "grid", onsubmit: async (ev) => {
    ev.preventDefault();
    try { await api("/eintraege/" + e.id, { method: "PUT", json: { datum: datum.value, zeit: zeit.value, art: art.value, richtung: richt.value, text: text.value, grund: grund.value } }); neuladen(); }
    catch (err) { meldung(msg, err.message); }
  } }, h("div", { class: "voll" }, h("strong", {}, "Eintrag ändern")), fld("Datum", datum), fld("Zeit", zeit), fld("Art", art), fld("Richtung", richt),
    fld("Text", text, "voll"), fld("Grund (Änderungsverlauf)", grund, "voll"),
    h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
      abbrechenPlatz(() => form, neuladen)), msg);
  return form;
}

async function viewTicket(id) {
  const box = h("div"); rahmen("tickets", box, "Ticket", null, null, null, "");   // Detail: kein FAB (U-20/A2)
  await guard(box, async () => {
    const [v, o, kontakte] = await Promise.all([api("/vorgaenge/" + id), api("/vorgaenge/optionen"), api("/kontakte")]);
    const msg = h("div");
    const speichern = async (felder, grund) => { try { await api("/vorgaenge/" + id, { method: "PUT", json: { ...felder, grund } }); viewTicket(id); } catch (e) { meldung(msg, e.message); } };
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
        const ids = await lade(id, [...kamera.files, ...dateien.files]);
        await api(`/vorgaenge/${id}/eintraege`, { json: { art: art.value, richtung: richt.value, datum: datum.value, text: text.value, dokument_ids: ids } });
        viewTicket(id);
      } catch (err) { meldung(emsg, err.message); }
    } }, fld("Art", art), fld("Richtung", richt), fld("Datum", datum), fld("Text", text, "voll"),
      dateiFeld("Foto aufnehmen (Kamera, nur Handy)", kamera, "nur-touch", { knopf: "Foto aufnehmen", leer: "kein Foto aufgenommen" }), dateiFeld("Dateien/Fotos wählen", dateien),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Eintrag speichern")), emsg);
    const imEintrag = new Set(v.eintraege.flatMap((e) => e.anhaenge.map((a) => a.id)));
    const lose = (v.dokumente || []).filter((a) => !imEintrag.has(a.id));
    const neuLaden = () => viewTicket(id);
    box.replaceChildren(h("a", { href: "#/tickets" }, "← Tickets"),
      h("h2", {}, [h("span", { class: "muted" }, v.nummer + " "), v.titel]),
      h("p", {}, h("button", { class: "sek gefahr", type: "button", onclick: () => loesche("vorgang", id, `Ticket ${v.nummer} „${v.titel}“`, () => { location.hash = "#/tickets"; }, msg) }, "Ticket löschen")),
      h("div", { class: "kontaktbox" + (v.kontakt ? "" : " leer") }, h("div", { class: "l" }, "Kontakt"), v.kontakt_id ? h("a", { href: "#/kontakt/" + v.kontakt_id }, v.kontakt) : "ohne Kontakt"),
      h("datalist", { id: "taglist" }, o.tags.map((t) => h("option", { value: t.tag }))),
      h("form", { class: "grid", onsubmit: (e) => e.preventDefault() }, fld("Status (nur von Hand)", status), fld("Kontakt", kon), fld("Frist", frist), fld("Tags", tags),
        v.kategorie ? fld("Kategorie", h("div", {}, v.kategorie)) : null, v.beschreibung ? fld("Beschreibung", h("div", {}, v.beschreibung), "voll") : null),
      fristTag(v) ? h("p", {}, fristTag(v)) : null, msg,
      h("h2", {}, "Verlauf"),
      v.eintraege.length ? h("div", { class: "liste" }, v.eintraege.map((e) => {
        const el = h("div", { class: "item eintrag" },
          h("div", { class: "t" }, [h("span", { class: "tag" }, e.art), e.richtung ? h("span", { class: "tag" }, e.richtung === "ein" ? "← ein" : "→ aus") : null, e.text]),
          h("div", { class: "s" }, `${fmtD(e.datum)} ${e.zeit || ""}`), e.anhaenge.length ? h("div", { class: "anhaenge" }, e.anhaenge.map((a) => anhangEl(a, neuLaden))) : null,
          h("div", { class: "b" }, h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(eintragBearbeiten(e, o, neuLaden)) }, "ändern"), " ",
            h("button", { class: "sek", type: "button", onclick: () => loesche("eintrag", e.id, "Eintrag", neuLaden, msg) }, "Eintrag löschen")));
        return el;
      }))
        : h("p", { class: "muted" }, "Noch keine Einträge."),
      lose.length ? [h("h2", {}, "Weitere Anhänge"), h("div", { class: "anhaenge" }, lose.map((a) => anhangEl(a, neuLaden)))] : null,
      h("h2", {}, "Neuer Eintrag"), eform,
      h("details", {}, h("summary", {}, "Änderungsverlauf"), h("div", { class: "liste" }, v.verlauf.map((x) =>
        h("div", { class: "item" }, h("div", { class: "t" }, x.aktion), h("div", { class: "s" }, [fmtZeit(x.zeit), x.wer, x.grund].filter(Boolean).join(" · ")))))));
  });
}

// ---------------------------------------------------------------- Neue Buchung (einzige Stelle: Ausgabe, Mieteingang, andere Einnahme)
async function viewBuchungNeu(box, schliessen, wiederholen) {
  const kopf = h("div", { class: "listHead" }, h("h2", {}, wiederholen ? "Neue Buchung aus bestehender" : "Neue Buchung"),
    h("button", { type: "button", class: "btn sek", onclick: schliessen }, "Abbrechen"));
  const inhalt = h("div", { class: "booking-form-body" }, h("p", { class: "muted" }, "Formulardaten werden geladen …"));
  box.replaceChildren(kopf, inhalt);
  await guard(inhalt, async () => {
    const [mvs, tickets, vs] = await Promise.all([api("/mietverhaeltnisse"), api("/vorgaenge?offen=true"), api("/zahlungen/vorschlaege")]);
    const ergebnis = h("div");
    const typ = h("select", {}, opts([["ausgabe", "Ausgabe"], ["mieteingang", "Mieteingang"], ["einnahme", "Andere Einnahme"]], mvs.length && hashQuery().get("typ") === "miete" ? "mieteingang" : "ausgabe"));
    const lists = [h("datalist", { id: "vwlist" }, vs.verwendungen.map((x) => h("option", { value: x }))), h("datalist", { id: "emplist" }, vs.empfaenger.map((x) => h("option", { value: x })))];

    // --- Mieteingang
    const mv = h("select", {}, opts(mvs.map((m) => [m.id, `${m.mieter} · ${m.objekt}`])));
    const mdatum = h("input", { type: "date", value: lokalHeute(), required: true });
    const mbetrag = h("input", { inputmode: "decimal", placeholder: "1.480,00", required: true });
    const von = h("input", { placeholder: "optional: z. B. Max M.", list: "emplist" }), mnotiz = h("input", { placeholder: "optional" });
    const mform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const z = await api("/mieteingaenge", { json: { datum: mdatum.value, betrag: mbetrag.value, von: von.value, notiz: mnotiz.value, mietverhaeltnis_id: +mv.value } });
        const zu = z.zuordnung && z.zuordnung.zugeordnet;
        ergebnis.replaceChildren(h("div", { class: "ok" }, `Mieteingang ${z.betrag.replace("-", "")} € gebucht — ${zu ? "automatisch zugeordnet" : "noch nicht zugeordnet (Vorschlag in der Buchung)"}. `,
          h("a", { href: "#/buchung/" + z.id }, "Buchung ansehen")));
        mbetrag.value = ""; von.value = ""; mnotiz.value = "";
      } catch (err) { meldung(ergebnis, err.message); }
    } }, mvs.length > 1 ? fld("Mietverhältnis", mv, "voll") : null, fld("Eingangsdatum", mdatum), fld("Betrag (€)", mbetrag), fld("von", von), fld("Notiz", mnotiz),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Mieteingang buchen")));

    // --- Ausgabe (mit Vorschlägen aus bestehenden Buchungen und „letzte Buchung“)
    const vw = h("input", { required: true, placeholder: "Verwendung", list: "vwlist", autocomplete: "off" }), ab = h("input", { inputmode: "decimal", required: true, placeholder: "89,90" });
    const dr = h("input", { type: "date", value: lokalHeute() }), bez = h("select", {}, opts(["ja", "nein", "n/a"], "nein")), dz = h("input", { type: "date" }), fa = h("input", { type: "date" });
    // A-106 (0.11.0): Kategorien aus der Werteliste — Ausgabe zeigt ausgabe+beide, Einnahme einnahme+beide
    const AKAT = vs.kategorien_ausgabe.length ? vs.kategorien_ausgabe : ["Sonstiges"];
    const kat = h("select", {}, opts(AKAT, AKAT[0]));
    const st = h("select", {}, opts(["Sofort", "AfA Wohnung", "AfA Küche", "Finanzierung", "keine"], "Sofort"));   // U-26/A4: Dropdown gilt, kein Bestätigungshäkchen
    // WEG-Topf: Sören markiert selbst (kein Automatismus); Vorschuss WEG ist Zufluss und braucht keine Markierung
    const wegTopf = h("input", { type: "checkbox" });
    const wegZeile = h("label", { class: "voll check" }, wegTopf, " mindert WEG-Topf (Betrag = Ihr Anteil, den die WEG mitteilt)");
    const vorschussHinweis = h("div", { class: "hinweis voll", hidden: true }, "Vorschuss WEG: Zufluss an die WEG, steuerlich „keine“ und in keiner Kostensumme. Die Rückzahlung buchen Sie als „Andere Einnahme“ mit derselben Kategorie.");
    const vorschussText = katTextFuer("vorschuss_weg") || "Vorschuss WEG";   // umbenannt? Text kommt aus der Werteliste
    // 0.12.0: „Erhaltungsrücklage verbraucht“ — Sofort/n/a, mindert den Rücklage-Bestand (kein Geldabfluss);
    // Datum der Verausgabung laut WEG-Mitteilung gehört ins Feld „Datum Rechnung“ (nur Erhaltungsmaßnahmen)
    const verbrauchText = katTextFuer("ruecklage_verbraucht") || "Erhaltungsrücklage verbraucht";
    const verbrauchHinweis = h("div", { class: "hinweis voll", hidden: true }, "Erhaltungsrücklage verbraucht: mindert den Rücklage-Bestand, kein Geldabfluss (bezahlt n/a, kein Zahlungsdatum). Nur Erhaltungsmaßnahmen, als „Datum Rechnung“ das Datum der Verausgabung laut WEG-Mitteilung angeben.");
    const katPruefen = () => {
      const v = kat.value === vorschussText, rv = kat.value === verbrauchText;
      vorschussHinweis.hidden = !v; verbrauchHinweis.hidden = !rv; wegZeile.hidden = v || rv;
      if (v) { wegTopf.checked = false; st.value = "keine"; bez.value = "nein"; }
      else if (rv) { st.value = "Sofort"; bez.value = "n/a"; dz.value = ""; }
      else {
        if (st.value === "keine" && kat.dataset.vorher === vorschussText) st.value = "Sofort";
        if (kat.dataset.vorher === verbrauchText && bez.value === "n/a") bez.value = "nein";   // n/a gilt nur für den Verbrauch
      }
      kat.dataset.vorher = kat.value;
    };
    kat.addEventListener("change", katPruefen);
    const emp = h("input", { list: "emplist", autocomplete: "off" }), rnr = h("input"), vg = h("select", {}, opts(tickets.map((v) => [v.id, `${v.nummer} ${v.titel}`]), "", "– ohne Ticket –"));
    const beleg = h("input", { type: "file", accept: "image/*,.pdf" });
    const vorlage = h("div", { class: "hinweis voll", hidden: true });
    const setze = (sel, wert) => { if (wert && [...sel.options].some((o) => o.value === wert)) sel.value = wert; };
    // Felder, die von Hand geändert wurden: werden von Vorlagen nicht ungefragt überschrieben (programmatische Änderungen lösen kein Ereignis aus)
    const angefasst = new Set();
    for (const [name, el] of [["Verwendung", vw], ["Kategorie", kat], ["Steuerart", st], ["Empfänger", emp]]) { const merke = () => angefasst.add(name); el.addEventListener("input", merke); el.addEventListener("change", merke); }
    const vorlagenSelect = h("select", { "aria-label": "Vorlage: bestehende Buchung wählen" }, opts(vs.verwendungen, "", "– keine Vorlage –"));
    const uebernehmen = (x, text, schonend = false) => {
      const frei = (name) => !schonend || !angefasst.has(name);
      if (x.verwendung && !schonend) vw.value = x.verwendung;
      if (frei("Kategorie")) setze(kat, x.kategorie);
      if (frei("Steuerart")) setze(st, x.steuerart);
      if (x.empfaenger && frei("Empfänger")) emp.value = x.empfaenger;
      if (text) { vorlage.hidden = false; vorlage.replaceChildren(text, " ", h("button", { type: "button", class: "sek", onclick: () => {
        // U-25/A3: „Vorlage leeren" stellt den Ausgangszustand des leeren Formulars wieder her
        vw.value = ""; emp.value = ""; setze(kat, AKAT[0]); st.value = "Sofort"; katPruefen(); angefasst.clear(); vorlage.hidden = true;
      } }, "Vorlage leeren")); }
    };
    if (vs.letzte) uebernehmen(vs.letzte, `Vorbelegt aus der letzten Ausgabe „${vs.letzte.verwendung}“ (${vs.letzte.betrag} €) — Datum und Betrag eintragen.`);
    // Vorlage wählen: Verwendung, Empfänger, Kategorie, Steuerart (nie Betrag/Datum); bereits Getipptes nur nach Rückfrage überschreiben
    vorlagenSelect.addEventListener("change", async () => {
      const name = vorlagenSelect.value, x = vs.vorlagen[name];
      if (!name || !x) return;
      if (angefasst.size && !await bestaetigen("Vorlage übernehmen?", { text: "Bereits eingegebene Werte (" + [...angefasst].join(", ") + ") durch die Vorlage ersetzen?", ok: "Ersetzen", anker: vorlagenSelect })) { vorlagenSelect.value = ""; return; }
      uebernehmen({ ...x, verwendung: name }, `Vorlage „${name}“ übernommen — Betrag und Datum bitte selbst eintragen.`);
      angefasst.clear();
    });
    vw.addEventListener("input", () => { const x = vs.vorlagen[vw.value]; if (x) uebernehmen({ ...x, verwendung: vw.value }, null, true); });   // exakte Verwendung getippt → nur noch leere/unberührte Felder vorbelegen
    const aform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const body = { verwendung: vw.value, betrag: ab.value, datum_rechnung: dr.value, bezahlt: bez.value, datum_zahlung: dz.value, faellig: fa.value,
          kategorie: kat.value, steuerart: st.value, empfaenger: emp.value, rechnungsnr: rnr.value };
        if (wegTopf.checked && kat.value !== vorschussText) body.weg_topf = true;
        if (vg.value) body.vorgang_id = +vg.value;
        const z = await api("/ausgaben", { json: body });
        if (beleg.files[0]) { const fd = new FormData(); fd.append("datei", beleg.files[0]); await api(`/zahlungen/${z.id}/beleg`, { method: "POST", body: fd }); }
        ergebnis.replaceChildren(h("div", { class: "ok" }, `Ausgabe ${z.betrag} € gebucht (${z.steuerart}${z.steuerjahr ? ", Steuerjahr " + z.steuerjahr : ", offen"}). `, h("a", { href: "#/buchung/" + z.id }, "Buchung ansehen")),
          z.steuerjahr_hinweis ? steuerjahrWahl(z) : null);
        ab.value = ""; wegTopf.checked = false; beleg.value = ""; beleg.dispatchEvent(new Event("change"));
      } catch (err) { meldung(ergebnis, err.message); }
    } }, vorlage, fld("Vorlage: bestehende Buchung wählen", vorlagenSelect, "voll"), fld("Verwendung", vw, "voll"), fld("Betrag (€)", ab), fld("Datum Rechnung", dr), fld("bezahlt?", bez), fld("Zahlungsdatum (bei bezahlt)", dz), fld("Fälligkeit (bei offen)", fa),
      fld("Kategorie", kat), fld("Steuerart", st, "steuer"), vorschussHinweis, verbrauchHinweis, wegZeile,
      fld("Empfänger", emp), fld("Rechnungsnr.", rnr), fld("Ticket (optional)", vg, "voll"), dateiFeld("Beleg (PDF/Foto, optional)", beleg, "voll", { knopf: "Beleg wählen", leer: "kein Beleg gewählt" }),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Ausgabe buchen")));

    // --- andere Einnahme (z. B. Darlehensrückfluss)
    const ev = h("input", { required: true, placeholder: "Verwendung", list: "vwlist" }), eb = h("input", { inputmode: "decimal", required: true }), ed = h("input", { type: "date", value: lokalHeute(), required: true });
    // „Andere Einnahme“ ohne Miete (Miete hat ihr eigenes Formular); Texte aus der Werteliste
    const EKAT = vs.kategorien_einnahme.filter((k) => k !== vs.miete_kategorie);
    const ekat = h("select", {}, opts(EKAT.length ? EKAT : vs.kategorien_einnahme, EKAT[0] || vs.kategorien_einnahme[0])), eq = h("input", { placeholder: "optional: Quelle / Konto" }), en = h("input", { placeholder: "optional" });
    const ehinweis = h("div", { class: "hinweis voll", hidden: true }, "Rückzahlung des Vorschusses WEG: wird nicht als Minderung markiert, der Topf sinkt um den Betrag.");
    ekat.addEventListener("change", () => { ehinweis.hidden = ekat.value !== vorschussText; });
    const eform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const z = await api("/zahlungen", { json: { richtung: "Einnahme", verwendung: ev.value, betrag: eb.value, datum_zahlung: ed.value, bezahlt: "ja", kategorie: ekat.value, quelle: eq.value, notiz: en.value } });
        ergebnis.replaceChildren(h("div", { class: "ok" }, `Einnahme ${z.betrag.replace("-", "")} € gebucht. `, h("a", { href: "#/buchung/" + z.id }, "Buchung ansehen")));
        ev.value = ""; eb.value = ""; eq.value = ""; en.value = "";
      } catch (err) { meldung(ergebnis, err.message); }
    } }, fld("Verwendung", ev, "voll"), fld("Betrag (€)", eb), fld("Datum", ed), fld("Kategorie", ekat), ehinweis, fld("Quelle", eq), fld("Notiz", en, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Einnahme buchen")));

    const formen = { ausgabe: aform, mieteingang: mvs.length ? mform : h("p", { class: "muted" }, "Zuerst unter Daten Objekt, Kontakt und Mietverhältnis anlegen."), einnahme: eform };
    const zeige = () => { for (const [k, f] of Object.entries(formen)) f.hidden = k !== typ.value; };
    typ.addEventListener("change", zeige);
    if (wiederholen) {
      const quelle = await api("/zahlungen/" + encodeURIComponent(wiederholen));
      const betrag = String(quelle.betrag || "").replace(/^-/, "");
      if (quelle.richtung === "Einnahme" && quelle.mietverhaeltnis_id) {
        typ.value = "mieteingang"; setze(mv, String(quelle.mietverhaeltnis_id));
        mbetrag.value = betrag; mdatum.value = lokalHeute(); von.value = quelle.empfaenger || ""; mnotiz.value = quelle.notiz || "";
      } else if (quelle.richtung === "Einnahme") {
        typ.value = "einnahme"; ev.value = quelle.verwendung || ""; eb.value = betrag; ed.value = lokalHeute();
        setze(ekat, quelle.kategorie); eq.value = quelle.quelle || ""; en.value = quelle.notiz || "";
      } else {
        typ.value = "ausgabe"; vw.value = quelle.verwendung || ""; ab.value = betrag; dr.value = lokalHeute();
        bez.value = "nein"; dz.value = ""; fa.value = quelle.faellig || "";
        setze(kat, quelle.kategorie); setze(st, quelle.steuerart); katPruefen(); emp.value = quelle.empfaenger || ""; rnr.value = quelle.rechnungsnr || "";
      }
      vorlage.hidden = false;
      vorlage.replaceChildren(`Vorbelegt aus „${quelle.verwendung || quelle.kategorie}“. Datum und Zahlungsstatus bitte prüfen.`);
    }
    zeige();
    inhalt.replaceChildren(h("div", { class: "grid-kopf" }, fld("Art der Buchung", typ)), lists, ...Object.values(formen), ergebnis);
  });
}

function steuerjahrWahl(z) {   // 10-Tage-Regel (§ 11 Abs. 1 Satz 2): Text aus dem Backend, Entscheidung per Hand
  const h2 = z.steuerjahr_hinweis; const m = h("div");
  const setze = async (j) => { try { await api("/zahlungen/" + z.id, { method: "PUT", json: { steuerjahr: j, grund: `Steuerjahr bewusst auf ${j} gesetzt (10-Tage-Regel)` } }); meldung(m, `Steuerjahr ${j} gespeichert.`, "ok"); } catch (e) { meldung(m, e.message); } };
  return h("div", { class: "warnbox" }, h2.hinweis, h("div", { class: "row" },
    h("button", { class: "sek", onclick: () => setze(h2.alternative) }, `Vorschlag ${h2.alternative} übernehmen`),
    h("button", { class: "sek", onclick: () => setze(h2.standard) }, `Beim Zahlungsjahr ${h2.standard} bleiben`)), m);
}

