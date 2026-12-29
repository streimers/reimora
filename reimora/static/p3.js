"use strict";
// Reimora P3 — Admin mit Unterseiten (W0, 0.11.0): Betrieb (Status, Exporte, DB-Abzug) und
// Einstellungen (Auswertungen-Anzeige, Wertelisten). „Dump“ heißt in der Oberfläche überall
// DB-Abzug; Dateinamen und API-Pfade (/api/admin/dump…) bleiben (Tests/Skripte).
// Reine Anzeige/Eingabe; Prüfung, Dateinamen und Sicherungen liegen im Backend.

// ---------------------------------------------------------------- roter Hinweis (alle Ansichten)
async function betriebBanner() {
  try {
    const s = await api("/betrieb/status");
    if (!s.fehler.length) return;
    const main = document.querySelector("main");
    if (!main) return;
    const hinweis = h("a", { class: "err betriebsfehler", href: "#/admin", role: "alert" },
      "Betrieb: ", s.fehler.map((f) => `${({ dump: "DB-Abzug", export: "Export" })[f.lauf] || f.lauf} fehlgeschlagen (${fmtZeit(f.zeit)}): ${f.meldung}`).join(" · "));
    const titel = main.querySelector(".titleRow");
    if (titel) titel.after(hinweis); else main.prepend(hinweis);
  } catch (e) { /* Banner darf nie stören */ }
}
const fmtZeit = (z) => z ? `${fmtD(z.slice(0, 10))} ${z.slice(11, 16)}` : "";
const fmtGroesse = (b) => b >= 1048576 ? (b / 1048576).toFixed(1).replace(".", ",") + " MB" : Math.max(1, Math.round(b / 1024)) + " kB";

// ---------------------------------------------------------------- Admin (W0: #/admin = Betrieb, #/admin/einstellungen)
async function viewAdmin(seite) {
  const einstellungen = seite === "einstellungen";
  const box = h("div");
  rahmen("admin", box, einstellungen ? "Admin · Einstellungen" : "Admin · Betrieb", null, null,
    einstellungen ? "Auswertungen-Anzeige und Wertelisten" : "Betrieb, Exporte und Sicherungen", null,
    einstellungen ? "einstellungen" : "betrieb");
  const msg = h("div");
  const neu = () => viewAdmin(seite);
  await guard(box, async () => {
    box.append(msg);
    if (einstellungen) await adminEinstellungen(box, msg, neu);
    else await adminBetrieb(box, msg, neu);
  });
}

