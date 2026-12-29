"use strict";
// Reimora P2 — Tickets, Neue Buchung (Ausgabe / Mieteingang / andere Einnahme). Reine Anzeige/Eingabe; Logik und Beträge liegen im Backend.
// Tickets heißen nur in der Oberfläche so; API und Datenbank behalten „vorgang“.
const lokalHeute = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const fmtD = (s) => (s && /^\d{4}-\d{2}-\d{2}/.test(s)) ? `${s.slice(8, 10)}.${s.slice(5, 7)}.${s.slice(0, 4)}` : (s || "");
const fmtP = (p) => /^\d{4}-\d{2}$/.test(p || "") ? `${p.slice(5)}.${p.slice(0, 4)}` : (p || "");   // Periode/Monat 2026-12 → 12.2026
const fld = (label, el, cls) => h("label", { class: cls || "" }, label, el);
// Dateiauswahl: eigener Knopf mit deutschen Texten statt nativem „Choose File“; jede gewählte Datei steht einzeln darunter (A-086).
// 0.13.1 (L-07): eigene Auswahl sammelt — neue Auswahl ergänzt den Puffer statt ihn zu ersetzen; el.files
// spiegelt den Puffer immer wider, sodass alle Aufrufer (el.files) unverändert funktionieren.
// texte: { knopf, leer }
const dateiFeld = (label, el, cls, texte = {}) => {
  const knopfText = texte.knopf || (el.multiple ? "Dateien wählen" : "Datei wählen");
  const status = h("span", { class: "datei-status" }, texte.leer || "keine Datei gewählt");
  const liste = h("div", { class: "datei-liste" });
  let puffer = [...(el.files || [])];
  const schreibeZurueck = () => {
    try { const dt = new DataTransfer(); puffer.forEach((f) => dt.items.add(f)); el.files = dt.files; }
    catch (_) { /* Browser ohne DataTransfer: el.files bleibt, was der Browser hält */ }
  };
  const sync = () => {
    schreibeZurueck();
    status.hidden = puffer.length > 0;
    liste.replaceChildren(...puffer.map((f, i) =>
      h("span", { class: "datei-chip" }, f.name, h("button", { type: "button", class: "sek datei-leeren", title: "Datei entfernen", "aria-label": `${f.name} entfernen`, onclick: () => entferne(i) }, icon("close")))));
  };
  const entferne = (i) => {
    puffer = puffer.filter((_, j) => j !== i);
    sync();
  };
  // 0.14.9 (A-137): Puffer wirklich leeren — nach erfolgreichem Buchen bleibt sonst der alte Beleg hängen
  el.dateiLeeren = () => { puffer = []; el.value = ""; sync(); };
  el.addEventListener("change", () => { puffer = [...puffer, ...(el.files || [])]; sync(); });   // L-07: sammeln statt ersetzen
  sync();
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
      v.kontakt ? h("span", { class: "muted ticket-kontakt" }, v.kontakt) : null,   // 1.0.9 (A-230): Kontakt eigene Zeile über den Tags; ohne Kontakt keine Zeile
      h("span", { class: "ticket-meta" },
        h("span", { class: "tag" + (erledigt ? " closed" : " active") }, v.status), fristTag(v),
        v.kategorie ? h("span", { class: "tag" }, v.kategorie) : null, v.tags.map((t) => h("span", { class: "tag" }, "#" + t)))));
}

// Neues Ticket — Anhang/Foto direkt im selben Schritt (A-094)
function ticketForm(o, kontakte, vorKontakt) {
  const kon = h("select", { name: "kontakt_id" }, opts(kontakte.map((k) => [k.id, `${k.name} (${k.rolle})`]), vorKontakt || "", "– ohne Kontakt –"));
  const titel = h("input", { required: true, placeholder: "z. B. Heizung im Bad kalt" });
  const kat = h("select", {}, opts(o.kategorien, "", "– Kategorie –"));
  const status = h("select", { name: "status" }, opts(o.status, "neu"));      // 0.14.4 (Sören 26.12.): Status beim Anlegen, vorbelegt „neu“
  const richtung = h("select", {}, opts([["", "– keine –"], ["ein", "ein"], ["aus", "aus"]], ""));   // 0.13.1 (Q-9/L-47)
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
    fd.append("titel", titel.value); fd.append("kategorie", kat.value); fd.append("status", status.value); fd.append("richtung", richtung.value); fd.append("frist", frist.value); fd.append("tags", tags.value); fd.append("beschreibung", besch.value);
    if (kon.value) fd.append("kontakt_id", kon.value);
    for (const f of [...kamera.files, ...dateien.files]) fd.append("datei", f);
    knopf.disabled = true;
    try { const v = await api("/vorgaenge", { method: "POST", body: fd }); location.hash = "#/ticket/" + v.id; }
    catch (err) { meldung(msg, err.message); } finally { knopf.disabled = false; }
  } }, fld("Kontakt (Ansprechpartner)", kon, "voll kontakt"), fld("Titel", titel, "voll"), fld("Kategorie", kat), fld("Status", status),
    fld("Richtung", richtung), fld("Frist (manuell)", frist),     // 0.13.1 (Q-9): Richtung ein|aus|– keine –
    fld("Tags", tags, "voll"), dl, fld("Beschreibung", besch, "voll"),
    dateiFeld("Foto aufnehmen (Kamera, nur Handy)", kamera, "nur-touch", { knopf: "Foto aufnehmen", leer: "kein Foto aufgenommen" }), dateiFeld("Dateien/Fotos hinzufügen", dateien, "voll"),
    h("div", { class: "voll" }, knopf), msg);
}

