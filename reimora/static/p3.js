"use strict";
// Reimora P3 — Admin (Betrieb, Exporte, Dump) und roter Betriebshinweis.
// Reine Anzeige/Eingabe; Prüfung, Dateinamen und Sicherungen liegen im Backend.

// ---------------------------------------------------------------- roter Hinweis (alle Ansichten)
async function betriebBanner() {
  try {
    const s = await api("/betrieb/status");
    if (!s.fehler.length) return;
    const main = document.querySelector("main");
    if (!main) return;
    const hinweis = h("a", { class: "err betriebsfehler", href: "#/admin", role: "alert" },
      "Betrieb: ", s.fehler.map((f) => `${({ dump: "Dump", export: "Export" })[f.lauf] || f.lauf} fehlgeschlagen (${fmtZeit(f.zeit)}): ${f.meldung}`).join(" · "));
    const titel = main.querySelector(".titleRow");
    if (titel) titel.after(hinweis); else main.prepend(hinweis);
  } catch (e) { /* Banner darf nie stören */ }
}
const fmtZeit = (z) => z ? `${fmtD(z.slice(0, 10))} ${z.slice(11, 16)}` : "";
const fmtGroesse = (b) => b >= 1048576 ? (b / 1048576).toFixed(1).replace(".", ",") + " MB" : Math.max(1, Math.round(b / 1024)) + " kB";