// ---------------------------------------------------------------- Betrieb: Läufe, Exporte, DB-Abzug
async function adminBetrieb(box, msg, neu) {
  const [b, dumps, exporte] = await Promise.all([api("/betrieb/status"), api("/admin/dump"), api("/exporte")]);
  const namen = { dump: "DB-Abzug (täglich 03:00)", export: "Export (am 1. des Monats, 03:00)" };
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
  // 0.14.9 (A-126): von/bis mit dem laufenden Jahr vorbelegen (lokales Datum)
  const jahrJetzt = new Date().getFullYear();
  const von = h("input", { type: "date", class: "filter-datum", value: `${jahrJetzt}-01-01` }),
    bis = h("input", { type: "date", class: "filter-datum", value: `${jahrJetzt}-12-31` }), exMsg = h("div");
  const exportKnopf = (pfad, text) => h("button", { class: "sek", onclick: async () => {
    try {
      const r = await api(pfad, { json: { von: von.value || undefined, bis: bis.value || undefined } });
      exMsg.replaceChildren(h("div", { class: "ok" }, `${text} erstellt: `, h("a", { href: r.download }, r.datei), ` (${fmtGroesse(r.groesse)}, ${r.zeilen} Zeilen)`));
    } catch (e) { meldung(exMsg, e.message); }
  } }, text);
  // WP9: von/bis im Filter-Stil (label.filter-von/-bis), Knopfzeile mit weißen Sek-Knöpfen
  // 1.0.1 (Sören 28.12.): Zeitraum nutzt die Filter-Zeile des Buchungsfilters (mobil zwei gleich
  // breite Felder, Label klein davor) und die Knopfzeilen .admin-row (kein Extra-Einzug)
  const exportBlock = h("div", {},
    h("div", { class: "booking-filters admin-zeitraum" }, h("div", { class: "filter-zeile" },
      fld("von", von, "filter-von"), fld("bis", bis, "filter-bis"))),
    h("div", { class: "row admin-row" }, exportKnopf("/exporte/finanz", "Finanz-Export"), exportKnopf("/exporte/vollexport", "Vollexport")),
    h("p", { class: "muted" }, "Finanz-Export = die Bücher für die Steuer (Jahresblätter + Einnahmen). Vollexport = alle Tabellen lesbar inkl. Verweisliste der Anhänge."),
    h("p", { class: "muted" }, "Ohne Datum: alles."),
    exMsg,
    // WP9: vorhandene Exporte klappbar in h3-Größe, immer sichtbar
    exporte.length ? h("details", { class: "historie" }, h("summary", { class: "h3" }, `Exporte (${exporte.length})`),
      h("div", { class: "liste" }, exporte.map((x) => h("div", { class: "item" }, h("div", { class: "t" }, x.datei), h("div", { class: "s" }, fmtGroesse(x.groesse)),
        h("div", { class: "b" }, h("a", { class: "btn sek", href: x.download }, "laden")))))) : leerText());

  // DB-Abzug (früher „Dump“ — Dateinamen/API bleiben)
  const datei = h("input", { type: "file", accept: ".sqlite,.db,application/vnd.sqlite3" });
  const dumpMsg = h("div");
  const dumpBlock = h("div", {},
    h("div", { class: "row admin-row" }, h("button", { class: "sek", onclick: async () => {
      try { const r = await api("/admin/dump", { method: "POST" }); meldung(dumpMsg, `DB-Abzug ${r.datei} (${fmtGroesse(r.groesse)}) geschrieben.`, "ok"); setTimeout(neu, 1200); }
      catch (e) { meldung(dumpMsg, e.message); } } }, "DB-Abzug jetzt")),
    dumpMsg,
    // WP9: Abzüge klappbar in h3-Größe, immer sichtbar
    dumps.length ? h("details", { class: "historie" }, h("summary", { class: "h3" }, `DB-Abzüge (${dumps.length})`),
      h("div", { class: "liste" }, dumps.map((x) => h("div", { class: "item" }, h("div", { class: "t" }, x.datei),
        h("div", { class: "s" }, `${fmtZeit(x.zeit)} · ${fmtGroesse(x.groesse)}`), h("div", { class: "b" }, h("a", { class: "btn sek", href: x.download }, "herunterladen"))))))
      : leerText(),
    h("h3", {}, "DB-Abzug einspielen"),
    h("p", { class: "warnbox" }, "Ersetzt die gesamte Datenbank durch den gewählten DB-Abzug. Vorher wird der Ist-Stand als „vor-restore-…“ im Backup-Ordner gesichert; Anhang-Dateien bleiben unverändert."),
    dateiFeld("DB-Abzug-Datei (.sqlite)", datei, "", { knopf: "DB-Abzug wählen", leer: "keine Datei gewählt" }),
    h("div", { class: "row admin-row" }, h("button", { class: "gefahr", onclick: async () => {
      if (!datei.files[0]) return meldung(dumpMsg, "Bitte zuerst eine DB-Abzug-Datei wählen");
      if (!await bestaetigen(`Datenbank durch „${datei.files[0].name}“ ersetzen?`, { text: "Vorher wird der Ist-Stand gesichert.", ok: "Ersetzen", gefahr: true })) return;
      const fd = new FormData(); fd.append("datei", datei.files[0]);
      try { const r = await api("/admin/dump/einspielen", { method: "POST", body: fd }); meldung(dumpMsg, `${r.meldung} (Sicherung: ${r.sicherung})`, "ok"); setTimeout(neu, 2500); }
      catch (e) { meldung(dumpMsg, e.message); } } }, "DB-Abzug einspielen")));

  // WP9: Karten-Hüllen entfallen — flache h2-Bereiche; Hinweise (WP9.4) nur hier
  box.append(
    h("h2", {}, "Betrieb"),
    h("p", { class: "muted" }, "Automatisch durch Reimora (Scheduler im Add-on): DB-Abzug täglich 03:00, Export am 1. des Monats 03:00."),
    h("div", { class: "liste" }, ["dump", "export"].map(lauf)),
    h("h2", {}, "Exporte"),
    exportBlock,
    h("h2", {}, "DB-Abzug (Datenbank-Sicherung)"),
    dumpBlock,
    h("h2", {}, "Hinweise"),
    h("p", { class: "muted" }, "Passwort und MCP-Token stehen in den Add-on-Optionen (Home Assistant), nicht in der App."));
}

