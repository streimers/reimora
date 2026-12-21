"use strict";
// Reimora P3a — Dokument-Detail mit Fakten, Admin (Google, Hermes, Betrieb), roter Betriebshinweis.
// Reine Anzeige/Eingabe; Prüfung, Typen und Belegstellen liegen im Backend.

// ---------------------------------------------------------------- roter Hinweis (alle Ansichten)
async function betriebBanner() {
  try {
    const s = await api("/betrieb/status");
    if (!s.fehler.length) return;
    const main = document.querySelector("main");
    if (!main) return;
    main.prepend(h("a", { class: "err betriebsfehler", href: "#/admin" },
      "⚠ Betrieb: ", s.fehler.map((f) => `${({ dump: "Dump", spiegel: "Drive-Spiegel", eingang: "Drive-Eingang" })[f.lauf] || f.lauf} fehlgeschlagen (${fmtZeit(f.zeit)}): ${f.meldung}`).join(" · ")));
  } catch (e) { /* Banner darf nie stören */ }
}
const fmtZeit = (z) => z ? `${fmtD(z.slice(0, 10))} ${z.slice(11, 16)}` : "";

// ---------------------------------------------------------------- Dokument-Detail
async function viewDokument(id) {
  const box = h("div"); rahmen("dokumente", box);
  await guard(box, async () => {
    const versteckt = hashQuery().get("ausgeblendet") === "1";
    const q = versteckt ? "?ausgeblendet=true" : "";
    const d = await api(`/dokumente/${id}${q}`);
    const msg = h("div");
    const fb = h("div");
    const kopf = h("div", { class: "liste" }, h("div", { class: "item" }, h("div", { class: "t" }, d.titel),
      h("div", { class: "s" }, [h("span", { class: "tag" }, d.kategorie), d.ausgeblendet ? h("span", { class: "tag rot" }, "ausgeblendet") : null, [d.datum && fmtD(d.datum), d.dateiname].filter(Boolean).join(" · ")]),
      h("div", { class: "b" }, h("a", { class: "btn sek", href: `/api/dokumente/${d.id}/download${q}` }, "öffnen"))));
    box.replaceChildren(h("p", {}, h("a", { href: "#/dokumente" + (versteckt ? "?ausgeblendet=1" : "") }, "← Dokumente")), kopf, msg, h("h2", {}, "Fakten"), fb);
    await faktenZeigen(d, fb, msg);
  });
}

