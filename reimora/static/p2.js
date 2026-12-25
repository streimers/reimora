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
  const aktion = h("a", { class: "title-action", href: "#/tickets?neu=1" }, "Ticket erfassen");
  rahmen("tickets", box, "Tickets", null, aktion, "Vorgänge, Fristen und Aufgaben rund um die Wohnung");
  await guard(box, async () => {
    const q = hashQuery();    const alle = q.get("alle") === "1";
    let suchtext = q.get("q") || "";
    const neu = q.get("neu") === "1";
    // 0.13.0-Fix 5: Kontakt-IDs + „ohne“ von Hand parsen — filterWerte() mit leerer Erlaubt-Liste
    // würde jeden Wert (auch „ohne“) wegwerfen und der Filter würde nie greifen
    const kontaktFilter = new Set((q.get("kontakt") || "").split(",").map((s) => s.trim()).filter(Boolean));
    const ohne = kontaktFilter.has("ohne");
    // 0.13.0-Fix 5: „ohne Kontakt“ nur serverseitig filtern, wenn es allein gewählt ist —
    // bei Mischungen (Kontakte + ohne) lädt der Server alles und der Filter läuft clientseitig (istGefiltert)
    const nurOhne = ohne && kontaktFilter.size === 1;
    const listeUrl = (text) => `/vorgaenge?${alle ? "" : "offen=true&"}${text ? "q=" + encodeURIComponent(text) + "&" : ""}${nurOhne ? "kontakt_id=0" : ""}`;
    const [o, kontakte, liste] = await Promise.all([api("/vorgaenge/optionen"), api("/kontakte"), api(listeUrl(suchtext))]);
    // Mehrfachfilter (U-22/A8): Kategorie und Tag als Häkchen-Liste, UND zwischen den Filtern, ODER innerhalb
    const katSet = new Set(filterWerte(q.get("kategorie"), o.kategorien));
    const tagSet = new Set(filterWerte(q.get("tag"), o.tags.map((t) => t.tag)));
    const params = (p = {}) => { const n = new URLSearchParams({ alle: alle ? "1" : "", q: suchtext, ...p }); if (katSet.size) n.set("kategorie", [...katSet].join(",")); if (tagSet.size) n.set("tag", [...tagSet].join(",")); if (kontaktFilter.size) n.set("kontakt", [...kontaktFilter].join(",")); for (const [k, v] of [...n]) if (!v) n.delete(k); return n; };
    const go = (p) => { location.hash = "#/tickets?" + params(p); };
    const istGefiltert = (v) => (!katSet.size || katSet.has(v.kategorie)) && (!tagSet.size || (v.tags || []).some((t) => tagSet.has(t)))
      && (!kontaktFilter.size || (ohne && !v.kontakt_id) || kontaktFilter.has(String(v.kontakt_id)));
    const qf = h("input", { type: "search", class: "breit", placeholder: "Tickets durchsuchen …", value: suchtext, autocomplete: "off", "aria-label": "Tickets durchsuchen" });
    const zaehler = h("span", {}, `${liste.length} Einträge`);
    const listeBox = h("div", { class: "liste" });
    const zeige = (l) => { const f = l.filter(istGefiltert);
      listeBox.replaceChildren(f.length ? f.map(ticketZeile) : h("p", { class: "muted pad" }, "Keine Tickets.")); zaehler.textContent = `${f.length} Einträge`; };
    zeige(liste);
    // Live-Suche: 300 ms nach dem letzten Tastendruck; nur die jüngste Antwort zählt (0.13.0: kein Suchknopf mehr)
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
      h("form", { class: "row ticket-search", onsubmit: (e) => { e.preventDefault(); suche(); } }, qf),
      h("div", { class: "ticket-filters" },
        h("select", { "aria-label": "Status", onchange: (e) => go({ alle: e.target.value }) }, opts([["", "offene"], ["1", "alle (auch erledigte)"]], alle ? "1" : "")),
        mehrfachFeld("alle Kategorien", o.kategorien.map((k) => [k, k]), katSet, () => go()),
        mehrfachFeld("alle Tags", o.tags.map((t) => [t.tag, `#${t.tag} (${t.anzahl})`]), tagSet, () => go()),
        mehrfachFeld("alle Kontakte", [...kontakte.map((k) => [String(k.id), k.name]), ["ohne", "ohne Kontakt"]], kontaktFilter, () => go())),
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
  const box = h("div"); rahmen("tickets", box, "Ticket", null, null, "…", "");   // Titel/Untertitel kommen unten (0.13.0)
  await guard(box, async () => {
    const [v, o, kontakte] = await Promise.all([api("/vorgaenge/" + id), api("/vorgaenge/optionen"), api("/kontakte")]);
    // 0.13.0: Detailseite — Titel = Ticket-Titel, Untertitel = Kategorie · Status (keine Dopplung, keine Kontakt-Karte)
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = v.titel;
    if (unterEl) unterEl.textContent = [v.kategorie, v.status].filter(Boolean).join(" · ");
    const msg = h("div");
    const speichern = async (felder, grund) => { try { await api("/vorgaenge/" + id, { method: "PUT", json: { ...felder, grund } }); viewTicket(id); } catch (e) { meldung(msg, e.message); } };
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
    // 0.13.0: Aktionszeile „Bearbeiten“ — Titel, Kategorie, Status, Kontakt, Frist, Tags, Beschreibung
    // und Anhänge (hinzufügen und löschen) in einem Formular; Begründung optional
    const bt = h("input", { value: v.titel, required: true });
    const bk = h("select", {}, opts(o.kategorien, v.kategorie, "– ohne Kategorie –"));
    const bs = h("select", {}, opts(o.status, v.status));
    const bkon = h("select", {}, opts(kontakte.map((k) => [k.id, `${k.name} (${k.rolle})`]), v.kontakt_id || "", "– ohne Kontakt –"));
    const bf = h("input", { type: "date", value: v.frist || "" });
    const btags = h("input", { value: v.tags.join(", "), list: "taglist" });
    const bbesch = h("textarea", { rows: 3 }, v.beschreibung || "");
    const bhoch = h("input", { type: "file", multiple: true, accept: "image/*,.pdf,.xlsx" });
    const bgrund = h("input", { placeholder: "optional: Grund der Änderung" });
    const anhangListe = h("div", { class: "anhaenge" });
    const zeigeAnhaenge = () => {
      anhangListe.replaceChildren(...[...v.eintraege.flatMap((e) => e.anhaenge), ...lose].map((a) =>
        h("div", { class: "anhang" }, anhangEl(a), h("button", { type: "button", class: "sek", onclick: async () => {
          const b = await bestaetigen(`„${a.dateiname}“ löschen?`, { text: "Datei, Zeile und Verlauf werden endgültig entfernt.", ok: "Löschen", gefahr: true });
          if (!b) return;
          try { await api("/anhaenge/" + a.id, { method: "DELETE", json: { grund: b.grund || "Anhang im Bearbeiten entfernt" } }); viewTicket(id); } catch (e) { meldung(msg, e.message); }
        } }, icon("trash"), "löschen"))));
    };
    zeigeAnhaenge();
    const bearbForm = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        await api("/vorgaenge/" + id, { method: "PUT", json: { titel: bt.value, kategorie: bk.value, status: bs.value, kontakt_id: bkon.value || null,
          frist: bf.value || null, tags: btags.value, beschreibung: bbesch.value, grund: bgrund.value } });
        for (const f of [...bhoch.files]) await lade(id, [f]);
        viewTicket(id);
      } catch (err) { meldung(msg, err.message); }
    } }, fld("Titel", bt, "voll"), fld("Kategorie", bk), fld("Status (nur von Hand)", bs), fld("Kontakt", bkon),
      fld("Frist", bf), fld("Tags", btags, "voll"), fld("Beschreibung", bbesch, "voll"),
      dateiFeld("Anhang hinzufügen", bhoch, "voll", { knopf: "Datei wählen", leer: "keine neue Datei gewählt" }),
      anhangListe, fld("Grund (Änderungsverlauf)", bgrund, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
        abbrechenPlatz(() => bearbForm, () => bearbForm.closest("details")?.removeAttribute("open"))), msg);
    box.replaceChildren(h("a", { href: "#/tickets" }, "← Tickets"),
      h("dl", { class: "kv" }, [["Nummer", v.nummer], ["Status", v.status], ["Kontakt", v.kontakt_id ? h("a", { href: "#/kontakt/" + v.kontakt_id }, v.kontakt) : "ohne Kontakt"],
        ["Frist", v.frist ? h("span", { class: "tag" + (v.frist_status === "überfällig" ? " rot" : v.frist_status === "bald fällig" ? " gelb" : "") }, fmtD(v.frist) + (v.frist_status === "überfällig" ? " · überfällig" : v.frist_status === "bald fällig" ? " · bald" : "")) : null],
        ["Tags", v.tags.length ? v.tags.map((t) => "#" + t).join(", ") : null],
        ["Kategorie", v.kategorie], ["Beschreibung", v.beschreibung]]
        .filter(([, x]) => x !== null && x !== undefined && x !== "").flatMap(([k, x]) => [h("dt", {}, k), h("dd", {}, x)])),
      h("datalist", { id: "taglist" }, o.tags.map((t) => h("option", { value: t.tag }))),
      h("details", { class: "aktion" }, h("summary", {}, "Bearbeiten"), bearbForm),
      msg,
      h("h2", {}, "Verlauf"),
      v.eintraege.length ? h("div", { class: "liste" }, v.eintraege.map((e) => {
        const el = h("div", { class: "item eintrag" },
          h("div", { class: "t" }, [h("span", { class: "tag" }, e.art), e.richtung ? h("span", { class: "tag" }, e.richtung === "ein" ? "← ein" : "→ aus") : null, e.text]),
          h("div", { class: "s" }, `${fmtD(e.datum)} ${e.zeit || ""}`), e.anhaenge.length ? h("div", { class: "anhaenge" }, e.anhaenge.map((a) => anhangEl(a))) : null,
          h("div", { class: "b" }, h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(eintragBearbeiten(e, o, neuLaden)) }, "ändern"), " ",
            h("button", { class: "sek", type: "button", onclick: () => loesche("eintrag", e.id, "Eintrag", neuLaden, msg) }, "Eintrag löschen")));
        return el;
      }))
        : h("p", { class: "muted" }, "Noch keine Einträge."),
      h("h2", {}, "Neuer Eintrag"), eform,
      h("details", {}, h("summary", {}, "Änderungsverlauf"), h("div", { class: "liste" }, v.verlauf.map((x) =>
        h("div", { class: "item" }, h("div", { class: "t" }, x.aktion), h("div", { class: "s" }, [fmtZeit(x.zeit), x.wer, x.grund].filter(Boolean).join(" · ")))))),
      h("p", {}, h("button", { class: "sek gefahr", type: "button", onclick: () => loesche("vorgang", id, `Ticket ${v.nummer} „${v.titel}“`, () => { location.hash = "#/tickets"; }, msg) }, "Ticket löschen")));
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
    let letzteVorlage = null;
    const typ = h("select", {}, opts([["ausgabe", "Ausgabe"], ["mieteingang", "Mieteingang"], ["einnahme", "Einnahme"]], mvs.length && hashQuery().get("typ") === "miete" ? "mieteingang" : "ausgabe"));
    const lists = [h("datalist", { id: "vwlist" }, vs.verwendungen.map((x) => h("option", { value: x }))), h("datalist", { id: "emplist" }, vs.empfaenger.map((x) => h("option", { value: x })))];

    // --- Mieteingang (0.13.0): eine Maske — Mietverhältnis vorausgewählt, Monat aktuell, vier Soll-Positionen;
    // bucht über denselben Weg wie „Mieteingang bestätigen“ (/mieteingang/bestaetigen)
    const mv = h("select", {}, opts(mvs.map((m) => [m.id, `${m.mieter} · ${m.objekt}`])));
    // 0.13.0-Fix 8: Startmonat = max(heute, Vertragsbeginn) — bei Vertragsbeginn 2027 nicht 2026-12 laden
    const heutemonat = lokalHeute().slice(0, 7);
    const startMonatVon = (m) => { const b = ((m || {}).beginn || "").slice(0, 7); return b && b > heutemonat ? b : heutemonat; };
    const mperiode = h("input", { type: "month", value: mvs.length ? startMonatVon(mvs[0]) : heutemonat, required: true });
    const mdatum = h("input", { type: "date", value: lokalHeute(), required: true });
    const mnotiz = h("input", { placeholder: "optional" });
    const mposBox = h("div", { class: "voll liste" });
    let mpositionen = [];
    const ladeMonat = async () => {
      if (!mv.value || !mperiode.value) { mposBox.replaceChildren(); mpositionen = []; return; }
      try {
        const m = await api(`/mieteingang/${mv.value}/${mperiode.value}`);
        mpositionen = m.positionen.map((p) => {
          const haken = h("input", { type: "checkbox", checked: true });
          const gezahlt = h("input", { inputmode: "decimal", value: centEingabe(p.soll_cent) });
          // Nachtrag 4 (25.12.): je Position „Differenz akzeptieren“ + Grund, wie „Mieteingang bestätigen“ (p6)
          const akzeptiert = h("input", { type: "checkbox" });
          const pgrund = h("input", { placeholder: "Grund (Pflicht bei Abweichung)" });
          return { p, haken, gezahlt, akzeptiert, pgrund };
        });
        mposBox.replaceChildren(...mpositionen.map((x) => h("div", { class: "item" },
          h("div", { class: "t" }, h("label", { class: "check" }, x.haken, ` ${x.p.art} — Soll ${euro(x.p.soll_cent)}`)),
          h("div", { class: "s" }, x.p.ist_cent ? `bereits zugeordnet: ${euro(x.p.ist_cent)} · Rest ${euro(x.p.rest_cent)}` : `fällig ${fmtD(x.p.faellig)}`),
          h("div", { class: "b" }, fld("gezahlt € (gesamt)", x.gezahlt), " ",
            h("label", { class: "check" }, x.akzeptiert, " Differenz akzeptieren (Soll = gezahlt)"), " ", fld("", x.pgrund)))));
      } catch (err) {
        mpositionen = [];
        mposBox.replaceChildren();      // Fix-Runde 3: alte Positionszeilen raus (auch bei anderen Fehlern)
        // 0.13.0-Fix 8 (Sören 25.12.): „Keine Soll-Zeilen für {Monat}“ ist kein Fehler — grauer Hinweis
        if (/^Keine Soll-Zeilen/.test(err.message)) mposBox.replaceChildren(h("p", { class: "muted" }, err.message));
        else meldung(ergebnis, err.message);
      }
    };
    mv.addEventListener("change", () => {           // Mietverhältnis gewechselt → Startmonat neu setzen, dann laden
      mperiode.value = startMonatVon(mvs.find((m) => String(m.id) === mv.value));
      ladeMonat();
    });
    mperiode.addEventListener("change", ladeMonat);
    const mform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const r = await api("/mieteingang/bestaetigen", { json: { mietverhaeltnis_id: +mv.value, periode: mperiode.value,
          datum: mdatum.value, notiz: mnotiz.value, positionen: mpositionen.map((x) => ({ sollstellung_id: x.p.id, haken: x.haken.checked, betrag: x.gezahlt.value,
            akzeptiert: x.akzeptiert.checked ? 1 : 0, grund: x.pgrund.value })) } });   // Nachtrag 4: akzeptiert + grund wie p6
        const zu = r.zuordnungen;
        ergebnis.replaceChildren(h("div", { class: "ok" }, `Mieteingang ${r.betrag.replace("-", "")} € gebucht — ${zu} Zuordnung(en). ${r.offen ? "Rest bleibt offen (Teilzahlung)." : "Monat vollständig bezahlt."} `,
          h("a", { href: "#/buchung/" + r.id }, "Buchung ansehen")));
        ladeMonat();
      } catch (err) { meldung(ergebnis, err.message); }
    } }, mvs.length > 1 ? fld("Mietverhältnis", mv, "voll") : null, fld("Monat", mperiode), fld("Zahlungseingang am", mdatum),
      mposBox, fld("Notiz / Grund (optional)", mnotiz, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Mieteingang buchen")));

    // --- Ausgabe (mit Vorschlägen aus bestehenden Buchungen und „letzte Buchung“)
    const vw = h("input", { required: true, placeholder: "Verwendung", list: "vwlist", autocomplete: "off" }), ab = h("input", { inputmode: "decimal", required: true, placeholder: "89,90" });
    const dr = h("input", { type: "date", value: lokalHeute(), required: true }), bez = h("select", {}, opts(["ja", "nein", "n/a"], "nein")), dz = h("input", { type: "date" }), fa = h("input", { type: "date" });
    // A-106 (0.11.0): Kategorien aus der Werteliste — Ausgabe zeigt ausgabe+beide, Einnahme einnahme+beide
    const AKAT = vs.kategorien_ausgabe.length ? vs.kategorien_ausgabe : ["Sonstiges"];
    const kat = h("select", { required: true }, opts(AKAT, "", "– bitte wählen –"));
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
    const an = h("input", { placeholder: "optional" });   // 0.13.0-Fix 6: Notizfeld der Ausgabe (Vorlagen-Notiz landete vorher im Einnahme-Feld)
    const beleg = h("input", { type: "file", accept: "image/*,.pdf" });
    const vorlage = h("div", { class: "hinweis voll", hidden: true });
    const setze = (sel, wert) => { if (wert && [...sel.options].some((o) => o.value === wert)) sel.value = wert; };
    // Felder, die von Hand geändert wurden: werden von Vorlagen nicht ungefragt überschrieben (programmatische Änderungen lösen kein Ereignis aus)
    const angefasst = new Set();
    for (const [name, el] of [["Verwendung", vw], ["Kategorie", kat], ["Steuerart", st], ["Empfänger", emp], ["Notiz", an]]) { const merke = () => angefasst.add(name); el.addEventListener("input", merke); el.addEventListener("change", merke); }
    const vorlagenSelect = h("select", { "aria-label": "Vorlage: bestehende Buchung wählen" }, opts(vs.verwendungen, "", "– keine Vorlage –"));
    const uebernehmen = (x, text, schonend = false) => {
      const frei = (name) => !schonend || !angefasst.has(name);
      if (x.verwendung && !schonend) vw.value = x.verwendung;
      if (frei("Kategorie")) setze(kat, x.kategorie);
      if (frei("Steuerart")) setze(st, x.steuerart);
      if (x.empfaenger && frei("Empfänger")) emp.value = x.empfaenger;
      // 0.13.0: Vorlagen belegen alle Details vor — auch Betrag, Rechnungsnr., WEG-Topf und Notiz
      // (nie Datum/bezahlt/Fälligkeit/Zahlungsdatum)
      if (x.betrag && frei("Betrag")) ab.value = x.betrag.replace("-", "");
      if (x.rechnungsnr && frei("Rechnungsnr.")) rnr.value = x.rechnungsnr;
      if (x.notiz && frei("Notiz")) an.value = x.notiz;   // 0.13.0-Fix 6: Notiz der Ausgabe
      if (frei("WEG-Topf")) wegTopf.checked = !!x.weg_topf;
      if (text) { vorlage.hidden = false; vorlage.replaceChildren(text, " ", h("button", { type: "button", class: "sek", onclick: () => {
        // 0.13.0: „Vorlage leeren“ leert alles — Kategorie zurück auf „– bitte wählen –“, Steuerart bleibt Default „Sofort“
        vw.value = ""; emp.value = ""; ab.value = ""; rnr.value = ""; an.value = ""; kat.value = ""; st.value = "Sofort";
        wegTopf.checked = false; katPruefen(); angefasst.clear(); vorlage.hidden = true;
      } }, "Vorlage leeren")); }
    };
    if (vs.letzte) letzteVorlage = vs.letzte;   // erst anwenden, wenn alle Felder (inkl. Notiz) existieren
    // Vorlage wählen: belegt alle Details vor; bereits Getipptes nur nach Rückfrage überschreiben
    vorlagenSelect.addEventListener("change", async () => {
      const name = vorlagenSelect.value, x = vs.vorlagen[name];
      if (!name || !x) return;
      if (angefasst.size && !await bestaetigen("Vorlage übernehmen?", { text: "Bereits eingegebene Werte (" + [...angefasst].join(", ") + ") durch die Vorlage ersetzen?", ok: "Ersetzen", anker: vorlagenSelect })) { vorlagenSelect.value = ""; return; }
      uebernehmen({ ...x, verwendung: name }, `Vorlage „${name}“ übernommen — Datum und Zahlungsstatus bitte selbst prüfen.`);
      angefasst.clear();
    });
    vw.addEventListener("input", () => { const x = vs.vorlagen[vw.value]; if (x) uebernehmen({ ...x, verwendung: vw.value }, null, true); });   // exakte Verwendung getippt → nur noch leere/unberührte Felder vorbelegen
    const aform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const body = { verwendung: vw.value, betrag: ab.value, datum_rechnung: dr.value, bezahlt: bez.value, datum_zahlung: dz.value, faellig: fa.value,
          kategorie: kat.value, steuerart: st.value, empfaenger: emp.value, rechnungsnr: rnr.value, notiz: an.value };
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
      fld("Empfänger", emp), fld("Rechnungsnr.", rnr), fld("Notiz", an, "voll"), fld("Ticket (optional)", vg, "voll"), dateiFeld("Beleg (PDF/Foto, optional)", beleg, "voll", { knopf: "Beleg wählen", leer: "kein Beleg gewählt" }),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Ausgabe buchen")));

    // --- Einnahme (0.13.0): ohne Darlehensrückfluss/Miete im Formular; Vorschuss WEG wählbar (Rückzahlung, mindert Topf)
    const ev = h("input", { required: true, placeholder: "Verwendung", list: "vwlist" }), eb = h("input", { inputmode: "decimal", required: true }), ed = h("input", { type: "date", value: lokalHeute(), required: true });
    // Miete hat ihr eigenes Formular; Darlehensrückfluss und Erhaltungsrücklage sind raus (0.13.0)
    const ekatRaus = new Set([vs.miete_kategorie, katTextFuer("darlehensrueckfluss")].filter(Boolean));
    const EKAT = vs.kategorien_einnahme.filter((k) => !ekatRaus.has(k));
    const ekat = h("select", { required: true }, opts(EKAT.length ? EKAT : vs.kategorien_einnahme, "", "– bitte wählen –")), eq = h("input", { placeholder: "optional: Quelle / Konto" }), en2 = h("input", { placeholder: "optional" });   // Fix 9: Kategorie Pflichtfeld wie bei der Ausgabe
    const eweg = h("input", { type: "checkbox" });
    // 0.13.0: Hinweis „nicht steuerrelevant“ beim Wählen der Kategorie (gleiche Stelle in allen Einnahme-Masken)
    const ekatInfo = (kategorie) => {
      const eintrag = (state.wertelisten?.zahlung_kategorie || []).find((x) => x.text === kategorie);
      if (!eintrag || eintrag.steuerrelevant !== 0) return null;
      return h("div", { class: "hinweis voll" }, "Kategorie „" + kategorie + "“ ist nicht steuerrelevant — zählt nicht in Einnahmen (Steuer) und Blatt „Einnahmen“ des Exports.");
    };
    const ehinweis = h("div", { class: "hinweis voll", hidden: true }, "Rückzahlung des Vorschusses WEG: Häkchen „mindert WEG-Topf“ setzen, dann sinkt der Topf um den Betrag.");
    const ekatHinweis = h("div", { class: "hinweis voll", hidden: true });
    const ekatPruefen = () => {
      const vorschuss = ekat.value === vorschussText;
      ehinweis.hidden = !vorschuss;
      const info = ekatInfo(ekat.value);
      ekatHinweis.hidden = !info;
      if (info) ekatHinweis.replaceChildren(info);
    };
    ekat.addEventListener("change", ekatPruefen);
    const eform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const body = { richtung: "Einnahme", verwendung: ev.value, betrag: eb.value, datum_zahlung: ed.value, bezahlt: "ja", kategorie: ekat.value, quelle: eq.value, notiz: en2.value };
        if (eweg.checked) body.weg_topf = true;
        const z = await api("/zahlungen", { json: body });
        ergebnis.replaceChildren(h("div", { class: "ok" }, `Einnahme ${z.betrag.replace("-", "")} € gebucht. `, h("a", { href: "#/buchung/" + z.id }, "Buchung ansehen")));
        ev.value = ""; eb.value = ""; eq.value = ""; en2.value = ""; eweg.checked = false;
      } catch (err) { meldung(ergebnis, err.message); }
    } }, fld("Verwendung", ev, "voll"), fld("Betrag (€)", eb), fld("Datum", ed), fld("Kategorie", ekat), ekatHinweis, ehinweis,
      h("label", { class: "check voll" }, eweg, " mindert WEG-Topf (z. B. Vorschuss-Rückzahlung)"), fld("Quelle (Import)", eq), fld("Notiz", en2, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Einnahme buchen")));

    const formen = { ausgabe: aform, mieteingang: mvs.length ? mform : h("p", { class: "muted" }, "Zuerst unter Daten Objekt, Kontakt und Mietverhältnis anlegen."), einnahme: eform };
    if (letzteVorlage) uebernehmen(letzteVorlage, `Vorbelegt aus der letzten Ausgabe „${letzteVorlage.verwendung}“ (${letzteVorlage.betrag} €) — Datum und Zahlungsstatus prüfen.`);
    const zeige = () => {
      for (const [k, f] of Object.entries(formen)) f.hidden = k !== typ.value;
      // 0.13.0-Fix 8 (Sören 25.12.): erst beim Tab-Wechsel auf „Mieteingang“ laden — beim Öffnen
      // des Panels (Standard „Ausgabe“) geht keine Anfrage an /api/mieteingang/…
      if (typ.value === "mieteingang" && !mpositionen.length) ladeMonat();
    };
    typ.addEventListener("change", zeige);
    if (wiederholen) {
      const quelle = await api("/zahlungen/" + encodeURIComponent(wiederholen));
      const betrag = String(quelle.betrag || "").replace(/^-/, "");
      if (quelle.richtung === "Einnahme" && quelle.mietverhaeltnis_id) {
        typ.value = "mieteingang"; setze(mv, String(quelle.mietverhaeltnis_id)); mdatum.value = lokalHeute(); mnotiz.value = quelle.notiz || "";
      } else if (quelle.richtung === "Einnahme") {
        typ.value = "einnahme"; ev.value = quelle.verwendung || ""; eb.value = betrag; ed.value = lokalHeute();
        setze(ekat, quelle.kategorie); eq.value = quelle.quelle || ""; en2.value = quelle.notiz || ""; ekatPruefen();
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