// ---------------------------------------------------------------- Einstellungen (W0): Auswertungen-Anzeige (W2) + Wertelisten (W1)
async function adminEinstellungen(box, msg, neu) {
  const [konfig, wl] = await Promise.all([api("/einstellungen/auswertung"), api("/wertelisten")]);

  // --- Auswertungen: angezeigte Werte (A-102) — Kacheln bleiben fest, leere Auswahl = Standard (alles)
  const kandidaten = konfig.gruppen.flatMap((g) => g.kandidaten.map((k) => ({ ...k, gruppe: g.name })));
  const auswahl = new Set(konfig.auswahl && konfig.auswahl.length ? konfig.auswahl : kandidaten.map((k) => k.schluessel));
  const synch = () => { for (const cb of box.querySelectorAll(".anzeige-check")) cb.checked = auswahl.has(cb.dataset.schluessel); };
  const anzeigeGruppen = konfig.gruppen.map((g) => h("div", { class: "admin-gruppe" }, h("h3", {}, g.name),
    g.kandidaten.map((k) => {
      const cb = h("input", { type: "checkbox", class: "anzeige-check", "data-schluessel": k.schluessel, checked: auswahl.has(k.schluessel) });
      cb.addEventListener("change", () => { cb.checked ? auswahl.add(k.schluessel) : auswahl.delete(k.schluessel); });
      return h("label", { class: "filter-check" }, cb, k.label);
    })));
  const anzeigeBlock = h("div", {},
    h("p", { class: "muted" }, "Wählt, welche Zeilen der Jahreswert-Blöcke die Auswertungsseite zeigt. Die drei Kacheln (Ausgaben · Einnahmen · WEG-Topf) bleiben immer. Ohne Auswahl gilt der Standard (alles)."),
    h("div", { class: "admin-gruppen" }, anzeigeGruppen),
    h("div", { class: "row" },
      h("button", { class: "sek", onclick: () => { kandidaten.forEach((k) => auswahl.add(k.schluessel)); synch(); } }, "alle"),
      h("button", { class: "sek", onclick: () => { auswahl.clear(); synch(); } }, "keine"),
      h("button", { onclick: async () => {
        try { await api("/einstellungen/auswertung", { method: "PUT", json: { auswahl: [...auswahl] } }); meldung(msg, "Anzeige gespeichert (gilt für alle Geräte).", "ok"); }
        catch (e) { meldung(msg, e.message); } } }, "speichern")));

  box.append(h("h2", {}, "Auswertungen: angezeigte Werte"), anzeigeBlock,
    h("h2", {}, "Wertelisten"), wertelistenBlock(wl, msg, neu));
}

// W1 (A-106/U-17): sechs Listen nach demselben Schema — Text, verwendet-Zähler, Umbenennen (inline,
// auch benutzte), Löschen nur unbenutzte (mit Rückfrage); unten Hinzufügen, bei Buchungskategorie „gilt für“
// und „steuerrelevant“ (0.13.0: filtert Einnahmen in Steuer-Bereich und Export).
const WERTELISTEN_FOLGE = ["kontakt_rolle", "vorgang_kategorie", "eintrag_art", "vertrag_art", "zaehler_einheit", "zahlung_kategorie"];
const GILT = [["ausgabe", "Ausgabe"], ["einnahme", "Einnahme"], ["beide", "beides"]];