async function faktenZeigen(d, fb, msg) {
  const f = await api(`/dokumente/${d.id}/fakten`);
  const nochDa = () => document.body.contains(fb);
  const neu = () => faktenZeigen(d, fb, msg);
  const artSel = h("select", { onchange: async () => {
    try { await api(`/dokumente/${d.id}/art`, { json: { art: artSel.value } }); neu(); } catch (e) { meldung(msg, e.message); } } },
    opts(f.arten, f.art || "", f.art_vorschlag ? `aus Kategorie: ${f.art_vorschlag}` : "– keine Art –"));
  artSel.value = f.art || "";
  const job = f.auslesen;
  const laeuft = job && job.status === "laeuft";
  const kannLesen = f.arten.includes(f.art_effektiv) && d.mime === "application/pdf" && f.text_stand === "ok";
  const hinweis = d.mime.startsWith("image/") || f.text_stand === "leer" ? "Kein Text lesbar (Foto oder gescanntes PDF)"
    : d.mime !== "application/pdf" ? "Fakten auslesen ist nur für PDF-Dokumente mit Textebene verfügbar."
    : f.text_stand === "fehler" ? "Der PDF-Text konnte nicht gelesen werden."
    : !f.arten.includes(f.art_effektiv) ? "Für diese Art gibt es keine Faktenliste."
    : f.text_stand !== "ok" ? "Die Textebene wurde noch nicht geprüft." : null;
  const knopf = kannLesen ? h("button", { disabled: laeuft, onclick: async () => {
    try { await api(`/dokumente/${d.id}/fakten/auslesen`, { method: "POST" }); neu(); } catch (e) { meldung(msg, e.message); } } },
    laeuft ? "liest …" : "Fakten auslesen") : null;
  const vorschlag = (x) => {
    const w = h("input", { value: x.wert, class: "breit" });
    return h("div", { class: "item eintrag" }, h("div", { class: "t" }, x.label), h("div", { class: "s" }, w),
      h("div", { class: "s" }, `Seite ${x.beleg_seite}: „${x.beleg_zitat}“`),
      h("div", { class: "b" }, h("button", { onclick: async () => {
        try { await api(`/dokumente/${d.id}/fakten/${x.id}/bestaetigen`, { json: w.value !== x.wert ? { wert: w.value } : {} }); neu(); }
        catch (e) { meldung(msg, e.message); } } }, "bestätigen"), " ",
        h("button", { class: "sek", onclick: async () => {
          try { await api(`/dokumente/${d.id}/fakten/${x.id}/verwerfen`, { method: "POST" }); neu(); } catch (e) { meldung(msg, e.message); } } }, "verwerfen")));
  };
  const bestaetigt = (x) => h("div", { class: "item" }, h("div", { class: "t" }, x.label), h("div", { class: "s" }, x.wert),
    h("div", { class: "s" }, `Seite ${x.beleg_seite}: „${x.beleg_zitat}“ · bestätigt ${fmtD((x.bestaetigt_am || "").slice(0, 10))}`),
    h("div", { class: "b" }, h("button", { class: "sek", onclick: async () => {
      if (!confirm("Bestätigten Fakt verwerfen?")) return;
      try { await api(`/dokumente/${d.id}/fakten/${x.id}/verwerfen`, { method: "POST" }); neu(); } catch (e) { meldung(msg, e.message); } } }, "verwerfen")));
  fb.replaceChildren(h("div", {},          // h() lässt null aus (native replaceChildren würde „null“ schreiben)
    h("div", { class: "row" }, h("label", { class: "row" }, "Art ", artSel), knopf),
    h("p", { class: "muted" }, "Der Text dieses Dokuments geht an Hermes/das Modell (ca. 0,2–1 ct je Auslesen). Es wird nur auf Knopfdruck gelesen; Vorschläge gelten erst nach deiner Bestätigung."),
    hinweis ? h("p", { class: "warnbox" }, hinweis) : null,
    job && job.status === "fehler" ? h("div", { class: "err" }, job.meldung) : null,
    job && job.status === "fertig" && job.unvollstaendig ? h("div", { class: "warnbox" }, "Ergebnis unvollständig — mindestens ein Abschnitt konnte nicht gelesen werden.") : null,
    job && job.hinweise && job.hinweise.length ? h("details", {}, h("summary", {}, `${job.hinweise.length} Hinweise`), h("ul", {}, job.hinweise.map((t) => h("li", {}, t)))) : null,
    laeuft ? h("p", { class: "muted" }, job.meldung) : null,
    f.vorschlaege.length ? h("div", {}, h("h2", {}, "Vorschläge"), h("div", { class: "liste" }, f.vorschlaege.map(vorschlag))) : null,
    h("h2", {}, "Bestätigte Fakten"),
    f.bestaetigt.length ? h("div", { class: "liste" }, f.bestaetigt.map(bestaetigt)) : h("p", { class: "muted" }, "Noch keine bestätigten Fakten.")));
  if (laeuft) setTimeout(() => { if (nochDa()) neu().catch(() => {}); }, 2500);
}