async function viewTickets() {
  const box = h("div");
  const aktion = h("a", { class: "title-action", href: "#/tickets?neu=1" }, "Ticket erfassen");
  rahmen("tickets", box, "Tickets", null, aktion, "Vorgänge, Fristen und Aufgaben rund um die Wohnung");
  await guard(box, async () => {
    const q = hashQuery();
    let suchtext = q.get("q") || "";
    const neu = q.get("neu") === "1";
    // 0.13.3 (Sören 26.12.): leerer Statusfilter heißt „alle Status“ und zeigt alle Tickets (auch
    // erledigte/geschlossene) wie in der Buchungsliste; die Liste lädt dafür immer alles und filtert oben.
    const statusSet = new Set((q.get("status") || "").split(",").map((s) => s.trim()).filter(Boolean));
    // 0.13.1 (L-50): Kontaktfilter als Dropdown alle/mit/ohne
    const kontakt = q.get("kontakt") || "";
    const listeUrl = (text) => `/vorgaenge?${text ? "q=" + encodeURIComponent(text) + "&" : ""}${kontakt === "ohne" ? "kontakt_id=0" : ""}`;
    const [o, kontakte, liste] = await Promise.all([api("/vorgaenge/optionen"), api("/kontakte"), api(listeUrl(suchtext))]);
    // Mehrfachfilter (U-22/A8): Kategorie und Tag als Häkchen-Liste, UND zwischen den Filtern, ODER innerhalb
    const katSet = new Set(filterWerte(q.get("kategorie"), o.kategorien));
    const tagSet = new Set(filterWerte(q.get("tag"), o.tags.map((t) => t.tag)));
    const params = (p = {}) => { const n = new URLSearchParams({ q: suchtext, ...p }); if (katSet.size) n.set("kategorie", [...katSet].join(",")); if (tagSet.size) n.set("tag", [...tagSet].join(",")); if (statusSet.size) n.set("status", [...statusSet].join(",")); if (kontakt) n.set("kontakt", kontakt); for (const [k, v] of [...n]) if (!v) n.delete(k); return n; };   // Fix (Luna 3): alle bleibt aus der URL
    const go = (p) => { location.hash = "#/tickets?" + params(p); };
    const istGefiltert = (v) => (!katSet.size || katSet.has(v.kategorie)) && (!tagSet.size || (v.tags || []).some((t) => tagSet.has(t)))
      && (!statusSet.size || statusSet.has(v.status))
      && (!kontakt || (kontakt === "ohne" ? !v.kontakt_id : !!v.kontakt_id));
    // 0.13.1 (L-55): Platzhalter wie in der Buchungsliste
    const qf = h("input", { type: "search", class: "breit", placeholder: "Filtern …", value: suchtext, autocomplete: "off", "aria-label": "Tickets filtern" });
    const zaehler = h("span", { class: "muted" }, zaehlText(liste.length, "Eintrag", "Einträge"));   // 1.0.3: wie filterListe (Zähler rechtsbündig in der listHead)
    const listeBox = h("div", { class: "liste" });
    const zeige = (l) => { const f = l.filter(istGefiltert);
      listeBox.replaceChildren(f.length ? f.map(ticketZeile) : h("p", { class: "muted pad" }, "Keine.")); zaehler.textContent = zaehlText(f.length, "Eintrag", "Einträge"); };
    zeige(liste);
    // Live-Suche: 300 ms nach dem letzten Tastendruck; nur die jüngste Antwort zählt (0.13.0: kein Suchknopf mehr)
    let nr = 0, timer = null;
    const suche = async () => {
      clearTimeout(timer);
      if (!listeBox.isConnected) return;
      suchtext = qf.value.trim(); const mein = ++nr;
      history.replaceState(null, "", "#/tickets" + (params().size ? "?" + params() : ""));
      listeBox.setAttribute("aria-busy", "true");
      try { const l = await api(listeUrl(suchtext)); if (mein === nr) zeige(l); }
      catch (e) { if (mein === nr && e.message !== "Anmeldung erforderlich") { listeBox.replaceChildren(h("div", { class: "err" }, e.message)); zaehler.textContent = "Fehler"; } }
      finally { if (mein === nr) listeBox.removeAttribute("aria-busy"); }
    };
    qf.addEventListener("input", () => { clearTimeout(timer); nr++; timer = setTimeout(suche, 300); });   // nr++ sofort: laufende Antworten werden schon beim Tippen verworfen
    // Ein Einstieg: Titel-Aktion „Ticket erfassen“ (?neu=1); ohne Tickets und ohne Suche öffnet das Formular von selbst
    const zeigeForm = neu || (!liste.length && !suchtext);
    const tform = ticketForm(o, kontakte, q.get("kontakt_id") || "");
    // W3 (A-107): Abbrechen fragt nach, wenn Felder geändert wurden (leeres Formular schließt sofort)
    const abbruchZiel = "#/tickets" + (params().size ? "?" + params() : "");
    const panel = zeigeForm ? h("section", { class: "neu-panel" }, h("div", { class: "listHead" }, h("h2", {}, "Neues Ticket"),
      neu ? abbrechenLink(tform, formSchnappschuss(tform), abbruchZiel) : null), tform) : null;
    // 0.13.1 (L-48): Filterleiste oben, Abschnitt „Suche“ darunter
    box.replaceChildren(
      panel,
      h("div", { class: "ticket-filters" },
        mehrfachFeld("alle Status", o.status.map((s) => [s, s]), statusSet, () => go()),
        mehrfachFeld("alle Kategorien", o.kategorien.map((k) => [k, k]), katSet, () => go()),
        mehrfachFeld("alle Tags", o.tags.map((t) => [t.tag, `#${t.tag} (${t.anzahl})`]), tagSet, () => go()),
        einfachFeld("alle Kontakte", [["mit", "mit Kontakt"], ["ohne", "ohne Kontakt"]], kontakt, (v) => go({ kontakt: v }))),
      h("section", { class: "ticket-section" },
        h("div", { class: "listHead" }, h("h2", {}, "Suche"), zaehler),
        h("form", { class: "row ticket-search", onsubmit: (e) => { e.preventDefault(); suche(); } }, qf),
        listeBox));
    if (neu) panel?.querySelector("input,select,textarea")?.focus();
  });
}