function wertelistenBlock(wl, msg, neu) {
  const giltFeld = (wert) => {
    const s = h("select", {}, opts(GILT, wert || "beide"));
    return fld("gilt für", s);
  };
  const gruppe = (key) => {
    const label = (wl.listen || {})[key] || key;
    const eintraege = wl[key] || [];
    const neuText = h("input", { placeholder: "neuer Wert" });
    const neuGrund = h("input", { placeholder: "optional: Begründung" });   // 0.13.1 (L-12)
    const neuGilt = key === "zahlung_kategorie" ? giltFeld("beide") : null;
    const neuSt = key === "zahlung_kategorie" ? h("input", { type: "checkbox", checked: true }) : null;
    const gMsg = h("div");
    const hinweis = key === "zahlung_kategorie"
      ? h("p", { class: "muted" }, "„gilt für“: Formular Ausgabe zeigt Ausgabe + beides, Einnahme zeigt Einnahme + beides. „steuerrelevant“ filtert Einnahmen in Steuer-Bereich und Export (Blatt „Einnahmen“).")
      : h("p", { class: "muted" }, "Alphabetisch; unbenutzte Werte lassen sich sofort löschen, benutzte nur umbenennen.");
    // 0.13.1 (L-09/L-12): Historie je Wert — klappbar, lädt beim ersten Öffnen (Verlauf mit Begründung)
    const historie = (e) => {
      const inhalt = h("div", { class: "liste" });
      // Fix (Luna 7): toggle statt onclick — beim Klick war open noch false, geladen wurde erst beim Zuklappen
      return h("details", { class: "historie", ontoggle: async (ev) => {
        if (!ev.currentTarget.open || inhalt.childNodes.length) return;
        try { const v = await api(`/verlauf?tabelle=werteliste&id=${e.id}`);
          inhalt.replaceChildren(...v.map((x) => h("div", { class: "item" },
            h("div", { class: "t" }, x.aktion), h("div", { class: "s" }, [fmtZeit(x.zeit), x.wer, x.grund].filter(Boolean).join(" · ")))));
        } catch (_) { inhalt.replaceChildren(h("p", { class: "muted pad" }, "Keine.")); }
      } }, h("summary", {}, "Historie"), inhalt);
    };
    const zeile = (e) => {
      let el;   // 1.0.4 (A-219): einheitlicher Eintrag, Aktionen untereinander
      el = eintragZeile({ titel: e.text,
        details: `${e.verwendet} verwendet${e.schluessel ? " · Systemwert" : ""}` +
          (key === "zahlung_kategorie" ? (e.steuerrelevant ? " · steuerrelevant" : " · nicht steuerrelevant") : ""),   // 0.13.1 (L-73): positiv sichtbar
        aktionen: [h("button", { class: "sek", onclick: () => el.replaceWith(bearbeite(e)) }, "umbenennen"),
          e.verwendet ? h("span", { class: "muted" }, "in Benutzung") :
            h("button", { class: "sek", onclick: async () => {
              const b = await bestaetigen(`„${e.text}“ löschen?`, { text: "Nicht wiederherstellbar.", grund: true, ok: "Löschen", gefahr: true });   // 0.13.1 (L-12/Q-4): Begründung optional
              if (!b) return;
              try { await api("/wertelisten/" + e.id, { method: "DELETE", json: { grund: b.grund } }); neu(); }
              catch (err) { meldung(msg, err.message); } } }, "löschen")],
        extra: historie(e) });
      return el;
    };
    const bearbeite = (e) => {
      const text = h("input", { value: e.text, required: true });
      const gilt = key === "zahlung_kategorie" ? giltFeld(e.gilt_fuer) : null;
      const st = key === "zahlung_kategorie" ? h("input", { type: "checkbox", checked: !!e.steuerrelevant }) : null;
      const grund = h("input", { placeholder: "optional: Begründung" });       // 0.13.1 (L-12/Q-4)
      const bMsg = h("div");
      return h("form", { class: "grid", onsubmit: async (ev) => {
        ev.preventDefault();
        try {
          await api("/wertelisten/" + e.id, { method: "PUT", json: { text: text.value, grund: grund.value,
            ...(gilt ? { gilt_fuer: gilt.querySelector("select").value } : {}),
            ...(st ? { steuerrelevant: st.checked ? 1 : 0 } : {}) } });
          neu();
        } catch (err) { meldung(bMsg, err.message); }
      } }, fld("Text", text), gilt, st ? fld("steuerrelevant", st) : null, fld("Begründung", grund, "voll"),
        h("div", { class: "voll" }, h("button", { type: "submit" }, "Speichern"), " ",
          h("button", { type: "button", class: "sek", onclick: () => neu() }, "Abbrechen")), bMsg);
    };
    return h("div", { class: "admin-gruppe" }, h("h3", {}, label), hinweis,   // WP9: nur der Listenname, Zähler entfällt
      h("div", { class: "liste" }, eintraege.map(zeile)),
      h("form", { class: "grid", onsubmit: async (ev) => {
        ev.preventDefault();
        try {
          await api("/wertelisten", { json: { liste: key, text: neuText.value, grund: neuGrund.value,     // 0.13.1 (L-12)
            ...(neuGilt ? { gilt_fuer: neuGilt.querySelector("select").value } : {}),
            ...(neuSt ? { steuerrelevant: neuSt.checked ? 1 : 0 } : {}) } });
          neu();
        } catch (err) { meldung(gMsg, err.message); }
      } }, fld("Hinzufügen", neuText), neuGilt, neuSt ? fld("steuerrelevant", neuSt) : null,
        fld("Begründung", neuGrund, "voll"),
        h("div", { class: "voll" }, h("button", { type: "submit" }, "Hinzufügen"), " ",
          h("button", { type: "button", class: "sek", onclick: () => { neuText.value = ""; if (neuSt) neuSt.checked = true; } }, "Abbrechen"))), gMsg);   // 0.13.1 (L-14)
  };
  return h("div", {}, WERTELISTEN_FOLGE.map(gruppe));
}
