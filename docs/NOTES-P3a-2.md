# NOTES P3a-2 — Reimora 0.3.1

Stand: 2026-12-21 · Umsetzung im Branch `main`, auf Basis von `9d59e63` (P3a-1 / 0.3.0).
Noch nicht committed, gepusht oder auf dem HAOS-Add-on installiert.

## Umgesetzt

### MCP

- `POST /mcp`, JSON-RPC 2.0 / Streamable HTTP, Protokollversion `2025-06-18`; `GET` → 405,
  `notifications/initialized` → 204, `initialize`, `tools/list`, `tools/call` und `ping`.
- Eigene Add-on-Option `mcp_token`; Bearer oder `X-Api-Key`, `hmac.compare_digest`. Leerer Token
  schaltet MCP mit 404 ab. Der Endpunkt braucht keinen App-Login; die bestehende Login-Middleware
  schützt weiter `/api`.
- 1 MiB maximale Anfrage, 50 Datensätze je Ergebnisliste, 64 KiB maximale JSON-Antwort sowie
  60 Anfragen je Minute und Token (429). JSON-RPC-Nachrichten ohne ID werden ohne Ausführung
  mit 204 quittiert; damit führen ID-lose `tools/call`-Nachrichten keine Schreiboperation aus.
  Erfolgs- und Fehlerantworten sind begrenzt; eine gekürzte Erfolgsantwort meldet ausdrücklich,
  dass der Aufruf bereits ausgeführt wurde.
- 21 Werkzeuge aus `BUILD-P3a.md` Abschnitt 1; alle rufen vorhandene geprüfte Backend-Funktionen
  auf. Schreibpfade sind mit Quelle `mcp` protokolliert.
- Tabelle `mcp_aufruf` per Migration `004_p3a2.sql`. Das Audit enthält keine Werkzeugparameter,
  Faktwerte oder sonstige Inhalte; bei Fehlern wird nur die Fehlerklasse protokolliert. Die
  JSON-RPC-Fehlermeldung `-32000` enthält weiterhin den konkreten Fehler für den MCP-Aufrufer.

### Nachbesserungen

- Google-OAuth-Redirect auf `http://localhost:8765/`; Admin-Hinweis erklärt das Kopieren der
  vollständigen Rückgabeadresse.
- Dokumente können nach Bestätigung und mit Grund echt gelöscht werden. Das Änderungsprotokoll
  erhält den Löschvorgang; Fakten werden entfernt. Datei und FTS-Eintrag werden bereinigt. Bezüge
  aus Eintragsanhängen und Zahlungsbelegen werden mit eigenem Verlauf gelöst. Bei einer weiteren
  Dokumentreferenz mit demselben SHA-256 bleibt die Datei erhalten.
- Ausgeblendete Dokumente sind per Schalter auffindbar, im Detail und Download gezielt abrufbar
  und wieder einblendbar. Standardliste bleibt auf sichtbare Dokumente begrenzt.
- Fakten-Knopf erscheint nur für eine der sechs unterstützten Arten bei `text_stand=ok`; Bilder
  bzw. Scans erhalten den neutralen Hinweis „Kein Text lesbar (Foto oder gescanntes PDF)“.
- „Hermes antwortet“ wird im Hermes-Abschnitt angezeigt. Betriebsjobs zeigen nach Abschluss
  Ergebnis oder Fehler; Statuszeiten haben Mikrosekundenauflösung, damit schnell wiederholte Läufe
  unterscheidbar bleiben. Eingangshinweis nennt, dass erst abgelegte Dokumente gespiegelt werden.
- Service-Worker-Shell auf `reimora-shell-v5` angehoben, damit geänderte PWA-Dateien neu geladen
  werden.

## Verifikation

- `./scripts/test.sh`: **173 bestanden** (32,48 s).
- `node --check` für `app.js`, `p2.js`, `p3.js`, `sw.js`: bestanden.
- `git diff --check`: bestanden.
- `yq -e '.version == "0.3.1" and .schema.mcp_token == "password"' reimora/config.yaml`: `true`.
- Kein Live-Smoke gegen das installierte Add-on: kein Token gesetzt, kein Add-on-Update, keine
  Migration der Live-Datenbank und keine Hermes-/Supervisor-Konfiguration verändert.

## Vor Live-Abnahme

1. Vor dem Add-on-Update HA-Backup erstellen; Migration 004 erhöht `user_version` von 3 auf 4.
2. Sören setzt über die Add-on-Konfiguration einen eigenen `mcp_token` (nicht `access_password`)
   und startet/aktualisiert Reimora.
3. Danach Live-Smoke mit Token: `initialize`, Werkzeugliste, ein Lese- und ein Schreibwerkzeug,
   anschließend `mcp_aufruf` prüfen. Google- und Betriebsjobs separat nur mit aktivierter
   Verbindung testen.
4. Hermes-MCP-Client-Konfiguration bleibt ein separater Vorschlag; sie wurde hier nicht geändert.

P3b (Chat-Fenster und neue AI-Funktionen) ist ausdrücklich nicht enthalten.