// Eintrag bearbeiten (U-23/A7): Datum, Zeit, Art, Richtung, Text; 0.13.1 (Q-4): Begründung optional,
// 0.13.1 (L-53): Datei-/Kamerafeld — Anhänge lassen sich im Bearbeiten hinzufügen (landen am Eintrag).
// W3 (A-107): Abbrechen fragt nach, wenn sich ein Feld geändert hat.
function eintragBearbeiten(e, o, neuladen) {
  const msg = h("div");
  const art = h("select", {}, opts(o.arten, e.art)), richt = h("select", {}, opts([["", "–"], ["ein", "eingehend"], ["aus", "ausgehend"]], e.richtung || ""));
  const datum = h("input", { type: "date", required: true, value: e.datum }), zeit = h("input", { type: "time", value: (e.zeit || "").slice(0, 5) });
  const text = h("textarea", { rows: 3 }, e.text || "");
  const grund = h("input", { placeholder: "optional: Begründung" });      // 0.13.1 (Q-4)
  const dateien = h("input", { type: "file", multiple: true, accept: "image/*,.pdf,.xlsx" });    // 0.13.1 (L-53)
  const kamera = h("input", { type: "file", accept: "image/*", capture: "environment" });
  // 0.14.4 (Sören 26.12.): Anhänge des Eintrags auch hier anzeigen und löschen (wie alles andere am Eintrag);
  // Liste wird nach dem Löschen lokal neu aufgebaut, damit offene Eingaben im Formular stehen bleiben.
  const anhangListe = h("div", { class: "anhaenge" });
  const zeigeAnhaenge = () => anhangListe.replaceChildren(...(e.anhaenge || []).map((a) =>
    anhangEl(a, () => { e.anhaenge = (e.anhaenge || []).filter((x) => x.id !== a.id); zeigeAnhaenge(); })));
  zeigeAnhaenge();
  const form = h("form", { class: "grid", onsubmit: async (ev) => {
    ev.preventDefault();
    try {
      if (dateien.files.length || kamera.files.length) await lade(e.vorgang_id, [...kamera.files, ...dateien.files], e.id);
      await api("/eintraege/" + e.id, { method: "PUT", json: { datum: datum.value, zeit: zeit.value, art: art.value, richtung: richt.value, text: text.value, grund: grund.value } }); neuladen(); }
    catch (err) { meldung(msg, err.message); }
  } }, h("div", { class: "voll" }, h("strong", {}, "Eintrag ändern")), fld("Datum", datum), fld("Zeit", zeit), fld("Art", art), fld("Richtung", richt),
    fld("Text", text, "voll"),
    dateiFeld("Foto aufnehmen (Kamera, nur Handy)", kamera, "nur-touch", { knopf: "Foto aufnehmen", leer: "kein Foto aufgenommen" }),
    dateiFeld("Dateien/Fotos hinzufügen", dateien, "voll"),
    anhangListe,
    fld("Begründung", grund, "voll"),
    h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
      abbrechenPlatz(() => form, neuladen)), msg);
  return form;
}