// ---------------------------------------------------------------- Admin
async function viewAdmin() {
  const box = h("div"); rahmen("admin", box, "Admin", null, null, "Betrieb, Exporte und Sicherungen");
  const msg = h("div");
  const neu = () => viewAdmin();
  await guard(box, async () => {
    const [b, dumps, exporte, faell] = await Promise.all([api("/betrieb/status"), api("/admin/dump"), api("/exporte"), api("/einstellungen/faelligkeitstag")]);
    const namen = { dump: "Dump (täglich 03:00)", export: "Export (am 1. des Monats, 03:00)" };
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
            const n = status.laeufe[k];
            if (n && n.zeit !== vorher) {
              info.textContent = `${fmtZeit(n.zeit)} · ${n.meldung}`;
              badge.className = "tag " + (n.ok ? "blau" : "rot"); badge.textContent = n.ok ? "ok" : "Fehler";
              meldung(msg, `${namen[k]}: ${n.ok ? "ok" : "Fehler"} — ${n.meldung} (${fmtZeit(n.zeit)})`, n.ok ? "ok" : "err");
              return;
            }
          }
          if (document.body.contains(msg)) meldung(msg, "Der Lauf dauert noch. Das Ergebnis steht nach Abschluss hier im Betriebsstatus.", "ok");
        } catch (e) { meldung(msg, e.message); }
      } }, "jetzt");
      return h("div", { class: "item" }, h("div", { class: "t" }, namen[k]), info, h("div", { class: "b" }, badge, " ", button));
    };

    // Exporte
    const von = h("input", { type: "date" }), bis = h("input", { type: "date" }), exMsg = h("div");
    const exportKnopf = (pfad, text) => h("button", { onclick: async () => {
      try {
        const r = await api(pfad, { json: { von: von.value || undefined, bis: bis.value || undefined } });
        exMsg.replaceChildren(h("div", { class: "ok" }, `${text} erstellt: `, h("a", { href: r.download }, r.datei), ` (${fmtGroesse(r.groesse)}, ${r.zeilen} Zeilen)`));
      } catch (e) { meldung(exMsg, e.message); }
    } }, text);
    const exportBlock = h("div", {},
      h("div", { class: "grid" }, fld("von (optional)", von), fld("bis (optional)", bis)),
      h("div", { class: "row" }, exportKnopf("/exporte/finanz", "Finanz-Export"), exportKnopf("/exporte/vollexport", "Vollexport")),
      h("p", { class: "muted" }, "Finanz-Export = die Bücher für die Steuer (Jahresblätter + Einnahmen). Vollexport = alle Tabellen lesbar inkl. Verweisliste der Anhänge. Ohne Datum: alles."),
      exMsg,
      exporte.length ? h("details", {}, h("summary", {}, `${exporte.length} vorhandene Exporte`),
        h("div", { class: "liste" }, exporte.map((x) => h("div", { class: "item" }, h("div", { class: "t" }, x.datei), h("div", { class: "s" }, fmtGroesse(x.groesse)),
          h("div", { class: "b" }, h("a", { class: "btn sek", href: x.download }, "laden")))))) : h("p", { class: "muted" }, "Noch keine Exporte."));

    // Dump
    const datei = h("input", { type: "file", accept: ".sqlite,.db,application/vnd.sqlite3" });
    const dumpMsg = h("div");
    const dumpBlock = h("div", {},
      h("div", { class: "row" }, h("button", { onclick: async () => {
        try { const r = await api("/admin/dump", { method: "POST" }); meldung(dumpMsg, `Dump ${r.datei} (${fmtGroesse(r.groesse)}) geschrieben.`, "ok"); setTimeout(neu, 1200); }
        catch (e) { meldung(dumpMsg, e.message); } } }, "Dump jetzt")),
      dumpMsg,
      dumps.length ? h("div", { class: "liste" }, dumps.map((x) => h("div", { class: "item" }, h("div", { class: "t" }, x.datei),
        h("div", { class: "s" }, `${fmtZeit(x.zeit)} · ${fmtGroesse(x.groesse)}`), h("div", { class: "b" }, h("a", { class: "btn sek", href: x.download }, "herunterladen")))))
        : h("p", { class: "muted" }, "Noch keine Dumps."),
      h("h3", {}, "Dump einspielen"),
      h("p", { class: "warnbox" }, "Ersetzt die gesamte Datenbank durch den gewählten Dump. Vorher wird der Ist-Stand als „vor-restore-…“ im Backup-Ordner gesichert; Anhang-Dateien bleiben unverändert."),
      dateiFeld("Dump-Datei (.sqlite)", datei, "", { knopf: "Dump wählen", leer: "keine Datei gewählt" }),
      h("div", { class: "row" }, h("button", { class: "gefahr", onclick: async () => {
        if (!datei.files[0]) return meldung(dumpMsg, "Bitte zuerst eine Dump-Datei wählen");
        if (!await bestaetigen(`Datenbank durch „${datei.files[0].name}“ ersetzen?`, { text: "Vorher wird der Ist-Stand gesichert.", ok: "Ersetzen", gefahr: true })) return;
        const fd = new FormData(); fd.append("datei", datei.files[0]);
        try { const r = await api("/admin/dump/einspielen", { method: "POST", body: fd }); meldung(dumpMsg, `${r.meldung} (Sicherung: ${r.sicherung})`, "ok"); setTimeout(neu, 2500); }
        catch (e) { meldung(dumpMsg, e.message); } } }, "Dump einspielen")));

    // Einstellungen
    const ftag = h("input", { type: "number", min: 1, max: 28, value: faell.faelligkeitstag, class: "num-kurz" });
    const einstellungen = h("div", { class: "row" }, "Miete fällig am ", ftag, ". des Monats ",
      h("button", { class: "sek", onclick: async () => { try { await api("/einstellungen/faelligkeitstag", { method: "PUT", json: { faelligkeitstag: +ftag.value } }); meldung(msg, "Gespeichert (gilt für neue Mietverhältnisse).", "ok"); } catch (e) { meldung(msg, e.message); } } }, "speichern"));

    box.replaceChildren(msg,
      h("section", { class: "admin-section" }, h("h2", {}, "Betrieb"), h("div", { class: "liste" }, ["dump", "export"].map(lauf))),
      h("section", { class: "admin-section" }, h("h2", {}, "Exporte"), exportBlock),
      h("section", { class: "admin-section" }, h("h2", {}, "Dump (Datenbank-Sicherung)"), dumpBlock),
      h("section", { class: "admin-section" }, h("h2", {}, "Einstellungen"), einstellungen),
      h("p", { class: "muted" }, "Passwort und MCP-Token stehen in den Add-on-Optionen (Home Assistant), nicht in der App."));
  });
}
