#!/usr/bin/env python3
"""Endkunden-Validierung für Reimora (UI, Funktion, Mobil, Dashboard).

Was passiert:
  1. Kopie-Modus (Standard): startet eine eigene Reimora-Instanz (aus diesem Repo, Port 9141)
     auf einer frischen Kopie der Live-Datenbank. Schreiben ist dort gefahrlos.
  2. Browser (agent-browser/Chromium) läuft alle Seiten in Desktop (1280x900) und Mobil
     (390x844) ab: JS-Fehler, Konsole, HTTP >= 400, horizontaler Überlauf, Doppelte-€/
     undefined/NaN, aria-current, Überschrift, Screenshot je Seite.
  3. Funktionsflüsse: Login, Buchung erfassen, Ticket erfassen + löschen, Suche, Dashboard-Zahl
     == API, Mobil-Navigation (Tabbar, Daten-Übersicht, FAB).
  3b. Filter-Matrix (0.13.3): Tickets (leer = alle, je Status/Kategorie/Tag/Kontakt, ODER, Zurücksetzen,
     API ?kategorie=) und Buchungen (leer, Status, Kombination, Kategorie, alle Jahre, WEG-Relevanz).
  4. Live-Smoke gegen die laufende Add-on-Instanz (nur lesend, ohne Login):
     /api/health-Version == Repo-Version, Statische Dateien + SW-Version vorhanden.
  5. Bericht: out/validierung/<stamp>/bericht.md + bericht.json, Exit-Code 1 bei FAIL.

Aufruf (aus reimora-addon/):
  python3 scripts/validierung.py                # alles
  python3 scripts/validierung.py --nur-seiten   # nur Seiten-Checks
  python3 scripts/validierung.py --nur-flows
  python3 scripts/validierung.py --kein-live    # ohne Live-Smoke
  python3 scripts/validierung.py --baseline     # Screenshots mit tests/e2e/baseline/*.png
                                                 # vergleichen (nur Hinweis, kein FAIL)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BASE = Path("/config/.hermes/cache/reimora-validierung")
LIVE_DB = Path("/share/reimora/Datenbank/reimora.sqlite")
LIVE_URL = "http://192.168.179.190:9130"
PORT = 9141
URL = f"http://127.0.0.1:{PORT}"
AB = os.environ.get("AGENT_BROWSER", "agent-browser")
DEVLIB = "/config/.hermes/cache/devlibs:/config/.hermes/mietwohnung/pylibs"
BASELINE_DIR = REPO / "tests" / "e2e" / "baseline"

VP_DESKTOP = (1280, 900)
VP_MOBIL = (390, 844)

# ----------------------------------------------------------------- Werkzeuge


class Bericht:
    def __init__(self) -> None:
        self.eintraege: list[dict] = []

    def ok(self, titel: str, detail: str = "") -> None:
        self.eintraege.append({"st": "PASS", "titel": titel, "detail": detail})
        print(f"  PASS  {titel}" + (f" — {detail}" if detail else ""))

    def fail(self, titel: str, detail: str = "") -> None:
        self.eintraege.append({"st": "FAIL", "titel": titel, "detail": detail})
        print(f"  FAIL  {titel}" + (f" — {detail}" if detail else ""))

    def warn(self, titel: str, detail: str = "") -> None:
        self.eintraege.append({"st": "WARN", "titel": titel, "detail": detail})
        print(f"  WARN  {titel}" + (f" — {detail}" if detail else ""))

    def check(self, bedingung: bool, titel: str, detail: str = "") -> bool:
        (self.ok if bedingung else self.fail)(titel, detail)
        return bool(bedingung)

    @property
    def fails(self) -> list[dict]:
        return [e for e in self.eintraege if e["st"] == "FAIL"]

    @property
    def warns(self) -> list[dict]:
        return [e for e in self.eintraege if e["st"] == "WARN"]


def sh(args: list[str], timeout: int = 90, cwd: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, cwd=cwd)


class Browser:
    def __init__(self, session: str) -> None:
        self.session = session
        self._n = 0

    def ab(self, *args: str, timeout: int = 90, json_out: bool = False):
        r = sh([AB, "--session", self.session, *args], timeout=timeout)
        out = (r.stdout or "").strip()
        if json_out:
            try:
                return json.loads(out)
            except ValueError:
                return {"roh": out, "stderr": r.stderr[-400:], "rc": r.returncode}
        return out

    # -- Grundbefehle ------------------------------------------------------
    def open(self, url: str) -> None:
        self.ab("open", url, timeout=60)

    def reload(self) -> None:
        self.ab("reload", timeout=60)

    def viewport(self, w: int, h: int) -> None:
        self.ab("set", "viewport", str(w), str(h))

    def eval(self, js: str):
        # Fix (Luna 1): errors --clear gehört NICHT in eval — wait_bis() ruft eval in der
        # Schleife und würde die JS-Fehler löschen, bevor seiten_pruefen() sie ausliest.
        # Geleert wird nur gezielt über fehler_leeren() vor dem Öffnen einer Seite.
        out = self.ab("eval", js, timeout=60)
        # agent-browser druckt das Ergebnis als JSON (Strings gequotet, Objekte als JSON)
        try:
            val = json.loads(out)
            if isinstance(val, str):
                try:
                    return json.loads(val)
                except ValueError:
                    return val
            return val
        except ValueError:
            return out

    def wait_bis(self, js: str, timeout: float = 12.0) -> bool:
        ende = time.time() + timeout
        while time.time() < ende:
            val = self.eval(js)
            if val:
                return True
            time.sleep(0.25)
        return False

    def screenshot(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.ab("screenshot", str(path), timeout=60)

    def errors(self) -> list:
        d = self.ab("errors", "--json", json_out=True) or {}
        return ((d.get("data") or {}).get("errors") or []) if isinstance(d, dict) else []

    def console_errors(self) -> list[str]:
        d = self.ab("console", "--json", json_out=True) or {}
        msgs = ((d.get("data") or {}).get("messages") or []) if isinstance(d, dict) else []
        bad = []
        for m in msgs:
            if isinstance(m, dict):
                lvl = str(m.get("type") or m.get("level") or "").lower()
                if lvl in ("error", "assert"):
                    bad.append(str(m.get("text") or m.get("message") or m)[:200])
            elif isinstance(m, str) and "error" in m.lower():
                bad.append(m[:200])
        return bad

    def net_fehler(self) -> list[str]:
        d = self.ab("network", "requests", "--json", json_out=True) or {}
        reqs = ((d.get("data") or {}).get("requests") or []) if isinstance(d, dict) else []
        out = []
        for r in reqs:
            if not isinstance(r, dict):
                continue
            st = r.get("status")
            url = str(r.get("url") or "")
            if isinstance(st, int) and st >= 400 and "/api/" in url:
                out.append(f"{st} {url.replace(URL, '')[:120]}")
        return out

    def axe(self) -> dict:
        d = self.ab("a11y", "--json", json_out=True) or {}
        return (d.get("data") or {}) if isinstance(d, dict) else {}

    def fehler_leeren(self) -> None:
        """Fix (Luna 1): JS-Fehlerliste gezielt leeren — nicht in eval() (wischt wait_bis-Fehler weg);
        hier nur EINMAL vor dem ersten Laden der App, denn Hash-Routen laden das Dokument nicht neu
        und ein Ladefehler fällt deshalb genau einmal, beim ersten open(), an."""
        self.ab("errors", "--clear")

    def logs_leeren(self) -> None:
        """Console/Netzwerk pro Seite leeren — ohne die JS-Fehlerliste anzutasten."""
        self.ab("console", "--clear")
        self.ab("network", "requests", "--clear")

    def clear_logs(self) -> None:
        self.ab("errors", "--clear")
        self.ab("console", "--clear")
        self.ab("network", "requests", "--clear")

    def close(self) -> None:
        self.ab("close", timeout=30)


# ----------------------------------------------------------------- Server


def db_kopie(ziel: Path) -> None:
    ziel.parent.mkdir(parents=True, exist_ok=True)
    for p in ziel.parent.iterdir():
        p.unlink()
    src = sqlite3.connect(f"file:{LIVE_DB}?mode=ro", uri=True)
    dst = sqlite3.connect(str(ziel))
    src.backup(dst)
    dst.close()
    src.close()


def server_starten(data_dir: Path, options: Path) -> subprocess.Popen:
    env = dict(os.environ)
    env.update({
        "REIMORA_DATA_DIR": str(data_dir),
        "REIMORA_OPTIONS_JSON": str(options),
        "PYTHONPATH": DEVLIB,
    })
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
         "--port", str(PORT), "--no-proxy-headers", "--no-server-header", "--log-level", "warning"],
        cwd=str(REPO / "reimora"), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )


def warten_health(timeout: float = 30.0) -> bool:
    ende = time.time() + timeout
    while time.time() < ende:
        try:
            with urllib.request.urlopen(f"{URL}/api/health", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def repo_version() -> str:
    txt = (REPO / "reimora" / "app" / "config.py").read_text()
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', txt, re.M)
    return m.group(1) if m else "?"


# ----------------------------------------------------------------- Seiten


PAGE_EVAL = r"""
(() => {
  const sichtbar = (el) => !!(el && el.getClientRects().length > 0);
  const h1 = [...document.querySelectorAll("h1")].find(sichtbar);
  const text = document.body.innerText || "";
  const bad = (text.match(/\bundefined\b|\bNaN\b|€\s*€|\{\{|\}\}|\[object Object\]/g) || []).slice(0, 5);
  const err = (text.match(/Fehler[^\n]{0,60}|nicht geladen|Internal Server Error|HTTP 5\d\d/g) || []).slice(0, 5);
  const ariac = [...document.querySelectorAll('[aria-current="page"]')].filter(sichtbar).length;
  const overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  const main = document.querySelector("main");
  return JSON.stringify({
    hash: location.hash,
    h1: h1 ? h1.innerText.trim() : null,
    len: main ? main.innerText.trim().length : 0,
    overflow,
    ariac,
    bad,
    err,
    dialog: !!document.querySelector("[role=dialog]"),
  });
})()
"""


def routen_aus_db(db: Path) -> list[tuple[str, str, str | None]]:
    """(name, hash, erwarteter h1-Teil oder None = nur „nicht leer“, Detailseiten 0.13.0). IDs aus der DB-Kopie."""
    c = sqlite3.connect(str(db))
    q = lambda sql: c.execute(sql).fetchone()[0]
    zahlung_id = q("select id from zahlung order by id desc limit 1")
    vorgang_id = q("select id from vorgang order by id desc limit 1")
    mv_id = q("select id from mietverhaeltnis order by id desc limit 1")
    objekt_id = q("select id from objekt order by id desc limit 1")
    kontakt_id = q("select id from kontakt order by id desc limit 1")
    weg_id = q("select id from weg order by id desc limit 1")
    c.close()
    return [
        ("dashboard", "#/dashboard", "Dashboard"),
        ("tickets", "#/tickets", "Tickets"),
        ("ticket-detail", f"#/ticket/{vorgang_id}", None),        # 0.13.0: Titel = Eintragsname (Paket §7), nur „nicht leer“ prüfen
        ("buchungen", "#/buchungen", "Buchungen"),
        ("buchung-neu", "#/buchungen?neu=1", "Buchungen"),
        ("buchung-detail", f"#/buchung/{zahlung_id}", None),
        ("auswertungen", "#/auswertungen", "Auswertungen"),
        ("daten", "#/daten", "Daten"),
        ("daten-mietverhaeltnisse", "#/daten/mietverhaeltnisse", "Mietverhältnisse"),
        ("daten-objekte", "#/daten/objekte", "Objekte"),
        ("daten-kontakte", "#/daten/kontakte", "Kontakte"),
        ("daten-handwerker", "#/daten/handwerker", "Kontakte"),
        ("daten-wege", "#/daten/wege", "WEG"),
        ("mietverhaeltnis-detail", f"#/mietverhaeltnis/{mv_id}", None),
        ("objekt-detail", f"#/objekt/{objekt_id}", None),
        ("kontakt-detail", f"#/kontakt/{kontakt_id}", None),
        ("weg-detail", f"#/weg/{weg_id}", None),
        ("suche", "#/suche", "Suche"),
        ("admin", "#/admin", "Admin"),
        ("admin-einstellungen", "#/admin/einstellungen", "Einstellungen"),
    ]


def vergleich_baseline(name: str, shot: Path, br: Bericht) -> None:
    ref = BASELINE_DIR / f"{name}.png"
    if not ref.exists():
        return
    try:
        from PIL import Image, ImageChops
    except ImportError:
        br.warn("Baseline", "PIL fehlt")
        return
    a = Image.open(ref).convert("RGB")
    b = Image.open(shot).convert("RGB")
    if a.size != b.size:
        br.warn(f"Optik {name}", f"Größe geändert {a.size} → {b.size}")
        return
    diff = ImageChops.difference(a, b)
    # Anteil deutlich geänderter Pixel (>24 Stufen)
    bbox = diff.getbbox()
    if not bbox:
        return
    px = diff.point(lambda v: 255 if v > 24 else 0).convert("L")
    hist = px.histogram()
    geaendert = hist[255] / (a.size[0] * a.size[1])
    if geaendert > 0.01:
        br.warn(f"Optik {name}", f"{geaendert * 100:.1f} % Pixel geändert (Hinweis, kein Fehler)")


def seiten_pruefen(br: Browser, routen: list[tuple[str, str, str | None]], out: Path, br_obj: Bericht,
                   baseline: bool) -> None:
    js_gemeldet: set[str] = set()      # Fix (Luna 1): SPA lädt einmal — JS-Ladefehler nur beim ersten Mal melden
    for vp_name, (w, h) in (("desktop", VP_DESKTOP), ("mobil", VP_MOBIL)):
        print(f"\n== Seiten ({vp_name} {w}x{h}) ==")
        br.viewport(w, h)
        for name, route, h1_soll in routen:
            br.logs_leeren()           # Fix (Luna 1): Console/Netz pro Seite; JS-Fehlerliste bleibt stehen
            br.open(URL + "/" + route)
            br.wait_bis('(() => { const h = document.querySelector("h1"); return !!h && (document.querySelector("main")?.innerText || "").trim().length > 40; })()')
            time.sleep(0.3)
            info = br.eval(PAGE_EVAL)
            if not isinstance(info, dict):
                br_obj.fail(f"{vp_name}:{name}", f"keine Auswertung: {str(info)[:120]}")
                continue
            fehler = []
            if not str(info.get("h1") or "").strip() or (h1_soll and h1_soll.lower() not in str(info["h1"]).lower()):
                fehler.append(f"h1={info.get('h1')!r} (erwartet ~{h1_soll!r})" if h1_soll else f"h1 fehlt (Detailseite: Titel = Eintragsname)")
            if (info.get("len") or 0) < 40:
                fehler.append(f"Seite fast leer (len={info.get('len')})")
            if info.get("bad"):
                fehler.append(f"Textfehler {info['bad']}")
            if info.get("err"):
                fehler.append(f"Fehlertext {info['err']}")
            errs = [e for e in br.errors() if str(e.get("text", ""))[:160] not in js_gemeldet]
            for e in errs:
                js_gemeldet.add(str(e.get("text", ""))[:160])
            if errs:
                fehler.append(f"JS-Fehler: {str(errs[0].get('text', errs[0]))[:160]}")
            cons = br.console_errors()
            if cons:
                fehler.append(f"Konsole: {cons[0][:160]}")
            netz = br.net_fehler()
            if netz:
                fehler.append(f"HTTP: {netz[0][:160]}")
            if info.get("overflow", 0) > 1:
                (fehler.append(f"horiz. Überlauf {info['overflow']} px") if vp_name == "mobil"
                 else br_obj.warn(f"{vp_name}:{name}", f"horiz. Überlauf {info['overflow']} px"))
            if info.get("ariac", 0) != 1:
                br_obj.warn(f"{vp_name}:{name}", f"sichtbare aria-current: {info.get('ariac')}")
            if name == "dashboard":
                axe = br.axe()
                viol = axe.get("violations") or []
                if viol:
                    ids = ", ".join(f"{v.get('id')}({v.get('impact')})" for v in viol[:5])
                    br_obj.warn(f"{vp_name}:{name} a11y (axe)", f"{len(viol)} Verstöße: {ids}")
                else:
                    br_obj.ok(f"{vp_name}:{name} a11y (axe)", "keine Verstöße")
            shot = out / vp_name / f"{name}.png"
            br.screenshot(shot)
            if baseline:
                vergleich_baseline(f"{vp_name}-{name}", shot, br_obj)
            if fehler:
                br_obj.fail(f"{vp_name}:{name}", "; ".join(fehler))
            else:
                br_obj.ok(f"{vp_name}:{name}", f"h1={info.get('h1')}")


# ----------------------------------------------------------------- Seitenabgleich (1.0.3)
# Sören 28.12.2026: „Die Validierung und der Abgleich der Seiten muss besser werden.“
# Prüft auf allen Listen-Seiten vermessbar, dass Kopfzeile (h2 „Suche“ + Zähler), Filter-/Suchfeld
# und Liste dieselben Kanten teilen und Zählerposition/Abstände/Feldhöhen seitenübergreifend gleich sind.

SEITENABGLEICH_SEITEN = [
    ("tickets", "#/tickets"),
    ("buchungen", "#/buchungen"),
    ("daten-mietverhaeltnisse", "#/daten/mietverhaeltnisse"),
    ("daten-objekte", "#/daten/objekte"),
    ("daten-kontakte", "#/daten/kontakte"),
]

LAYOUT_EVAL = r"""
(() => {
  const vis = (el) => !!(el && el.getClientRects().length > 0);
  const R = (el) => { if (!el) return null; const b = el.getBoundingClientRect();
    return { l: Math.round(b.left * 10) / 10, r: Math.round(b.right * 10) / 10,
             t: Math.round(b.top * 10) / 10, b: Math.round(b.bottom * 10) / 10 }; };
  const main = document.querySelector("main");
  // 1.0.3 (Luna 1): immer den Bereich der Kopfzeile „Suche“ messen, nicht irgendeine erste Liste/Feld
  const h2 = [...document.querySelectorAll("main h2")].find((e) => vis(e) && (e.innerText || "").trim() === "Suche");
  const head = h2 ? h2.closest(".listHead") : null;
  const bereich = head && head.parentElement ? head.parentElement : main;
  const liste = [...bereich.querySelectorAll(".liste")].find(vis) || [...main.querySelectorAll(".liste")].find(vis);
  const inp = [...bereich.querySelectorAll("input.breit, input[type=search]")].find(vis)
    || [...main.querySelectorAll("input.breit, input[type=search]")].find(vis);
  const z = head ? [...head.querySelectorAll("span")].find((e) => vis(e) && /\d/.test(e.innerText || "")) : null;
  const row = inp ? (inp.closest(".filter-suche") || inp.closest(".ticket-filters")
    || inp.closest(".ticket-search") || inp.closest(".row")) : null;
  const filt = [...bereich.querySelectorAll(".ticket-filters, .filter-zeile")].find(vis) || row;
  const cs = (el) => el ? getComputedStyle(el) : null;
  return JSON.stringify({
    main: R(main), liste: R(liste), inp: R(inp), row: R(row), filt: R(filt),
    head: R(head), h2: R(h2), z: R(z),
    st: {
      h2fs: h2 ? parseFloat(cs(h2).fontSize) : null,
      zfs: z ? parseFloat(cs(z).fontSize) : null,
      zcolor: z ? cs(z).color : null,
      inp_h: inp ? Math.round(inp.getBoundingClientRect().height) : null,
      rowClass: row ? row.className : null,
    },
  });
})()
"""


def seitenabgleich(br: Browser, r: Bericht) -> None:
    """Kanten- und Positionsabgleich der Listen-Seiten (mobil + Desktop), Toleranz 1 px."""
    print("\n== Seitenabgleich Listen-Seiten ==")
    for vp_name, (w, h) in (("mobil", VP_MOBIL), ("desktop", VP_DESKTOP)):
        br.viewport(w, h)
        daten: dict[str, dict] = {}
        for name, route in SEITENABGLEICH_SEITEN:
            br.open(URL + "/" + route)
            br.wait_bis('(() => { const h = document.querySelector("h1"); return !!h && (document.querySelector("main")?.innerText || "").trim().length > 40; })()')
            time.sleep(0.3)
            info = br.eval(LAYOUT_EVAL)
            if isinstance(info, dict):
                daten[name] = info
        if not daten:
            r.fail(f"Abgleich {vp_name}", "keine Seite auswertbar")
            continue
        # 1.0.3 (Luna 2): Referenz nur, wenn sie wirklich alle Messpunkte hat
        komplett = lambda d: bool(d.get("liste") and d.get("inp") and d.get("head") and d.get("z") and d.get("h2"))
        referenz = daten.get("daten-mietverhaeltnisse")
        if not (referenz and komplett(referenz)):
            referenz = next((d for d in daten.values() if komplett(d)), None)
        ref = referenz or {}
        ref_gap = (ref["inp"]["t"] - ref["head"]["b"]) if komplett(ref) else None
        ref_zoff = (ref["z"]["b"] - ref["h2"]["b"]) if komplett(ref) else None
        ref_zright = (ref["liste"]["r"] - ref["z"]["r"]) if komplett(ref) else None
        ref_h = ref.get("st", {}).get("inp_h") if ref else None
        for name, d in daten.items():
            fehler = []
            # 1.0.3 (Luna 3): fehlende Messpunkte sind ein Fehler, kein stilles Überspringen
            fehlend = [k for k, ok in (("Liste", d.get("liste")), ("Suchfeld", d.get("inp")),
                                       ("Kopfzeile", d.get("head")), ("Zähler", d.get("z")),
                                       ("h2 Suche", d.get("h2"))) if not ok]
            if fehlend:
                r.fail(f"Abgleich {vp_name}:{name}", "nicht messbar, fehlt: " + ", ".join(fehlend))
                continue
            L, I, H, Z, F = d["liste"], d["inp"], d.get("head"), d.get("z"), d.get("filt")
            if abs(I["l"] - L["l"]) > 1 or abs(I["r"] - L["r"]) > 1:
                fehler.append(f"Suchfeld {I['l']}–{I['r']} ≠ Liste {L['l']}–{L['r']}")
            if d.get("row") and (abs(d["row"]["l"] - L["l"]) > 1 or abs(d["row"]["r"] - L["r"]) > 1):
                fehler.append(f"Filterzeile {d['row']['l']}–{d['row']['r']} ≠ Liste {L['l']}–{L['r']}")
            if F and name == "tickets" and (abs(F["l"] - L["l"]) > 1 or abs(F["r"] - L["r"]) > 1):
                fehler.append(f"Dropdown-Leiste {F['l']}–{F['r']} ≠ Liste {L['l']}–{L['r']}")
            if H and (abs(H["l"] - L["l"]) > 1 or abs(H["r"] - L["r"]) > 1):
                fehler.append(f"listHead {H['l']}–{H['r']} ≠ Liste {L['l']}–{L['r']}")
            if H and Z:
                zr = L["r"] - Z["r"]
                if ref_zright is not None and abs(zr - ref_zright) > 1:
                    fehler.append(f"Zähler rechts {zr:.1f} px vs. Referenz {ref_zright:.1f} px")
                zo = Z["b"] - (d["h2"]["b"] if d.get("h2") else H["b"])
                if ref_zoff is not None and abs(zo - ref_zoff) > 1:
                    fehler.append(f"Zähler-Basis {zo:.1f} px vs. Referenz {ref_zoff:.1f} px")
                if ref and d["st"].get("h2fs") != ref["st"].get("h2fs"):
                    fehler.append(f"h2 {d['st'].get('h2fs')} px vs. {ref['st'].get('h2fs')} px")
                if ref and d["st"].get("zfs") != ref["st"].get("zfs"):
                    fehler.append(f"Zähler {d['st'].get('zfs')} px vs. {ref['st'].get('zfs')} px")
                if ref and d["st"].get("zcolor") != ref["st"].get("zcolor"):
                    fehler.append("Zähler-Farbe abweichend")
            if ref_gap is not None:
                gap = I["t"] - (H["b"] if H else I["t"])
                if abs(gap - ref_gap) > 1:
                    fehler.append(f"Abstand Kopf→Feld {gap:.1f} px vs. Referenz {ref_gap:.1f} px")
            # 1.0.3 (Luna 4): Feldhöhe mit derselben 1-px-Toleranz wie die Kanten
            if ref_h is not None and abs((d["st"].get("inp_h") or 0) - ref_h) > 1:
                fehler.append(f"Feldhöhe {d['st'].get('inp_h')} px vs. {ref_h} px")
            if fehler:
                r.fail(f"Abgleich {vp_name}:{name}", "; ".join(fehler))
            else:
                r.ok(f"Abgleich {vp_name}:{name}",
                     f"Feld {I['l']}–{I['r']} = Kopf {H['l'] if H else '-'}–{H['r'] if H else '-'} = Liste {L['l']}–{L['r']}")


# ----------------------------------------------------------------- Flüsse


INJECT = r"""
(() => {
  const labelText = (l) => (l ? (l.innerText || l.textContent || "").trim() : "");
  const feld = (name) => {
    const els = [...document.querySelectorAll("input,textarea,select")];
    return els.find((e) => {
      const lab = e.labels && e.labels[0] ? labelText(e.labels[0]) : "";
      return (e.getAttribute("aria-label") || "") === name || lab === name || lab.startsWith(name) || e.placeholder === name || e.name === name;
    });
  };
  window.__v = {
    setze(name, wert) {
      const e = feld(name);
      if (!e) return "fehlt:" + name;
      e.focus();
      e.value = wert;
      e.dispatchEvent(new Event("input", { bubbles: true }));
      e.dispatchEvent(new Event("change", { bubbles: true }));
      return "ok";
    },
    klick(text, tag = "button") {
      const els = [...document.querySelectorAll(tag)];
      const e = els.find((x) => (x.innerText || "").trim() === text) || els.find((x) => (x.innerText || "").includes(text));
      if (!e) return "fehlt:" + text;
      e.click();
      return "ok";
    },
    text() { return document.body.innerText; },
  };
  return "bereit";
})()
"""


def flows(br: Browser, pw: str, out: Path, r: Bericht) -> None:
    print("\n== Funktionsflüsse ==")
    br.viewport(*VP_DESKTOP)
    # Abmelden, damit die Login-Maske wirklich erscheint (Session-Cookie aus dem Hauptlauf)
    br.open(URL + "/#/dashboard")
    br.wait_bis('location.hash.includes("dashboard")')
    br.eval('(async () => { await fetch("/api/logout", { method: "POST" }); location.hash = ""; location.reload(); return 1; })()')
    br.wait_bis('!!document.querySelector("input[type=password]")')
    r.check(br.eval('!!document.querySelector("input[type=password]")'), "Login: Maske erscheint nach Abmelden")

    # 1) Falsches Passwort, dann richtig
    br.eval('(() => { const p = document.querySelector("input[type=password]"); p.value = "definitiv-falsch-123"; p.dispatchEvent(new Event("input", {bubbles:true})); })()')
    br.eval('(() => { const b = [...document.querySelectorAll("button")].find(x => /anmelden/i.test(x.innerText)); b && b.click(); })()')
    time.sleep(1.2)
    falsch_text = br.eval("document.body.innerText")
    r.check(isinstance(falsch_text, str) and bool(re.search(r"falsch|ungültig|Fehler", falsch_text or "", re.I)),
            "Login: falsches Passwort wird abgewiesen", (falsch_text or "")[-120:] if isinstance(falsch_text, str) else "")
    r.check("dashboard" not in str(br.eval("location.hash")), "Login: falsch bleibt auf der Maske")

    br.reload()
    br.wait_bis('!!document.querySelector("input[type=password]")')
    br.eval(f'(() => {{ const p = document.querySelector("input[type=password]"); p.value = {json.dumps(pw)}; p.dispatchEvent(new Event("input", {{bubbles:true}})); }})()')
    br.eval('(() => { const b = [...document.querySelectorAll("button")].find(x => /anmelden/i.test(x.innerText)); b && b.click(); })()')
    angemeldet = br.wait_bis('location.hash.includes("dashboard") && document.querySelector("main")?.innerText.toLowerCase().includes("saldo")')
    r.check(angemeldet, "Login: richtiges Passwort führt zum Dashboard")

    # 2) Dashboard-Zahlen gegen API
    br.wait_bis('document.querySelector("main")?.innerText.toLowerCase().includes("saldo")')
    # 0.14.9 (A-206): Die Kachel „Beglichen über alle Jahre" heißt jetzt „Saldo" (laufendes Jahr),
    # Wert = einnahmen_alle_cent − gesamt_cent aus /api/uebersicht.werte (wie saldoJahr in app.js)
    ueb_api = br.eval(r"""(async () => JSON.stringify((await (await fetch("/api/uebersicht")).json()).werte))()""")
    saldo_ui = br.eval(r"""(() => { const m = document.querySelector("main").innerText; const x = m.match(/^Saldo\n([^\n]+)/mi); return x ? x[1].trim() : null; })()""")
    if isinstance(ueb_api, dict) and ueb_api.get("einnahmen_alle_cent") is not None and ueb_api.get("gesamt_cent") is not None and saldo_ui:
        cent = ueb_api["einnahmen_alle_cent"] - ueb_api["gesamt_cent"]
        soll = f"{cent / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        r.check(saldo_ui.strip() == f"{soll} €", "Dashboard: Saldo == API /uebersicht (laufendes Jahr)",
                f"UI {saldo_ui} / API {soll} €")
    else:
        r.warn("Dashboard: Saldo == API", f"nicht vergleichbar (UI={saldo_ui!r})")

    # 3) Buchung erfassen
    br.open(URL + "/#/buchungen?neu=1")
    br.wait_bis('!!document.querySelector(".neu-panel") && document.querySelector(".neu-panel").innerText.includes("Verwendung")')
    br.eval(INJECT)
    # Pflichtfeld-Prüfung: Verwendung leeren (das Formular ist aus der letzten Ausgabe
    # vorbelegt, 0.13.1/L-58) — dann muss die Browser-Pflicht greifen
    br.eval('window.__v.setze("Verwendung", "")')
    br.eval('window.__v.klick("Ausgabe buchen")')
    time.sleep(0.8)
    leer_ok = br.eval('!!document.querySelector(".neu-panel .ok")')
    r.check(not leer_ok, "Buchung: leeres Pflichtfeld wird abgefangen")
    schritt1 = br.eval('window.__v.setze("Verwendung", "VALIDIERUNG Testbuchung")')
    schritt2 = br.eval('window.__v.setze("Betrag (€)", "12,34")')
    r.check(schritt1 == "ok" and schritt2 == "ok", "Buchung: Formularfelder gesetzt", f"{schritt1}/{schritt2}")
    br.eval('window.__v.klick("Ausgabe buchen")')
    ok_text = br.wait_bis('document.querySelector(".neu-panel .ok") && document.querySelector(".neu-panel .ok").innerText.includes("gebucht")')
    r.check(ok_text, "Buchung: Speichern zeigt Erfolgsmeldung",
            str(br.eval('document.querySelector(".neu-panel .ok")?.innerText || ""'))[:120])
    br.eval('window.__v.klick("Buchung ansehen", "a")')
    im_detail = br.wait_bis('location.hash.includes("/buchung/") && document.body.innerText.includes("VALIDIERUNG Testbuchung")')
    r.check(im_detail, "Buchung: Detail öffnet mit neuem Eintrag")
    detail_ok = br.eval('document.body.innerText.includes("12,34")')
    r.check(bool(detail_ok), "Buchung: Betrag 12,34 € erscheint im Detail")
    # Bearbeiten: Notiz ändern, Begründung optional (0.13.1, Q-4)
    br.eval('(() => { const d = [...document.querySelectorAll("details")].find(x => x.querySelector("summary")?.innerText.trim() === "Bearbeiten"); if (d) d.open = true; return !!d; })()')
    time.sleep(0.5)
    br.eval(INJECT)
    n1 = br.eval('window.__v.setze("Notiz", "Validierung Notiz")')
    n2 = br.eval('window.__v.setze("Begründung", "Validierung")')
    br.eval('window.__v.klick("Speichern")')
    bearbeitet = br.wait_bis('document.body.innerText.includes("Validierung Notiz")')
    r.check(bearbeitet, "Buchung: Bearbeiten speichert (Begründung optional)", f"Felder: {n1}/{n2}")
    br.open(URL + "/#/buchungen")
    br.wait_bis('document.body.innerText.includes("VALIDIERUNG Testbuchung")')
    in_liste = br.eval('document.body.innerText.includes("VALIDIERUNG Testbuchung")')
    r.check(bool(in_liste), "Buchung: erscheint in der Liste")
    br.screenshot(out / "desktop" / "flow-buchung-neu.png")

    # 4) Ticket erfassen und löschen
    br.open(URL + "/#/tickets?neu=1")
    br.wait_bis('!!document.querySelector(".neu-panel") && !!document.querySelector("[aria-label=Titel]") || [...document.querySelectorAll("input")].some(i => i.labels && i.labels[0] && i.labels[0].innerText.startsWith("Titel"))')
    br.eval(INJECT)
    t1 = br.eval('window.__v.setze("Titel", "VALIDIERUNG Testticket")')
    r.check(t1 == "ok", "Ticket: Titelfeld gesetzt", str(t1))
    br.eval('window.__v.klick("Ticket anlegen")')
    t_detail = br.wait_bis('location.hash.includes("/ticket/") && document.body.innerText.includes("VALIDIERUNG Testticket")')
    r.check(t_detail, "Ticket: Anlegen öffnet Detail")
    nummer = br.eval(r'(() => { const m = document.querySelector("h1")?.innerText.match(/Ticket\s+(\d{4}-\d+)/); return m ? m[1] : (document.body.innerText.match(/\d{4}-\d{3}/)||[])[0]; })()')
    br.eval('window.__v.klick("Ticket löschen")')
    dlg = br.wait_bis('document.body.innerText.includes("endgültig löschen")')
    r.check(dlg, "Ticket: Lösch-Rückfrage erscheint")
    br.eval('window.__v.setze("Begründung", "Validierung")')
    br.eval('window.__v.klick("Endgültig löschen")')
    weg = br.wait_bis('!location.hash.includes("/ticket/") && !document.body.innerText.includes("VALIDIERUNG Testticket")')
    r.check(weg, "Ticket: löschen entfernt es", f"Nummer {nummer}")

    # 5) Suche
    br.open(URL + "/#/suche?q=" + urllib.parse.quote("Küche"))
    br.wait_bis('document.querySelector("main")?.innerText.toLowerCase().includes("küche")')
    treffer = br.eval(r'(() => { const t = document.querySelector("main").innerText; const m = t.match(/(\d+)\s+Treffer/i); return m ? +m[1] : (document.querySelectorAll("main a").length); })()')
    r.check(isinstance(treffer, (int, float)) and treffer > 0, "Suche: Treffer für „Küche“", str(treffer))

    # 6) Filter offen
    br.open(URL + "/#/buchungen?status=offen")
    br.wait_bis('document.querySelectorAll("main .booking-row").length > 0')
    time.sleep(0.3)
    offen = br.eval(r"""JSON.stringify((() => {
      const rows = [...document.querySelectorAll("main .booking-row")];
      const mitTag = rows.filter(r => /unbezahlt|zu bestätigen/i.test(r.innerText)).length;
      return { rows: rows.length, mitTag };
    })())""")
    if isinstance(offen, dict) and offen.get("rows", 0) > 0:
        r.check(offen["rows"] == offen["mitTag"], "Filter „offen“: alle Zeilen offen", f"{offen['mitTag']}/{offen['rows']}")
    else:
        r.warn("Filter „offen“", f"keine Zeilen gefunden: {offen}")

    # 7) Mobil: Tabbar, Daten-Übersicht, FAB
    br.viewport(*VP_MOBIL)
    br.open(URL + "/#/dashboard")
    br.wait_bis('document.querySelectorAll(".tabbar a, nav[aria-label*=Tab] a, .tabbar .tab").length >= 4')
    tab = br.eval(r"""JSON.stringify([...document.querySelectorAll("a")].filter(a => a.closest(".tabbar") || a.classList.contains("tab")).map(a => a.innerText.trim() || a.getAttribute("aria-label")))""")
    r.check(isinstance(tab, list) and len(tab) >= 4, "Mobil: Tabbar hat mindestens 4 Ziele", str(tab)[:160])
    br.screenshot(out / "mobil" / "flow-mobil-dashboard.png")
    br.open(URL + "/#/daten")
    br.wait_bis('document.querySelector("main")?.innerText.length > 40')
    daten = br.eval('(() => { const t = document.querySelector("main").innerText; return ["Mietverhältnisse","Objekte","Kontakte","Handwerker","WEG"].filter(x => t.includes(x)).length; })()')
    r.check(isinstance(daten, int) and daten >= 4, "Mobil: Daten-Übersicht listet die Unterseiten", f"{daten} von 5")
    br.open(URL + "/#/buchungen")
    br.wait_bis('!!document.querySelector(".fab")')
    br.eval('document.querySelector(".fab").click()')
    fab = br.wait_bis('location.hash.includes("neu=1") && !!document.querySelector(".neu-panel")')
    r.check(fab, "Mobil: FAB öffnet das Erfassen-Panel")
    br.viewport(*VP_DESKTOP)


# ----------------------------------------------------------------- 0.14.0 Kreditraten


def darlehen_checks(br: Browser, r: Bericht, out: Path, db: Path) -> None:
    """0.14.0: API /darlehen + /darlehen/offen nach Login, Objekt-Seite zeigt „Finanzierung“,
    Kurz-Flow Darlehen anlegen → „Zu bestätigen“ → bestätigen → Buchungen (nur Temp-DB)."""
    print("\n== Kreditraten (0.14.0) ==")
    dl = br.eval('(async () => JSON.stringify(await (await fetch("/api/darlehen")).json()))()')
    r.check(isinstance(dl, list), "API /api/darlehen liefert Liste (200)", f"{len(dl)} Einträge" if isinstance(dl, list) else str(dl)[:120])
    of = br.eval('(async () => JSON.stringify(await (await fetch("/api/darlehen/offen")).json()))()')
    r.check(isinstance(of, list), "API /api/darlehen/offen liefert Liste (200)",
            f"{len(of)} offene Monate" if isinstance(of, list) else str(of)[:120])

    c = sqlite3.connect(str(db))
    objekt_id = c.execute("select id from objekt order by id limit 1").fetchone()[0]
    c.close()
    br.open(URL + f"/#/objekt/{objekt_id}")
    br.wait_bis('(document.querySelector("main")?.innerText || "").includes("Finanzierung")')
    hat = br.eval('(document.querySelector("main")?.innerText || "").includes("Finanzierung")')
    r.check(bool(hat), "Objekt-Seite zeigt die Überschrift „Finanzierung“")

    # Kurz-Flow auf der Temp-DB (fällig am 1. → der laufende Monat ist sofort offen)
    monat = datetime.now().strftime("%Y-%m")
    body = {"objekt_id": objekt_id, "bezeichnung": "VALIDIERUNG Testkredit", "rate": "100,00",
            "erste_rate": monat, "faellig_tag": 1}
    neu = br.eval('(async () => JSON.stringify(await (await fetch("/api/darlehen", { method: "POST", '
                  'headers: { "Content-Type": "application/json" }, body: ' + json.dumps(json.dumps(body)) + ' })).json()))()')
    did = neu.get("id") if isinstance(neu, dict) else None
    r.check(did is not None, "Flow: Darlehen angelegt", str(neu)[:120])
    if did is None:
        return
    br.open(URL + "/#/buchungen?status=zu_bestaetigen")
    da = br.wait_bis('document.body.innerText.includes("VALIDIERUNG Testkredit")')
    r.check(bool(da), "Flow: Kreditrate erscheint unter „Zu bestätigen“")
    br.open(URL + f"/#/kreditrate/{did}/{monat}")
    br.wait_bis('!!document.querySelector("form")')
    br.eval(INJECT)
    z = br.eval('window.__v.setze("Zinsen €", "100,00")')
    t = br.eval('window.__v.setze("Tilgung €", "0")')
    br.eval('window.__v.klick("Kreditrate buchen")')
    gebucht = br.wait_bis('document.body.innerText.includes("Kreditrate gebucht")')
    r.check(bool(gebucht), "Flow: Bestätigen bucht die Kreditrate", f"Felder: {z}/{t}")
    br.open(URL + "/#/buchungen")
    in_liste = br.wait_bis('document.body.innerText.includes("Zinsen VALIDIERUNG Testkredit")')
    r.check(bool(in_liste), "Flow: Zins-Buchung erscheint in den Buchungen")
    br.screenshot(out / "desktop" / "flow-kreditrate.png")


# ----------------------------------------------------------------- Filter-Matrix


def _ticket_stand(br: Browser) -> dict:
    return br.eval(r"""JSON.stringify((() => {
      const rows = [...document.querySelectorAll(".ticket-section a.ticket-row")];
      const hs = [...document.querySelectorAll(".ticket-section .listHead h2")].map((x) => x.innerText.trim());
      return { n: rows.length, texte: rows.map((x) => x.innerText),
               kopf: hs[hs.length - 1] || "",
               status: document.querySelector(".ticket-filters .mselect .mselect-text")?.innerText.trim() || "" };
    })())""")


def _buchung_stand(br: Browser) -> dict:
    return br.eval(r"""JSON.stringify((() => {
      const rows = [...document.querySelectorAll("main .booking-row")];
      return { n: rows.length, texte: rows.map((x) => x.innerText),
               weg: document.querySelector(".filter-topf .mselect-text")?.innerText.trim() || "",
               felder: [...document.querySelectorAll(".booking-filters .mselect-text")].map((x) => x.innerText.trim()) };
    })())""")


def filter_matrix(br: Browser, r: Bericht, out: Path) -> None:
    """0.13.3 (Sören 26.12.): Filter-Matrix — leer = alle, jede Option = erwartete Teilmenge laut API,
    Mehrfachauswahl = Vereinigung, Zurücksetzen = alle; Ticket-Kategorie auch gegen /api/vorgaenge?kategorie=."""
    print("\n== Filter-Matrix ==")
    br.viewport(*VP_DESKTOP)
    t_bereit = '!!document.querySelector(".ticket-section .liste") && !document.querySelector("[aria-busy=true]")'
    b_bereit = '!!document.querySelector(".booking-filters") && (!!document.querySelector("main .booking-row") || document.querySelector("main")?.innerText.includes("Keine Buchungen"))'

    alle = br.eval('(async () => JSON.stringify(await (await fetch("/api/vorgaenge")).json()))()')
    opt = br.eval('(async () => JSON.stringify(await (await fetch("/api/vorgaenge/optionen")).json()))()')
    if not isinstance(alle, list) or not isinstance(opt, dict):
        r.warn("Filter Tickets", f"API /vorgaenge nicht lesbar: {str(alle)[:120]}")
    else:
        br.open(URL + "/#/tickets")
        br.wait_bis(t_bereit); time.sleep(0.4)
        st = _ticket_stand(br)
        r.check(isinstance(st, dict) and st.get("n") == len(alle), "Filter Tickets: leer = alle (== API)",
                f"{st.get('n') if isinstance(st, dict) else '?'} / {len(alle)}")
        if isinstance(st, dict):
            r.check(st.get("kopf") == "Suche", "Filter Tickets: Kopf „Suche“ (1.0.0)", str(st.get("kopf")))
            r.check(st.get("status") == "alle Status", "Filter Tickets: Feld „alle Status“", str(st.get("status")))
        zu = [x for x in alle if x.get("status") in ("erledigt", "geschlossen")]
        if zu and isinstance(st, dict):
            nummern = [z.get("nummer") or "" for z in zu]
            r.check(any(n and n in t for n in nummern for t in st.get("texte", [])),
                    "Filter Tickets: erledigt/geschlossen ohne Filter sichtbar", ", ".join(nummern[:3]))

        for s in opt.get("status", []):
            soll = sum(1 for x in alle if x.get("status") == s)
            br.open(URL + "/#/tickets?status=" + urllib.parse.quote(s))
            br.wait_bis(t_bereit); time.sleep(0.35)
            st = _ticket_stand(br)
            ok = isinstance(st, dict) and st.get("n") == soll and all(s in t for t in st.get("texte", []))
            r.check(ok, f"Filter Tickets: Status „{s}“", f"{st.get('n') if isinstance(st, dict) else '?'} / erwartet {soll}")

        kats = [k for k in opt.get("kategorien", []) if any(x.get("kategorie") == k for x in alle)]
        for k in kats[:5]:
            soll = sum(1 for x in alle if x.get("kategorie") == k)
            br.open(URL + "/#/tickets?kategorie=" + urllib.parse.quote(k))
            br.wait_bis(t_bereit); time.sleep(0.35)
            st = _ticket_stand(br)
            ok = isinstance(st, dict) and st.get("n") == soll and all(k in t for t in st.get("texte", []))
            r.check(ok, f"Filter Tickets: Kategorie „{k}“", f"{st.get('n') if isinstance(st, dict) else '?'} / erwartet {soll}")
            api = br.eval('(async () => JSON.stringify((await (await fetch("/api/vorgaenge?kategorie=" + encodeURIComponent(' + json.dumps(k) + '))).json()).length))()')
            r.check(api == soll, f"API /vorgaenge?kategorie={k}", f"{api} / erwartet {soll}")

        tags = [t["tag"] for t in opt.get("tags", []) if any(t["tag"] in (x.get("tags") or []) for x in alle)]
        for t in tags[:5]:
            soll = sum(1 for x in alle if t in (x.get("tags") or []))
            br.open(URL + "/#/tickets?tag=" + urllib.parse.quote(t))
            br.wait_bis(t_bereit); time.sleep(0.35)
            st = _ticket_stand(br)
            ok = isinstance(st, dict) and st.get("n") == soll and all(("#" + t) in x for x in st.get("texte", []))
            r.check(ok, f"Filter Tickets: Tag „#{t}“", f"{st.get('n') if isinstance(st, dict) else '?'} / erwartet {soll}")

        soll = sum(1 for x in alle if not x.get("kontakt_id"))
        br.open(URL + "/#/tickets?kontakt=ohne")
        br.wait_bis(t_bereit); time.sleep(0.35)
        st = _ticket_stand(br)
        r.check(isinstance(st, dict) and st.get("n") == soll, "Filter Tickets: Kontakt „ohne Kontakt“",
                f"{st.get('n') if isinstance(st, dict) else '?'} / erwartet {soll}")

        zwei = [s for s in opt.get("status", []) if any(x.get("status") == s for x in alle)][:2]
        if len(zwei) == 2:
            soll = sum(1 for x in alle if x.get("status") in zwei)
            br.open(URL + "/#/tickets?status=" + urllib.parse.quote(",".join(zwei)))
            br.wait_bis(t_bereit); time.sleep(0.35)
            st = _ticket_stand(br)
            r.check(isinstance(st, dict) and st.get("n") == soll, f"Filter Tickets: Status „{'+'.join(zwei)}“ (ODER)",
                    f"{st.get('n') if isinstance(st, dict) else '?'} / erwartet {soll}")

        ziel = zu[0]["status"] if zu else (zwei[0] if zwei else opt.get("status", ["neu"])[0])
        br.open(URL + "/#/tickets?status=" + urllib.parse.quote(ziel))
        br.wait_bis(t_bereit); time.sleep(0.35)
        br.eval('(() => { document.querySelector(".ticket-filters .mselect")?.click(); return 1; })()')
        time.sleep(0.25)
        klick = br.eval('(() => { const b = document.querySelector(".ticket-filters .mselect-panel .mselect-alles"); if (!b) return "fehlt"; b.click(); return "ok"; })()')
        zurueck = br.wait_bis('!location.hash.includes("status=")')
        time.sleep(0.5)
        st = _ticket_stand(br)
        r.check(klick == "ok" and bool(zurueck) and isinstance(st, dict) and st.get("n") == len(alle),
                "Filter Tickets: „alle Status“ (Zurücksetzen) zeigt wieder alle",
                f"{st.get('n') if isinstance(st, dict) else '?'} / {len(alle)}")
        br.screenshot(out / "desktop" / "filter-tickets.png")

    # --- Buchungen
    u = br.eval('(async () => JSON.stringify(await (await fetch("/api/uebersicht")).json()))()')
    z = br.eval('(async () => JSON.stringify(await (await fetch("/api/zahlungen?limit=2000")).json()))()')
    if not isinstance(u, dict) or not isinstance(z, list):
        r.warn("Filter Buchungen", f"API nicht lesbar: {str(z)[:120]}")
        return
    standard = u.get("jahr")
    bezahlt = [x for x in z if x.get("status") == "aktiv" and x.get("bezahlt") == "ja"
               and not x.get("storno_von_id") and not x.get("storniert_durch_id")]
    br.open(URL + "/#/buchungen")
    br.wait_bis(b_bereit); time.sleep(0.5)
    st = _buchung_stand(br)
    basis = st.get("n") if isinstance(st, dict) else 0
    r.check(basis > 0, "Filter Buchungen: Liste ohne Filter gefüllt", str(basis))
    if isinstance(st, dict):
        r.check(st.get("weg") == "alle WEG-Relevanz", "Filter Buchungen: WEG-Feld heißt „alle WEG-Relevanz“", str(st.get("weg")))
        r.check(not any(f == "alle WEG" for f in st.get("felder", [])), "Filter Buchungen: kein „alle WEG“ mehr", str(st.get("felder")))

    soll = sum(1 for x in bezahlt if x.get("jahr") == standard)
    br.open(URL + "/#/buchungen?status=bezahlt")
    br.wait_bis(b_bereit); time.sleep(0.5)
    st = _buchung_stand(br)
    ok = isinstance(st, dict) and st.get("n") == soll and all("Beglichen" in t for t in st.get("texte", []))
    r.check(ok, "Filter Buchungen: Status „Beglichen“", f"{st.get('n') if isinstance(st, dict) else '?'} / erwartet {soll}")

    br.open(URL + "/#/buchungen?status=offen")
    br.wait_bis(b_bereit); time.sleep(0.5)
    st = _buchung_stand(br)
    if isinstance(st, dict) and st.get("n", 0) > 0:
        mit = sum(1 for t in st["texte"] if re.search(r"unbezahlt|zu bestätigen", t, re.I))
        r.check(mit == st["n"], "Filter Buchungen: Status „Unbezahlt“ – alle Zeilen offen", f"{mit}/{st['n']}")
    else:
        r.warn("Filter Buchungen: Status „Unbezahlt“", "keine Zeilen gefunden")

    soll = sum(1 for x in bezahlt if x.get("jahr") == standard and x.get("richtung") == "Ausgabe")
    br.open(URL + "/#/buchungen?status=bezahlt&richtung=Ausgabe")
    br.wait_bis(b_bereit); time.sleep(0.5)
    st = _buchung_stand(br)
    r.check(isinstance(st, dict) and st.get("n") == soll, "Filter Buchungen: Beglichen + Ausgaben",
            f"{st.get('n') if isinstance(st, dict) else '?'} / erwartet {soll}")

    kats_b = sorted({x.get("kategorie") for x in bezahlt if x.get("kategorie") and x.get("jahr") == standard})
    if kats_b:
        k = kats_b[0]
        soll = sum(1 for x in bezahlt if x.get("jahr") == standard and x.get("kategorie") == k)
        br.open(URL + "/#/buchungen?status=bezahlt&kategorie=" + urllib.parse.quote(k))
        br.wait_bis(b_bereit); time.sleep(0.5)
        st = _buchung_stand(br)
        r.check(isinstance(st, dict) and st.get("n") == soll, f"Filter Buchungen: Beglichen + Kategorie „{k}“",
                f"{st.get('n') if isinstance(st, dict) else '?'} / erwartet {soll}")

    soll = len(bezahlt)
    br.open(URL + "/#/buchungen?status=bezahlt&jahr=alle")
    br.wait_bis(b_bereit); time.sleep(0.5)
    st = _buchung_stand(br)
    r.check(isinstance(st, dict) and st.get("n") == soll, "Filter Buchungen: „alle Jahre“",
            f"{st.get('n') if isinstance(st, dict) else '?'} / erwartet {soll}")

    br.open(URL + "/#/buchungen")
    br.wait_bis(b_bereit); time.sleep(0.5)
    for label in ("erhöht Topf", "mindert Topf", "kein WEG-Bezug"):
        br.eval('(() => { document.querySelector(".filter-topf .mselect")?.click(); return 1; })()')
        time.sleep(0.25)
        br.eval('(() => { const p = document.querySelector(".filter-topf .mselect-panel"); const l = [...(p?.querySelectorAll("label") || [])].find((x) => x.innerText.trim() === ' + json.dumps(label) + '); const cb = l?.querySelector("input"); if (cb) cb.click(); return cb ? "ok" : "fehlt"; })()')
        time.sleep(0.6)
    st = _buchung_stand(br)
    r.check(isinstance(st, dict) and st.get("weg") == "alle WEG-Relevanz",
            "Filter Buchungen: alle WEG-Optionen → „alle WEG-Relevanz“", str(st.get("weg") if isinstance(st, dict) else "?"))
    r.check(isinstance(st, dict) and st.get("n") == basis, "Filter Buchungen: alle WEG-Optionen = keine Einschränkung",
            f"{st.get('n') if isinstance(st, dict) else '?'} / {basis}")
    br.eval('(() => { document.querySelector(".filter-topf .mselect")?.click(); return 1; })()')
    time.sleep(0.25)
    br.eval('(() => { const b = document.querySelector(".filter-topf .mselect-panel .mselect-alles"); if (b) b.click(); return !!b; })()')
    br.wait_bis('!location.hash.includes("weg=")'); time.sleep(0.6)
    st = _buchung_stand(br)
    r.check(isinstance(st, dict) and st.get("weg") == "alle WEG-Relevanz" and st.get("n") == basis,
            "Filter Buchungen: WEG zurücksetzen → „alle WEG-Relevanz“, alle Zeilen",
            f"{st.get('weg') if isinstance(st, dict) else '?'}, {st.get('n') if isinstance(st, dict) else '?'} / {basis}")
    br.screenshot(out / "desktop" / "filter-buchungen.png")


# ----------------------------------------------------------------- Live-Smoke


def live_smoke(r: Bericht, br: Browser | None = None) -> None:
    print("\n== Live-Smoke (nur lesend) ==")
    ver = repo_version()
    try:
        with urllib.request.urlopen(f"{LIVE_URL}/api/health", timeout=8) as resp:
            health = json.loads(resp.read())
        r.check(health.get("status") == "ok", "Live: /api/health ok", str(health))
        r.check(health.get("version") == ver, "Live: Version == Repo", f"{health.get('version')} vs {ver}")
    except Exception as e:
        r.fail("Live: /api/health", str(e)[:160])
    # Fix (Luna 2): Marker zwingend prüfen — das „or status==200“ machte die Prüfung wirkungslos.
    # „CACHE“ stand nie im Service-Worker (auch nicht in 0.12/0.13) — robuster Marker: Shell-Name.
    for pfad, muss in (("/", "Reimora"), ("/sw.js", "reimora-shell"), ("/manifest.webmanifest", "name")):
        try:
            with urllib.request.urlopen(LIVE_URL + pfad, timeout=8) as resp:
                body = resp.read().decode("utf-8", "replace")
                ct = resp.headers.get("Content-Type", "")

            if muss in body:
                r.check(True, f"Live: {pfad} liefert Inhalt", f"{len(body)} B, {ct}")
            else:
                r.fail(f"Live: {pfad}", f"Marker {muss!r} fehlt ({len(body)} B, {ct})")
        except Exception as e:
            r.fail(f"Live: {pfad}", str(e)[:160])
    try:
        with urllib.request.urlopen(f"{LIVE_URL}/api/me", timeout=8) as resp:
            me = json.loads(resp.read())
        r.check(me.get("angemeldet") is False, "Live: /api/me verlangt Anmeldung", str(me))
    except Exception as e:
        r.fail("Live: /api/me", str(e)[:160])
    if br is not None:
        try:
            br.open(LIVE_URL + "/")
            sicht = br.wait_bis('!!document.querySelector("input[type=password]")')
            r.check(sicht, "Live: UI liefert die Anmeldemaske im Browser")
        except Exception as e:
            r.fail("Live: UI im Browser", str(e)[:160])


# ----------------------------------------------------------------- Hauptlauf


def main() -> int:
    ap = argparse.ArgumentParser(description="Endkunden-Validierung Reimora")
    ap.add_argument("--nur-seiten", action="store_true")
    ap.add_argument("--nur-flows", action="store_true")
    ap.add_argument("--kein-live", action="store_true")
    ap.add_argument("--baseline", action="store_true")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(args.out) if args.out else (REPO / "out" / "validierung" / stamp)
    out.mkdir(parents=True, exist_ok=True)

    r = Bericht()
    data_dir = BASE / "data"
    options = BASE / "options.json"
    pw = "Validierung-" + stamp

    # Immer frisch: Datenverzeichnis leeren, DB-Kopie der Live-Datenbank, eigenes Test-Passwort
    if data_dir.exists():
        shutil.rmtree(data_dir)
    BASE.mkdir(parents=True, exist_ok=True)
    for d in ("Anhaenge", "Exporte", "Backup", ".geheim"):
        (data_dir / d).mkdir(parents=True, exist_ok=True)
    db_kopie(data_dir / "Datenbank" / "reimora.sqlite")
    # Anhänge mitkopieren, sonst liefert die Kopie 404 für Belege/Anhänge, die in der DB stehen
    quelle_anhang = LIVE_DB.parent.parent / "Anhaenge"
    if quelle_anhang.is_dir():
        shutil.copytree(quelle_anhang, data_dir / "Anhaenge", dirs_exist_ok=True)
    options.write_text(json.dumps({
        "access_password": pw, "mcp_token": "valtest",
        "dump_aktiv": True, "export_aktiv": True, "ha_webhook_url": "",
    }))

    proc = server_starten(data_dir, options)
    br_session = f"reimora-val-{os.getpid()}"
    br = Browser(br_session)
    try:
        if not warten_health():
            r.fail("Server", "lokale Instanz nicht erreichbar (Port 9141)")
            print(proc.stdout.read()[-1500:] if proc.stdout else "")
            return 1
        r.ok("Server", f"lokale Instanz auf {URL} (Version {repo_version()})")
        br.fehler_leeren()      # Fix (Luna 1): EINMAL vor dem ersten Laden — danach bleibt die Fehlerliste stehen

        br.viewport(*VP_DESKTOP)
        br.open(URL + "/")
        br.wait_bis('!!document.querySelector("input[type=password]")')
        br.eval(f'(() => {{ const p = document.querySelector("input[type=password]"); p.value = {json.dumps(pw)}; p.dispatchEvent(new Event("input", {{bubbles:true}})); }})()')
        br.eval('(() => { const b = [...document.querySelectorAll("button")].find(x => /anmelden/i.test(x.innerText)); b && b.click(); })()')
        if not br.wait_bis('location.hash.includes("dashboard")'):
            r.fail("Login", "Anmeldung auf Testinstanz fehlgeschlagen")
            return 1
        r.ok("Login", "angemeldet")

        routen = routen_aus_db(data_dir / "Datenbank" / "reimora.sqlite")

        if not args.nur_flows:
            seiten_pruefen(br, routen, out, r, args.baseline)
            seitenabgleich(br, r)
        if not args.nur_seiten:
            flows(br, pw, out, r)
            darlehen_checks(br, r, out, data_dir / "Datenbank" / "reimora.sqlite")
            filter_matrix(br, r, out)
        if not args.kein_live:
            live_smoke(r, br)
    finally:
        try:
            br.close()
        except Exception:
            pass
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()

    # Bericht schreiben
    stand = datetime.now().strftime("%d.%m.%Y %H:%M")
    md = [f"# Reimora-Validierung {stand}", "",
          f"Version {repo_version()} · Basis: DB-Kopie vom {stand} · "
          f"PASS {sum(1 for e in r.eintraege if e['st'] == 'PASS')} · "
          f"WARN {len(r.warns)} · FAIL {len(r.fails)}", ""]
    if r.fails:
        md += ["## Fehler (FAIL)", ""]
        md += [f"- {e['titel']}: {e['detail']}" for e in r.fails]
        md.append("")
    if r.warns:
        md += ["## Hinweise (WARN)", ""]
        md += [f"- {e['titel']}: {e['detail']}" for e in r.warns]
        md.append("")
    md += ["## Alle Prüfungen", "", "| Status | Prüfung | Detail |", "|---|---|---|"]
    md += [f"| {e['st']} | {e['titel']} | {e['detail'].replace('|', '/')} |" for e in r.eintraege]
    (out / "bericht.md").write_text("\n".join(md) + "\n")
    (out / "bericht.json").write_text(json.dumps({"stamp": stamp, "version": repo_version(),
                                                  "eintraege": r.eintraege}, ensure_ascii=False, indent=1))

    print(f"\nErgebnis: PASS {sum(1 for e in r.eintraege if e['st'] == 'PASS')} · "
          f"WARN {len(r.warns)} · FAIL {len(r.fails)}")
    print(f"Bericht: {out / 'bericht.md'}")
    return 1 if r.fails else 0


if __name__ == "__main__":
    sys.exit(main())