async function viewTicket(id) {
  // 0.13.1 (L-10): „Ticket löschen“ oben rechts in der Titelzeile
  const aktionen = h("div", { class: "row aktionen" });
  const box = h("div"); rahmen("tickets", box, "Ticket", null, aktionen, "…", "");   // Titel/Untertitel kommen unten (0.13.0)
  await guard(box, async () => {
    const [v, o, kontakte] = await Promise.all([api("/vorgaenge/" + id), api("/vorgaenge/optionen"), api("/kontakte")]);
    // 0.13.0: Detailseite — Titel = Ticket-Titel, Untertitel = Kategorie · Status (keine Dopplung, keine Kontakt-Karte)
    const titelEl = document.querySelector(".page-title"), unterEl = document.querySelector(".page-date");
    if (titelEl) titelEl.textContent = v.titel;
    if (unterEl) unterEl.textContent = [v.kategorie, v.status].filter(Boolean).join(" · ");
    const msg = h("div");
    aktionen.replaceChildren(h("button", { class: "sek gefahr", type: "button", onclick: () => loesche("vorgang", id, `Ticket ${v.nummer} „${v.titel}“`, () => { location.hash = "#/tickets"; }, msg) }, "Ticket löschen"));
    const speichern = async (felder, grund) => { try { await api("/vorgaenge/" + id, { method: "PUT", json: { ...felder, grund } }); viewTicket(id); } catch (e) { meldung(msg, e.message); } };
    // Eintrag + 0.13.1 (L-52): Shortcut „als erledigt markieren“ öffnet „Neuer Eintrag“ mit Datum heute
    // und setzt den Status beim Speichern auf „erledigt“
    const art = h("select", {}, opts(o.arten, "Notiz")), richt = h("select", {}, opts([["", "–"], ["ein", "eingehend"], ["aus", "ausgehend"]], ""));
    const datum = h("input", { type: "date", value: lokalHeute() }), text = h("textarea", { rows: 3, placeholder: "Was ist passiert / besprochen / vereinbart?" });
    const dateien = h("input", { type: "file", multiple: true, accept: "image/*,.pdf,.xlsx" });
    const kamera = h("input", { type: "file", accept: "image/*", capture: "environment" });
    const emsg = h("div", { class: "voll" });
    let alsErledigt = false;
    const erledigtHinweis = h("p", { class: "muted", hidden: true }, "Beim Speichern dieses Eintrags wird der Status zusätzlich auf „erledigt“ gesetzt.");
    const erledigtKnopf = v.status !== "erledigt" && v.status !== "geschlossen"
      ? h("button", { class: "sek", type: "button", onclick: () => {
          alsErledigt = true; erledigtHinweis.hidden = false; datum.value = lokalHeute(); text.focus();
        } }, "als erledigt markieren") : null;
    const eform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const ids = await lade(id, [...kamera.files, ...dateien.files]);
        await api(`/vorgaenge/${id}/eintraege`, { json: { art: art.value, richtung: richt.value, datum: datum.value, text: text.value, dokument_ids: ids } });
        if (alsErledigt) await api("/vorgaenge/" + id, { method: "PUT", json: { status: "erledigt" } });
        viewTicket(id);
      } catch (err) { meldung(emsg, err.message); }
    } }, fld("Art", art), fld("Richtung", richt), fld("Datum", datum), fld("Text", text, "voll"),
      dateiFeld("Foto aufnehmen (Kamera, nur Handy)", kamera, "nur-touch", { knopf: "Foto aufnehmen", leer: "kein Foto aufgenommen" }), dateiFeld("Dateien/Fotos hinzufügen", dateien, "voll"),
      erledigtHinweis,
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Eintrag speichern")), emsg);
    const imEintrag = new Set(v.eintraege.flatMap((e) => e.anhaenge.map((a) => a.id)));
    const lose = (v.dokumente || []).filter((a) => !imEintrag.has(a.id));
    const neuLaden = () => viewTicket(id);
    // 0.13.0: Aktionszeile „Bearbeiten“ — Titel, Kategorie, Status, Kontakt, Frist, Tags, Beschreibung
    // und Anhänge (hinzufügen und löschen) in einem Formular; Begründung optional
    // 0.13.1 (Q-9): Ticket-Richtung im Bearbeiten; L-51: Fristfarbe am Datumsfeld; L-54: Abbrechen verwirft
    const bt = h("input", { value: v.titel, required: true });
    const bk = h("select", {}, opts(o.kategorien, v.kategorie, "– ohne Kategorie –"));
    const bs = h("select", {}, opts(o.status, v.status));
    const bkon = h("select", {}, opts(kontakte.map((k) => [k.id, `${k.name} (${k.rolle})`]), v.kontakt_id || "", "– ohne Kontakt –"));
    const fristFarbe = v.frist_status === "überfällig" ? " frist-rot" : v.frist_status === "bald fällig" ? " frist-gelb" : "";
    const bf = h("input", { type: "date", value: v.frist || "", class: "frist-feld" + fristFarbe });
    const bricht = h("select", {}, opts([["", "– keine –"], ["ein", "ein"], ["aus", "aus"]], v.richtung || ""));
    const btags = h("input", { value: v.tags.join(", "), list: "taglist" });
    const bbesch = h("textarea", { rows: 3 }, v.beschreibung || "");
    const bhoch = h("input", { type: "file", multiple: true, accept: "image/*,.pdf,.xlsx" });
    const bgrund = h("input", { placeholder: "optional: Begründung" });
    const anhangListe = h("div", { class: "anhaenge" });
    // 0.14.4 (Sören 26.12.): hier nur die ticket-eigenen (losen) Anhänge — Eintrags-Anhänge werden am Eintrag
    // unter „ändern“ gelöscht; Löschen über anhangEl (gleicher Dialog, Begründung Pflicht).
    const zeigeAnhaenge = () => {
      anhangListe.replaceChildren(...lose.map((a) => anhangEl(a, () => {
        const i = lose.findIndex((x) => x.id === a.id); if (i >= 0) lose.splice(i, 1); zeigeAnhaenge();
      })));
    };
    zeigeAnhaenge();
    const bearbForm = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        await api("/vorgaenge/" + id, { method: "PUT", json: { titel: bt.value, kategorie: bk.value, status: bs.value, kontakt_id: bkon.value || null,
          frist: bf.value || null, richtung: bricht.value, tags: btags.value, beschreibung: bbesch.value, grund: bgrund.value } });
        for (const f of [...bhoch.files]) await lade(id, [f]);
        viewTicket(id);
      } catch (err) { meldung(msg, err.message); }
    } }, fld("Titel", bt, "voll"), fld("Kategorie", bk), fld("Status (nur von Hand)", bs), fld("Kontakt", bkon),
      fld("Frist", bf), fld("Richtung", bricht), fld("Tags", btags, "voll"), fld("Beschreibung", bbesch, "voll"),
      dateiFeld("Dateien/Fotos hinzufügen", bhoch, "voll"),
      anhangListe, fld("Begründung", bgrund, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
        abbrechenPlatz(() => bearbForm, () => viewTicket(id))), msg);     // L-54: Abbrechen verwirft die Eingaben
    // 0.13.1 (L-08): Reihenfolge Ding → Neuer Eintrag → Verlauf (neueste oben) → Historie (klappbar)
    box.replaceChildren(h("a", { href: "#/tickets" }, "← Tickets"),
      h("dl", { class: "kv" }, [["Nummer", v.nummer], ["Status", v.status], ["Richtung", v.richtung ? (v.richtung === "ein" ? "ein (eingehend)" : "aus (ausgehend)") : null],
        ["Kontakt", v.kontakt_id ? h("a", { href: "#/kontakt/" + v.kontakt_id }, v.kontakt) : "ohne Kontakt"],
        // 0.13.1 (L-51): Fristfarbe direkt am Datum (rot abgelaufen, gelb bald, neutral sonst)
        ["Frist", v.frist ? h("span", { class: "frist" + (v.frist_status === "überfällig" ? " rot" : v.frist_status === "bald fällig" ? " gelb" : "") },
          fmtD(v.frist) + (v.frist_status === "überfällig" ? " · überfällig" : v.frist_status === "bald fällig" ? " · bald" : "")) : null],
        ["Tags", v.tags.length ? v.tags.map((t) => "#" + t).join(", ") : null],
        ["Kategorie", v.kategorie], ["Beschreibung", v.beschreibung]]
        .filter(([, x]) => x !== null && x !== undefined && x !== "").flatMap(([k, x]) => [h("dt", {}, k), h("dd", {}, x)])),
      h("datalist", { id: "taglist" }, o.tags.map((t) => h("option", { value: t.tag }))),
      h("details", { class: "aktion" }, h("summary", {}, "Bearbeiten"), bearbForm),
      msg,
      h("h2", {}, "Neuer Eintrag"), erledigtKnopf, eform,
      h("h2", {}, "Verlauf"),
      v.eintraege.length ? h("div", { class: "liste" }, v.eintraege.map((e) => {
        // 1.0.4 (A-219): einheitlicher Eintrag — Text zuerst, Tags darunter, Details, Aktionen untereinander
        let el;
        el = eintragZeile({ klasse: "eintrag", titel: e.text,
          label: [h("span", { class: "tag" }, e.art), e.richtung ? h("span", { class: "tag" }, e.richtung === "ein" ? "← ein" : "→ aus") : null],
          details: `${fmtD(e.datum)} ${e.zeit || ""}`,
          aktionen: [h("button", { class: "sek", type: "button", onclick: () => el.replaceWith(eintragBearbeiten(e, o, neuLaden)) }, "ändern"),
            h("button", { class: "sek", type: "button", onclick: () => loesche("eintrag", e.id, "Eintrag", neuLaden, msg) }, "Eintrag löschen")],
          extra: e.anhaenge.length ? h("div", { class: "anhaenge" }, e.anhaenge.map((a) => anhangEl(a))) : null });
        return el;
      }))
        : h("p", { class: "muted" }, "Keine."),
      historieBlock(v.verlauf));     // 0.13.1 (L-09): Änderungsverlauf = „Historie“, einheitlich klappbar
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
    // 0.13.1 (L-61): Hinweis „nicht steuerrelevant“ auch in der Mieteingang-Maske (falls die Kategorie je so markiert wäre)
    const mieteKat = (state.wertelisten?.zahlung_kategorie || []).find((x) => x.text === vs.miete_kategorie);
    const mieteHinweis = mieteKat && mieteKat.steuerrelevant === 0
      ? h("div", { class: "hinweis voll" }, `Kategorie „${vs.miete_kategorie}“ ist nicht steuerrelevant — zählt nicht in Einnahmen (Steuer) und Blatt „Einnahmen“ des Exports.`) : null;
    const mform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      try {
        const r = await api("/mieteingang/bestaetigen", { json: { mietverhaeltnis_id: +mv.value, periode: mperiode.value,
          datum: mdatum.value, notiz: mnotiz.value, positionen: mpositionen.map((x) => ({ sollstellung_id: x.p.id, haken: x.haken.checked, betrag: x.gezahlt.value,
            akzeptiert: x.akzeptiert.checked ? 1 : 0, grund: x.pgrund.value })) } });   // Nachtrag 4: akzeptiert + grund wie p6
        const zu = r.zuordnungen;
        ergebnis.replaceChildren(h("div", { class: "ok" }, `Mieteingang ${r.betrag} € gebucht — ${zu} Zuordnung(en). ${r.offen ? "Rest bleibt offen (Teilzahlung)." : "Monat vollständig bezahlt."} `,
          h("a", { href: "#/buchung/" + r.id }, "Buchung ansehen")));
        ladeMonat();
      } catch (err) { meldung(ergebnis, err.message); }
    } }, mvs.length > 1 ? fld("Mietverhältnis", mv, "voll") : null, fld("Monat", mperiode), fld("Zahlungseingang am", mdatum),
      mposBox, mieteHinweis, fld("Notiz / Grund (optional)", mnotiz, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Mieteingang buchen")));

    // --- Ausgabe (mit Vorschlägen aus bestehenden Buchungen und „letzte Buchung“)
    const vw = h("input", { required: true, placeholder: "Verwendung", list: "vwlist", autocomplete: "off" }), ab = h("input", { inputmode: "decimal", required: true, placeholder: "89,90" });
    const dr = h("input", { type: "date", value: lokalHeute(), required: true }), bez = h("select", {}, opts(["ja", "nein"], "nein")), dz = h("input", { type: "date" }), fa = h("input", { type: "date" });
    // A-106 (0.11.0): Kategorien aus der Werteliste — Ausgabe zeigt ausgabe+beide, Einnahme einnahme+beide
    const AKAT = vs.kategorien_ausgabe.length ? vs.kategorien_ausgabe : ["Sonstiges"];
    const kat = h("select", { required: true }, opts(AKAT, "", "– bitte wählen –"));
    const st = h("select", {}, opts(["Sofort", "AfA Wohnung", "AfA Küche", "Finanzierung", "keine"], "Sofort"));   // U-26/A4: Dropdown gilt, kein Bestätigungshäkchen
    // 0.15.0 (A-215): Steueranteil je Buchung — nur sichtbar bei Sofort/Finanzierung (AfA bleibt fest 100 %)
    const anteil = h("input", { type: "number", min: "1", max: "100", step: "1", inputmode: "numeric", value: "100" });
    const anteilFeld = fld("Steueranteil %", anteil, "steueranteil");
    const anteilZeigen = () => {
      const afa = st.value === "AfA Wohnung" || st.value === "AfA Küche";
      if (afa) anteil.value = "100";
      anteilFeld.hidden = !(st.value === "Sofort" || st.value === "Finanzierung");
    };
    // WEG-Topf: Sören markiert selbst (kein Automatismus); Vorschuss WEG ist Zufluss und braucht keine Markierung
    const wegTopf = h("input", { type: "checkbox" });
    const wegZeile = h("label", { class: "voll check" }, wegTopf, " mindert WEG-Topf (Betrag = Ihr Anteil, den die WEG mitteilt)");
    // 0.13.1 (L-60): Text an 0.13.0 angepasst — keine „Andere Einnahme“ mehr, Rückzahlung im Tab „Einnahme“
    const vorschussHinweis = h("div", { class: "hinweis voll", hidden: true }, "Vorschuss WEG: Zufluss an die WEG, steuerlich „keine“ — zählt nicht in die Ausgaben-Summe. Die spätere Rückzahlung buchst du im Tab „Einnahme“ mit derselben Kategorie; mit Häkchen „mindert WEG-Topf“ sinkt der Topf um den Betrag.");
    const vorschussText = katTextFuer("vorschuss_weg") || "Vorschuss WEG";   // umbenannt? Text kommt aus der Werteliste
    // 0.12.0: „Erhaltungsrücklage verbraucht“ — Sofort, beglichen (0.14.2: kein n/a mehr), mindert den Rücklage-Bestand (kein Geldabfluss);
    // Datum der Verausgabung laut WEG-Mitteilung gehört ins Feld „Datum Rechnung“ (nur Erhaltungsmaßnahmen)
    const verbrauchText = katTextFuer("ruecklage_verbraucht") || "Erhaltungsrücklage verbraucht";
    const verbrauchHinweis = h("div", { class: "hinweis voll", hidden: true }, "Erhaltungsrücklage verbraucht: mindert den Rücklage-Bestand, kein Geldabfluss (beglichen, kein Zahlungsdatum). Nur Erhaltungsmaßnahmen, als „Datum Rechnung“ das Datum der Verausgabung laut WEG-Mitteilung angeben.");
    const katPruefen = () => {
      const v = kat.value === vorschussText, rv = kat.value === verbrauchText;
      vorschussHinweis.hidden = !v; verbrauchHinweis.hidden = !rv; wegZeile.hidden = v || rv;
      if (v) { wegTopf.checked = false; st.value = "keine"; bez.value = "nein"; }
      else if (rv) { st.value = "Sofort"; bez.value = "ja"; dz.value = ""; }
      else {
        if (st.value === "keine" && kat.dataset.vorher === vorschussText) st.value = "Sofort";
        if (kat.dataset.vorher === verbrauchText && bez.value === "ja") bez.value = "nein";   // ja gilt nur für den Verbrauch (automatisch gesetzt)
      }
      kat.dataset.vorher = kat.value;
      anteilZeigen();
    };
    kat.addEventListener("change", katPruefen);
    st.addEventListener("change", anteilZeigen);
    const emp = h("input", { list: "emplist", autocomplete: "off" }), rnr = h("input"), vg = h("select", {}, opts(tickets.map((v) => [v.id, `${v.nummer} ${v.titel}`]), "", "– ohne Ticket –"));
    const an = h("input", { placeholder: "optional" });   // 0.13.0-Fix 6: Notizfeld der Ausgabe (Vorlagen-Notiz landete vorher im Einnahme-Feld)
    const beleg = h("input", { type: "file", accept: "image/*,.pdf" });
    const vorlage = h("div", { class: "hinweis voll", hidden: true });
    const setze = (sel, wert) => { if (wert && [...sel.options].some((o) => o.value === wert)) sel.value = wert; };
    // Felder, die von Hand geändert wurden: werden von Vorlagen nicht ungefragt überschrieben (programmatische Änderungen lösen kein Ereignis aus)
    // 0.13.1 (L-59): auch Betrag, Rechnungsnr. und WEG-Topf zählen als „angefasst“
    const angefasst = new Set();
    for (const [name, el] of [["Verwendung", vw], ["Kategorie", kat], ["Steuerart", st], ["Steueranteil", anteil], ["Empfänger", emp], ["Notiz", an], ["Betrag", ab], ["Rechnungsnr.", rnr], ["WEG-Topf", wegTopf]]) { const merke = () => angefasst.add(name); el.addEventListener("input", merke); el.addEventListener("change", merke); }
    // 0.13.1 (L-59): Vorlagenliste nur Ausgaben — Einnahmen haben ihren eigenen Select im Tab „Einnahme“ (L-58)
    const ausgabeVorlagen = vs.verwendungen.filter((v) => !vs.vorlagen[v] || vs.vorlagen[v].richtung === "Ausgabe");
    const vorlagenSelect = h("select", { "aria-label": "Vorlage: bestehende Buchung wählen" }, opts(ausgabeVorlagen, "", "– keine Vorlage –"));
    const uebernehmen = (x, text, schonend = false) => {
      const frei = (name) => !schonend || !angefasst.has(name);
      if (x.verwendung && !schonend) vw.value = x.verwendung;
      if (frei("Kategorie")) setze(kat, x.kategorie);
      if (frei("Steuerart")) setze(st, x.steuerart);
      if (x.steueranteil_prozent && frei("Steueranteil")) anteil.value = x.steueranteil_prozent;
      if (x.empfaenger && frei("Empfänger")) emp.value = x.empfaenger;
      // 0.13.0: Vorlagen belegen alle Details vor — auch Betrag, Rechnungsnr., WEG-Topf und Notiz
      // (nie Datum/bezahlt/Fälligkeit/Zahlungsdatum)
      if (x.betrag && frei("Betrag")) ab.value = x.betrag;
      if (x.rechnungsnr && frei("Rechnungsnr.")) rnr.value = x.rechnungsnr;
      if (x.notiz && frei("Notiz")) an.value = x.notiz;   // 0.13.0-Fix 6: Notiz der Ausgabe
      if (frei("WEG-Topf")) wegTopf.checked = !!x.weg_topf;
      katPruefen();      // 0.13.1 (L-59): Hinweise/Häkchen-Zustand nach jeder Übernahme prüfen
      if (text) { vorlage.hidden = false; vorlage.replaceChildren(text, " ", h("button", { type: "button", class: "sek", onclick: () => {
        // 0.13.0: „Vorlage leeren“ leert alles — Kategorie zurück auf „– bitte wählen –“, Steuerart bleibt Default „Sofort“
        vw.value = ""; emp.value = ""; ab.value = ""; rnr.value = ""; an.value = ""; kat.value = ""; st.value = "Sofort"; anteil.value = "100";
        wegTopf.checked = false; katPruefen(); angefasst.clear(); vorlagenSelect.value = ""; vorlage.hidden = true;   // L-59: Select ebenfalls zurücksetzen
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
      const knopf = e.target.querySelector('button[type="submit"]');   // Fix (Luna 5): Submit sperren — keine Doppelbuchung
      knopf.disabled = true;
      try {
        const body = { verwendung: vw.value, betrag: ab.value, datum_rechnung: dr.value, bezahlt: bez.value, datum_zahlung: dz.value, faellig: fa.value,
          kategorie: kat.value, steuerart: st.value, steueranteil_prozent: +anteil.value || 100, empfaenger: emp.value, rechnungsnr: rnr.value, notiz: an.value };
        if (wegTopf.checked && kat.value !== vorschussText) body.weg_topf = true;
        if (vg.value) body.vorgang_id = +vg.value;
        const z = await api("/ausgaben", { json: body });
        // Fix (Luna 4): alle gewählten Belege hochladen (dateiFeld sammelt seit L-07 mehrere);
        // Fix (Luna 5): scheitert der Upload, ist die Buchung schon da — Teilbuchung melden,
        // Buchungs-Id merken und den Knopf gesperrt lassen, bis der Upload klappt oder das Formular zurückgesetzt ist
        let belegFehler = null;
        for (const f of [...beleg.files]) {
          try { const fd = new FormData(); fd.append("datei", f); await api(`/zahlungen/${z.id}/beleg`, { method: "POST", body: fd }); }
          catch (u) { belegFehler = (belegFehler ? belegFehler + " · " : "") + u.message; }
        }
        if (belegFehler) {
          ergebnis.replaceChildren(h("div", { class: "err" }, "Buchung gespeichert, Beleg fehlgeschlagen: ", belegFehler, " ",
            h("a", { href: "#/buchung/" + z.id }, "Buchung ansehen"), " — Beleg dort erneut hochladen. Erneutes Buchen hier würde doppeln."));
          return;                       // Knopf bleibt gesperrt (finally prüft die Meldung)
        }
        ergebnis.replaceChildren(h("div", { class: "ok" }, `Ausgabe ${z.betrag} € gebucht (${z.steuerart}${z.steuerjahr ? ", Steuerjahr " + z.steuerjahr : ", offen"}). `, h("a", { href: "#/buchung/" + z.id }, "Buchung ansehen")),
          z.steuerjahr_hinweis ? steuerjahrWahl(z) : null);
        ab.value = ""; wegTopf.checked = false; beleg.dateiLeeren();
      } catch (err) { meldung(ergebnis, err.message); }
      finally { if (!ergebnis.textContent.includes("Beleg fehlgeschlagen")) knopf.disabled = false; }
    } }, vorlage, fld("Vorlage: bestehende Buchung wählen", vorlagenSelect, "voll"), fld("Verwendung", vw, "voll"), fld("Betrag (€)", ab), fld("Datum Rechnung", dr), fld("bezahlt?", bez), fld("Zahlungsdatum (bei bezahlt)", dz), fld("Fälligkeit (bei offen)", fa),
      fld("Kategorie", kat), fld("Steuerart", st, "steuer"), anteilFeld, vorschussHinweis, verbrauchHinweis, wegZeile,
      fld("Empfänger", emp), fld("Rechnungsnr.", rnr), fld("Notiz", an, "voll"), fld("Ticket (optional)", vg, "voll"), dateiFeld("Beleg (PDF/Foto, optional)", beleg, "voll", { knopf: "Beleg wählen", leer: "kein Beleg gewählt" }),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Ausgabe buchen")));

    // --- Einnahme (0.13.1, L-06/Q-3): „von“ = wer zahlt → Feld Empfänger (nicht Quelle); Reihenfolge
    // Verwendung · Betrag · Datum · Kategorie · von · WEG-Topf · Beleg · Ticket · Notiz; Vorlagen wie bei der Ausgabe (L-58)
    const ev = h("input", { required: true, placeholder: "Verwendung", list: "vwlist", autocomplete: "off" }), eb = h("input", { inputmode: "decimal", required: true }), ed = h("input", { type: "date", value: lokalHeute(), required: true });
    // Miete hat ihr eigenes Formular; Darlehensrückfluss und Erhaltungsrücklage sind raus — auch wenn eine
    // Admin-Umstellung auf „beide“ sie wieder anbieten würde (0.13.1, L-62: Filter nach Schlüssel, nicht nur Text)
    const ekatRausTexte = new Set([vs.miete_kategorie, katTextFuer("darlehensrueckfluss"), katTextFuer("erhaltungsruecklage")].filter(Boolean));
    const ekatRausSchluessel = new Set((state.wertelisten?.zahlung_kategorie || [])
      .filter((x) => ["darlehensrueckfluss", "erhaltungsruecklage", "miete"].includes(x.schluessel)).map((x) => x.text));
    const ekatRaus = new Set([...ekatRausTexte, ...ekatRausSchluessel]);
    const EKAT = vs.kategorien_einnahme.filter((k) => !ekatRaus.has(k));
    const ekat = h("select", { required: true }, opts(EKAT.length ? EKAT : vs.kategorien_einnahme, "", "– bitte wählen –"));   // Fix 9: Kategorie Pflichtfeld wie bei der Ausgabe
    // 0.15.0 (A-215): Steueranteil auch bei Einnahmen — sichtbar nur bei steuerrelevanter Kategorie
    const eanteil = h("input", { type: "number", min: "1", max: "100", step: "1", inputmode: "numeric", value: "100" });
    const eanteilFeld = fld("Steueranteil %", eanteil, "steueranteil");
    const eemp = h("input", { placeholder: "optional: wer gezahlt hat", list: "emplist", autocomplete: "off" });   // 0.13.1 (L-06/Q-3): „von“ statt Quelle
    const en2 = h("input", { placeholder: "optional" });
    const eweg = h("input", { type: "checkbox" });
    const ebeleg = h("input", { type: "file", accept: "image/*,.pdf" });       // 0.13.1 (L-06): Beleg auch bei der Einnahme
    const evg = h("select", {}, opts(tickets.map((v) => [v.id, `${v.nummer} ${v.titel}`]), "", "– ohne Ticket –"));   // 0.13.1 (L-06): Ticket auch bei der Einnahme
    // 0.13.0: Hinweis „nicht steuerrelevant“ beim Wählen der Kategorie (gleiche Stelle in allen Einnahme-Masken)
    const ekatInfo = (kategorie) => {
      const eintrag = (state.wertelisten?.zahlung_kategorie || []).find((x) => x.text === kategorie);
      if (!eintrag || eintrag.steuerrelevant !== 0) return null;
      return h("div", { class: "hinweis voll" }, "Kategorie „" + kategorie + "“ ist nicht steuerrelevant — zählt nicht in Einnahmen (Steuer) und Blatt „Einnahmen“ des Exports.");
    };
    const ehinweis = h("div", { class: "hinweis voll", hidden: true }, "Rückzahlung des Vorschusses WEG: Häkchen „mindert WEG-Topf“ setzen, dann sinkt der Topf um den Betrag.");
    const ekatHinweis = h("div", { class: "hinweis voll", hidden: true });
    // 0.15.0 (A-215): Anteil-Feld nur bei steuerrelevanter Kategorie zeigen (gleiche Quelle wie ekatInfo)
    const eanteilZeigen = () => {
      const eintrag = (state.wertelisten?.zahlung_kategorie || []).find((x) => x.text === ekat.value);
      eanteilFeld.hidden = !eintrag || eintrag.steuerrelevant === 0;
    };
    const ekatPruefen = () => {
      const vorschuss = ekat.value === vorschussText;
      ehinweis.hidden = !vorschuss;
      const info = ekatInfo(ekat.value);
      ekatHinweis.hidden = !info;
      if (info) ekatHinweis.replaceChildren(info);
      eanteilZeigen();
    };
    ekat.addEventListener("change", ekatPruefen);
    // 0.13.1 (L-58): Vorlagen für Einnahmen — eigener Select, gefiltert auf Richtung „Einnahme“
    const einnahmeVorlagen = vs.verwendungen.filter((v) => vs.vorlagen[v] && vs.vorlagen[v].richtung === "Einnahme");
    const evorlagenSelect = h("select", { "aria-label": "Vorlage: bestehende Einnahme wählen" }, opts(einnahmeVorlagen, "", "– keine Vorlage –"));
    const eangefasst = new Set();
    for (const [name, el] of [["Verwendung", ev], ["Kategorie", ekat], ["von", eemp], ["Notiz", en2], ["Betrag", eb], ["Steueranteil", eanteil], ["WEG-Topf", eweg]]) { const merke = () => eangefasst.add(name); el.addEventListener("input", merke); el.addEventListener("change", merke); }
    const euebernehmen = (x, text, schonend = false) => {
      const frei = (name) => !schonend || !eangefasst.has(name);
      if (x.verwendung && !schonend) ev.value = x.verwendung;
      if (frei("Kategorie")) setze(ekat, x.kategorie);
      if (x.empfaenger && frei("von")) eemp.value = x.empfaenger;
      if (x.notiz && frei("Notiz")) en2.value = x.notiz;
      if (x.betrag && frei("Betrag")) eb.value = x.betrag;
      if (x.steueranteil_prozent && frei("Steueranteil")) eanteil.value = x.steueranteil_prozent;
      if (frei("WEG-Topf")) eweg.checked = !!x.weg_topf;
      ekatPruefen();
      if (text) { evorlage.hidden = false; evorlage.replaceChildren(text); }
    };
    evorlagenSelect.addEventListener("change", () => {
      const name = evorlagenSelect.value, x = vs.vorlagen[name];
      if (!name || !x) return;
      euebernehmen({ ...x, verwendung: name }, `Vorlage „${name}“ übernommen — Datum bitte selbst prüfen.`);
      eangefasst.clear();
    });
    const evorlage = h("div", { class: "hinweis voll", hidden: true });
    const eform = h("form", { class: "grid", onsubmit: async (e) => {
      e.preventDefault();
      const knopf = e.target.querySelector('button[type="submit"]');   // Fix (Luna 5): Submit sperren — keine Doppelbuchung
      knopf.disabled = true;
      try {
        // 0.13.1 (Q-3/L-06): „von“ geht in empfaenger; quelle bleibt Import-Wert und wird hier nie gesetzt
        const body = { richtung: "Einnahme", verwendung: ev.value, betrag: eb.value, datum_zahlung: ed.value, bezahlt: "ja", kategorie: ekat.value, steueranteil_prozent: +eanteil.value || 100, empfaenger: eemp.value, notiz: en2.value };
        if (eweg.checked) body.weg_topf = true;
        if (evg.value) body.vorgang_id = +evg.value;
        const z = await api("/zahlungen", { json: body });
        // Fix (Luna 4): alle gewählten Belege hochladen; Fix (Luna 5): Upload-Fehler nach gespeicherter
        // Buchung als Teilbuchung melden — Knopf bleibt gesperrt, damit kein zweiter Klick doppelt bucht
        let belegFehler = null;
        for (const f of [...ebeleg.files]) {
          try { const fd = new FormData(); fd.append("datei", f); await api(`/zahlungen/${z.id}/beleg`, { method: "POST", body: fd }); }
          catch (u) { belegFehler = (belegFehler ? belegFehler + " · " : "") + u.message; }
        }
        if (belegFehler) {
          ergebnis.replaceChildren(h("div", { class: "err" }, "Buchung gespeichert, Beleg fehlgeschlagen: ", belegFehler, " ",
            h("a", { href: "#/buchung/" + z.id }, "Buchung ansehen"), " — Beleg dort erneut hochladen. Erneutes Buchen hier würde doppeln."));
          return;                       // Knopf bleibt gesperrt (finally prüft die Meldung)
        }
        ergebnis.replaceChildren(h("div", { class: "ok" }, `Einnahme ${z.betrag} € gebucht. `, h("a", { href: "#/buchung/" + z.id }, "Buchung ansehen")));
        ev.value = ""; eb.value = ""; eemp.value = ""; en2.value = ""; eweg.checked = false; evorlagenSelect.value = ""; ebeleg.dateiLeeren(); evorlage.hidden = true;
      } catch (err) { meldung(ergebnis, err.message); }
      finally { if (!ergebnis.textContent.includes("Beleg fehlgeschlagen")) knopf.disabled = false; }
    } }, fld("Vorlage: bestehende Einnahme wählen", evorlagenSelect, "voll"), evorlage,
      fld("Verwendung", ev, "voll"), fld("Betrag (€)", eb), fld("Datum", ed), fld("Kategorie", ekat), eanteilFeld, ekatHinweis, ehinweis,
      fld("von (wer gezahlt hat)", eemp), h("label", { class: "check voll" }, eweg, " mindert WEG-Topf (z. B. Vorschuss-Rückzahlung)"),
      dateiFeld("Beleg (PDF/Foto, optional)", ebeleg, "voll", { knopf: "Beleg wählen", leer: "kein Beleg gewählt" }),
      fld("Ticket (optional)", evg, "voll"), fld("Notiz", en2, "voll"),
      h("div", { class: "voll" }, h("button", { type: "submit" }, "Einnahme buchen")));

    const formen = { ausgabe: aform, mieteingang: mvs.length ? mform : h("p", { class: "muted" }, "Zuerst unter Daten Objekt, Kontakt und Mietverhaeltnis anlegen."), einnahme: eform };
    anteilZeigen(); eanteilZeigen();   // 0.15.0 (A-215): Anfangszustand der Anteil-Felder
    if (letzteVorlage) uebernehmen(letzteVorlage, `Vorbelegt aus der letzten Ausgabe „${letzteVorlage.verwendung}“ (${letzteVorlage.betrag} €) — Datum und Zahlungsstatus prüfen.`);
    // 0.13.1 (L-58): „letzte Einnahme“ (ohne Miete) belegt den Einnahme-Tab vor — Fix (Luna 10):
    // unabhängig von der Ausgabe-Vorbelegung (kein else), sonst bliebe der Einnahme-Tab im Regelfall leer
    if (vs.letzte_einnahme) euebernehmen(vs.letzte_einnahme, `Vorbelegt aus der letzten Einnahme „${vs.letzte_einnahme.verwendung}“ (${vs.letzte_einnahme.betrag} €) — Datum prüfen.`);
    const zeige = () => {
      for (const [k, f] of Object.entries(formen)) f.hidden = k !== typ.value;
      // 0.13.0-Fix 8 (Sören 25.12.): erst beim Tab-Wechsel auf „Mieteingang“ laden — beim Öffnen
      // des Panels (Standard „Ausgabe“) geht keine Anfrage an /api/mieteingang/…
      if (typ.value === "mieteingang" && !mpositionen.length) ladeMonat();
    };
    typ.addEventListener("change", zeige);
    if (wiederholen) {
      const quelle = await api("/zahlungen/" + encodeURIComponent(wiederholen));
      const betrag = String(quelle.betrag || "");
      if (quelle.richtung === "Einnahme" && quelle.mietverhaeltnis_id) {
        typ.value = "mieteingang"; setze(mv, String(quelle.mietverhaeltnis_id)); mdatum.value = lokalHeute(); mnotiz.value = quelle.notiz || "";
      } else if (quelle.richtung === "Einnahme") {
        typ.value = "einnahme"; ev.value = quelle.verwendung || ""; eb.value = betrag; ed.value = lokalHeute();
        setze(ekat, quelle.kategorie); eemp.value = quelle.empfaenger || ""; en2.value = quelle.notiz || ""; eanteil.value = quelle.steueranteil_prozent || 100; ekatPruefen();   // 0.13.1 (Q-3): „von“ statt Quelle
      } else {
        typ.value = "ausgabe"; vw.value = quelle.verwendung || ""; ab.value = betrag; dr.value = lokalHeute();
        bez.value = "nein"; dz.value = ""; fa.value = quelle.faellig || "";
        setze(kat, quelle.kategorie); setze(st, quelle.steuerart); anteil.value = quelle.steueranteil_prozent || 100; katPruefen(); emp.value = quelle.empfaenger || ""; rnr.value = quelle.rechnungsnr || "";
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

