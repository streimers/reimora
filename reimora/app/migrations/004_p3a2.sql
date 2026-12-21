-- P3a-2: MCP-Aufrufprotokoll ohne Inhalte oder Parameter.
CREATE TABLE mcp_aufruf (
  id INTEGER PRIMARY KEY,
  zeit TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  werkzeug TEXT NOT NULL,
  quelle TEXT NOT NULL DEFAULT 'mcp' CHECK (quelle = 'mcp'),
  dauer_ms INTEGER NOT NULL,
  ok INTEGER NOT NULL CHECK (ok IN (0,1)),
  fehlermeldung TEXT
);
CREATE INDEX idx_mcp_aufruf_zeit ON mcp_aufruf(zeit);