// ---------------------------------------------------------------- Admin
async function viewAdmin() {
  const box = h("div"); rahmen("mehr", box);
  const msg = h("div");
  const neu = () => viewAdmin();
  await guard(box, async () => {
    const [g, hm, b] = await Promise.all([api("/admin/google"), api("/admin/hermes"), api("/betrieb/status")]);
    const code = h("input", { placeholder: "Code oder ganze http://localhost:8765/?code=… -Adresse einfügen", class: "breit" });
    const urlBox = h("div");
    const google = h("div", {},
      h("p", {}, "Status: ", h("span", { class: "tag " + (g.verbunden ? "blau" : "gelb") }, g.verbunden ? "verbunden" : "nicht verbunden")),
      !g.aktiviert ? h("p", { class: "warnbox" }, "Google ist aus. Zum Einschalten in Home Assistant → Einstellungen → Add-ons → Reimora → Konfiguration „google_aktiv“ aktivieren und das Add-on neu starten.") : null,
      g.aktiviert && !g.client_vorhanden ? h("p", { class: "warnbox" }, "client_secret.json fehlt im Ordner .geheim.") : null,
      g.aktiviert && g.client_vorhanden ? h("div", { class: "row" },
        h("button", { class: "sek", onclick: async () => {
          try { const r = await api("/admin/google/url", { method: "POST" });
            urlBox.replaceChildren(h("p", {}, "Nach der Zustimmung erscheint eine nicht ladende Seite. Kopiere die komplette Adresszeile aus der Browserleiste und füge sie hier ein."),
              h("p", {}, h("a", { href: r.url, target: "_blank", rel: "noopener" }, "Google-Anmeldung öffnen")), code,
              h("div", { class: "row" }, h("button", { onclick: async () => {
                try { await api("/admin/google/code", { json: { code: code.value } }); neu(); } catch (e) { meldung(msg, e.message); } } }, "verbinden")));
          } catch (e) { meldung(msg, e.message); } } }, g.verbunden ? "neu verbinden" : "verbinden"),
        g.verbunden ? h("button", { class: "sek", onclick: async () => { if (!confirm("Google-Zugang entfernen?")) return;
          try { await api("/admin/google/abmelden", { method: "POST" }); neu(); } catch (e) { meldung(msg, e.message); } } }, "abmelden") : null) : null,
      urlBox);
    const hurl = h("input", { value: hm.url }), htok = h("input", { type: "password", autocomplete: "off", placeholder: hm.token_gesetzt ? "(gesetzt — leer lassen = behalten)" : "Token (access_password von Hermes)" }),
      hca = h("textarea", { rows: 4, placeholder: hm.ca_vorhanden ? "(CA vorhanden — leer lassen = behalten)" : "-----BEGIN CERTIFICATE----- …" });
    const hmMsg = h("div");
    const hermes = h("form", { class: "grid", onsubmit: async (e) => { e.preventDefault();
      try { await api("/admin/hermes", { method: "PUT", json: { url: hurl.value, token: htok.value, ca_pem: hca.value } }); neu(); } catch (er) { meldung(msg, er.message); } } },
      hmMsg,
      h("p", { class: "voll" }, "Status: ", h("span", { class: "tag " + (hm.token_ok && hm.ca_vorhanden ? "blau" : "gelb") }, hm.token_ok && hm.ca_vorhanden ? "eingerichtet" : "unvollständig")),
      fld("Adresse", hurl, "voll"), fld("Token", htok, "voll"), fld("CA-Zertifikat (PEM)", hca, "voll"),
      h("div", { class: "voll row" }, h("button", { type: "submit" }, "speichern"),
        h("button", { type: "button", class: "sek", onclick: async () => {
          try { await api("/admin/hermes/pruefen", { method: "POST" }); meldung(hmMsg, "Hermes antwortet.", "ok"); } catch (e) { meldung(hmMsg, e.message); } } }, "Verbindung prüfen")));
    const namen = { dump: "Dump (03:00)", spiegel: "Drive-Spiegel (nach dem Dump)", eingang: "Drive-Eingang (03:20)" };
    const lauf = (k) => {
      const v = b.laeufe[k];
      const info = h("div", { class: "s" }, v ? `${fmtZeit(v.zeit)} · ${v.meldung}` : "noch nicht gelaufen");
      const badge = h("span", { class: "tag " + (v ? (v.ok ? "blau" : "rot") : "") }, v ? (v.ok ? "ok" : "Fehler") : "");
      const button = h("button", { class: "sek", onclick: async () => {
        const vorher = b.laeufe[k]?.zeit || "";
        try {
          await api("/betrieb/lauf", { json: { lauf: k } });
          meldung(msg, "Läuft im Hintergrund …", "ok");
          for (let i = 0; i < 600; i++) {
            await new Promise((resolve) => setTimeout(resolve, 1000));
            if (!document.body.contains(info)) return;
            const status = await api("/betrieb/status");
            const neu = status.laeufe[k];
            if (neu && neu.zeit !== vorher) {
              info.textContent = `${fmtZeit(neu.zeit)} · ${neu.meldung}`;
              badge.className = "tag " + (neu.ok ? "blau" : "rot"); badge.textContent = neu.ok ? "ok" : "Fehler";
              const zusatz = k === "eingang" ? " — wird erst nach dem Ablegen gespiegelt" : "";
              meldung(msg, `${namen[k]}: ${neu.ok ? "ok" : "Fehler"} — ${neu.meldung} (${fmtZeit(neu.zeit)})${zusatz}`, neu.ok ? "ok" : "err");
              return;
            }
          }
          if (document.body.contains(msg)) meldung(msg, "Der Lauf dauert noch. Das Ergebnis steht nach Abschluss hier im Betriebsstatus.", "ok");
        } catch (e) { meldung(msg, e.message); }
      } }, "jetzt");
      return h("div", { class: "item" }, h("div", { class: "t" }, namen[k]), info,
        h("div", { class: "b" }, badge, " ", button));
    };
    box.replaceChildren(h("h2", {}, "Admin"), msg,
      h("h2", {}, "Betrieb"), h("div", { class: "liste" }, ["dump", "spiegel", "eingang"].map(lauf)),
      h("h2", {}, "Google (Drive-Spiegel und -Eingang)"), google,
      h("h2", {}, "Hermes (Faktenauslesen)"), hermes);
  });
}
