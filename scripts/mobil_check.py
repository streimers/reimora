#!/usr/bin/env python3
"""Mobiler QuickCheck für Reimora (Sören 26.12.2026: Desktop und mobil gehören zusammen).

Schnell, rein optisch/automatisch für die mobile Variante (390×844):
  - eigene Instanz aus diesem Repo mit frischer DB-Kopie (Mechanik der validierung.py,
    eigener Port 9142, eigenes Arbeitsverzeichnis `/config/.hermes/cache/reimora-mobilcheck`
    — kollidiert nicht mit einem parallelen `validierung.py`-Lauf auf 9141), Login automatisch
  - alle Seiten (Routen aus `routen_aus_db`) mobil abgelaufen:
      FAIL: Seite nicht geladen/Timeout, falscher h1, horizontaler Überlauf, mehrzeilige
            Kachel-Labels (`.number-label`, z. B. „Zu bestätigen"), JS-/Konsolen-/Netz-Fehler,
            Textfehler (NaN, undefined, € €)
      WARN: Tap-Ziele kleiner als 40 px (`button`, `.btn`, `.again`, `[role=button]`,
            `summary`, `a.tag`; die Standard-Buttons sind systemweit 42 px hoch — Hausstandard),
            horizontale Scroll-Container, axe-Verstöße auf dem Dashboard
  - Screenshot je Seite + Kontaktbogen `index.html` (alle Bilder auf einer Seite, je Bild Status
    und Befunde)

Bewusste Grenzen: keine Dialoge/Modals, kein dunkles Theme, axe nur auf dem Dashboard
(Kontrast/Struktur — die große `validierung.py` prüft mehr). Aufruf (aus reimora-addon/):
  python3 scripts/mobil_check.py            # alle Seiten, ~1–2 Minuten
  python3 scripts/mobil_check.py --out DIR  # eigener Zielordner (Standard out/mobil/<stamp>)

Exit-Code 1 bei FAIL. Kein Live-Smoke (prüft nur das Repo). Für die volle Prüfung bleibt
`scripts/validierung.py`.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validierung as v  # noqa: E402

PORT_MOBIL = 9142
WORK = v.BASE.parent / "reimora-mobilcheck"

MOBIL_EVAL = r"""
(() => {
  const sichtbar = (el) => !!(el && el.getClientRects().length > 0);
  const h1 = [...document.querySelectorAll("h1")].find(sichtbar);
  const text = document.body.innerText || "";
  const bad = (text.match(/\bundefined\b|\bNaN\b|€\s*€|\{\{|\}\}|\[object Object\]/g) || []).slice(0, 5);
  const overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  const ueber = overflow > 1
    ? [...document.querySelectorAll("body *")].filter((el) => {
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.right > innerWidth + 1;
      }).slice(0, 3).map((el) => {
        const r = el.getBoundingClientRect();
        return el.tagName.toLowerCase() + (el.className ? "." + String(el.className).split(" ")[0] : "")
          + " rechts=" + Math.round(r.right);
      })
    : [];
  const scrollX = [...document.querySelectorAll("body *")].filter((el) => {
    const cs = getComputedStyle(el);
    if (!((cs.overflowX === "auto" || cs.overflowX === "scroll") && sichtbar(el))) return false;
    if (el.matches && el.matches("table.afa-tabelle")) return false;   // A-203 b: gewollter Scroll-Container (5 Spalten, tabindex=0), keine Warnung
    return el.scrollWidth > el.clientWidth + 1;
  }).slice(0, 3).map((el) => el.tagName.toLowerCase() + (el.className ? "." + String(el.className).split(" ")[0] : ""));
  const labels = [...document.querySelectorAll(".number-label")].filter(sichtbar).map((el) => {
    let zeilen = 1;
    try {
      // nur Textknoten zaehlen: das Element ist display:flex (Punkt + Text), Element-Rects
      // wuerden den Punkt als zweite Zeile zaehlen
      const tops = new Set();
      const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let n;
      while ((n = w.nextNode())) {
        if (!(n.textContent || "").trim()) continue;
        const r = document.createRange();
        r.selectNodeContents(n);
        for (const x of r.getClientRects()) if (x.width > 0) tops.add(Math.round(x.top));
      }
      zeilen = Math.max(1, tops.size);
    } catch (e) {
      const cs = getComputedStyle(el);
      const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.25 || 14;
      zeilen = Math.max(1, Math.round(el.getBoundingClientRect().height / lh));
    }
    return { text: (el.innerText || "").trim(), zeilen };
  }).filter((x) => x.zeilen > 1);
  const klein = [...document.querySelectorAll("button, .btn, .again, [role=button], summary, a.tag")]
    .filter((el) => !el.classList.contains("link"))   // Textlink-Buttons (button.link) sind keine Flaeche
    .filter(sichtbar)
    .map((el) => {
      const r = el.getBoundingClientRect();
      return { text: (el.innerText || el.getAttribute("aria-label") || "").trim().slice(0, 24),
               w: Math.round(r.width), h: Math.round(r.height) };
    })
    .filter((x) => x.w < 40 || x.h < 40);
  const lr = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.right)]; };
  const lH2 = [...document.querySelectorAll("main h2")].find((e) => sichtbar(e) && (e.innerText || "").trim() === "Suche");
  const lHead = lH2 ? lH2.closest(".listHead") : null;
  const lBereich = lHead && lHead.parentElement ? lHead.parentElement : document.querySelector("main");
  const lListe = [...lBereich.querySelectorAll(".liste")].find(sichtbar);
  const lInp = [...lBereich.querySelectorAll("input.breit, input[type=search]")].find(sichtbar);
  const lZ = lHead ? [...lHead.querySelectorAll("span")].find((e) => sichtbar(e) && /\d/.test(e.innerText || "")) : null;
  const lRow = lInp ? (lInp.closest(".filter-suche") || lInp.closest(".ticket-filters") || lInp.closest(".ticket-search") || lInp.closest(".row")) : null;
  const layout = { liste: lr(lListe), inp: lr(lInp), head: lr(lHead), z: lr(lZ), row: lr(lRow),
                   inpCls: lRow ? String(lRow.className) : null };
  return JSON.stringify({
    hash: location.hash,
    layout,
    h1: h1 ? h1.innerText.trim() : null,
    overflow, ueber, scrollX, labels, klein, bad,
    mai: (document.querySelector("main")?.innerText || "").trim().length,
  });
})()
"""

BOGEN_HEAD = """<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reimora mobil — QuickCheck {stamp}</title>
<style>
 body{{font:14px/1.4 system-ui,sans-serif;margin:20px;background:#f6f4ef;color:#1b2321}}
 h1{{font-size:20px}} .meta{{color:#666;margin-bottom:14px}}
 .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:16px}}
 figure{{margin:0;background:#fff;border:1px solid #ddd;border-radius:10px;padding:8px}}
 figure.fail{{border-color:#a3261a}} figure.warn{{border-color:#c08a00}}
 img{{width:100%;display:block;border-radius:6px}} figcaption{{margin-top:6px;font-weight:600}}
 .st{{font-size:11px;font-weight:700;padding:1px 6px;border-radius:6px;margin-right:6px}}
 .st.ok{{background:#e3f0e6;color:#1e6b3a}} .st.warn{{background:#f6ecd2;color:#8a5a00}}
 .st.fail{{background:#f7dcd6;color:#a3261a}}
 ul{{margin:4px 0 0;padding-left:16px;font-weight:400;font-size:12px}}
</style></head><body>
<h1>Reimora mobil — QuickCheck {stamp}</h1>
<div class="meta">Version {version} · Viewport 390×844 · FAIL {fails} · WARN {warns}</div>
<div class="grid">
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Mobiler QuickCheck Reimora (390×844)")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(args.out) if args.out else (v.REPO / "out" / "mobil" / stamp)
    out.mkdir(parents=True, exist_ok=True)

    # Eigenes Arbeitsverzeichnis und eigener Port: kollidiert nicht mit validierung.py (9141)
    data_dir = WORK / "data"
    options = WORK / "options.json"
    pw = "Mobilcheck-" + stamp
    if data_dir.exists():
        shutil.rmtree(data_dir)
    for d in ("Anhaenge", "Exporte", "Backup", ".geheim"):
        (data_dir / d).mkdir(parents=True, exist_ok=True)
    v.db_kopie(data_dir / "Datenbank" / "reimora.sqlite")
    quelle_anhang = v.LIVE_DB.parent.parent / "Anhaenge"
    if quelle_anhang.is_dir():
        shutil.copytree(quelle_anhang, data_dir / "Anhaenge", dirs_exist_ok=True)
    options.write_text(json.dumps({
        "access_password": pw, "mcp_token": "valtest",
        "dump_aktiv": True, "export_aktiv": True, "ha_webhook_url": "",
    }))
    v.PORT = PORT_MOBIL
    v.URL = f"http://127.0.0.1:{PORT_MOBIL}"

    proc = v.server_starten(data_dir, options)
    br = v.Browser(f"reimora-mobil-{os.getpid()}")
    fails: list[str] = []
    warns: list[str] = []
    shots: list[tuple[str, str]] = []
    status: dict[str, tuple[str, list[str]]] = {}

    def fail(name: str, text: str) -> None:
        fails.append(f"{name}: {text}")
        print(f"  FAIL {name}: {text}")

    def warn(name: str, text: str) -> None:
        warns.append(f"{name}: {text}")
        print(f"  WARN {name}: {text}")

    def merke(name: str) -> None:
        n_fail = [f for f in fails if f.startswith(name + ":")]
        n_warn = [w for w in warns if w.startswith(name + ":")]
        st = "fail" if n_fail else ("warn" if n_warn else "ok")
        status[name] = (st, [x.split(": ", 1)[1] for x in n_fail + n_warn])

    try:
        if not v.warten_health():
            fail("Server", f"lokale Instanz nicht erreichbar (Port {PORT_MOBIL})")
            try:
                aus = proc.communicate(timeout=5)[0] or ""
            except Exception:
                aus = ""
            print(aus[-1500:])
            return 1
        br.fehler_leeren()
        br.viewport(*v.VP_MOBIL)
        br.open(v.URL + "/")
        br.wait_bis('!!document.querySelector("input[type=password]")')
        br.eval(f'(() => {{ const p = document.querySelector("input[type=password]"); p.value = {json.dumps(pw)}; p.dispatchEvent(new Event("input", {{bubbles:true}})); }})()')
        br.eval('(() => { const b = [...document.querySelectorAll("button")].find(x => /anmelden/i.test(x.innerText)); b && b.click(); })()')
        if not br.wait_bis('location.hash.includes("dashboard")'):
            fail("Login", "Anmeldung auf Testinstanz fehlgeschlagen")
            return 1

        routen = v.routen_aus_db(data_dir / "Datenbank" / "reimora.sqlite")
        js_gemeldet: set[str] = set()
        for name, route, h1_soll in routen:
            br.logs_leeren()
            br.open(v.URL + "/" + route)
            geladen = br.wait_bis('(() => { const h = document.querySelector("h1"); return !!h && (document.querySelector("main")?.innerText || "").trim().length > 40; })()')
            shot = out / f"{name}.png"
            if not geladen:
                # Timeout: die vorherige Seite darf nicht als diese Seite ausgewertet werden
                fail(name, "Seite nicht geladen (Timeout)")
                try:
                    br.screenshot(shot)
                    shots.append((name, shot.name))
                except Exception:
                    pass
                merke(name)
                continue
            time.sleep(0.25)
            info = br.eval(MOBIL_EVAL)
            if not isinstance(info, dict):
                fail(name, f"keine Auswertung: {str(info)[:120]}")
                merke(name)
                continue
            if not info.get("h1"):
                fail(name, "h1 fehlt/leer")
            elif h1_soll and h1_soll.lower() not in str(info["h1"]).lower():
                fail(name, f"h1={info['h1']!r}, erwartet ~{h1_soll!r}")
            if info.get("bad"):
                fail(name, f"Textfehler {info['bad']}")
            if (info.get("overflow") or 0) > 1:
                fail(name, f"horiz. Überlauf {info['overflow']} px" + (f" ({'; '.join(info.get('ueber') or [])})" if info.get("ueber") else ""))
            if info.get("scrollX"):
                warn(name, f"horizontaler Scroll-Container: {', '.join(info['scrollX'])}")
            # Layout-Abgleich (1.0.3): Suchfeld, Kopfzeile und Zähler teilen die Kanten der Liste
            lay = info.get("layout") or {}
            L, I = lay.get("liste"), lay.get("inp")
            if L and I and (abs(I[0] - L[0]) > 1 or abs(I[1] - L[1]) > 1):
                fail(name, f"Suchfeld {I[0]}–{I[1]} ≠ Liste {L[0]}–{L[1]} (Filterbreite)")
            Hd, Z = lay.get("head"), lay.get("z")
            if L and Hd and (abs(Hd[0] - L[0]) > 1 or abs(Hd[1] - L[1]) > 1):
                fail(name, f"Kopfzeile {Hd[0]}–{Hd[1]} ≠ Liste {L[0]}–{L[1]}")
            if L and Z and abs(Z[1] - L[1]) > 1:
                fail(name, f"Zähler rechts {Z[1]} vs. Liste {L[1]} (Position)")
            for lab in info.get("labels") or []:
                fail(name, f"Kachel-Label bricht um: „{lab['text']}“ ({lab['zeilen']} Zeilen)")
            klein = info.get("klein") or []
            if klein:
                bsp = ", ".join(f"„{k['text'] or '?'}“ {k['w']}×{k['h']}" for k in klein[:4])
                warn(name, f"{len(klein)} Tap-Ziel(e) unter 40 px: {bsp}")
            errs = [e for e in br.errors() if str(e.get("text", ""))[:160] not in js_gemeldet]
            for e in errs:
                js_gemeldet.add(str(e.get("text", ""))[:160])
            if errs:
                fail(name, f"JS-Fehler: {str(errs[0].get('text', errs[0]))[:160]}")
            cons = br.console_errors()
            if cons:
                fail(name, f"Konsole: {cons[0][:160]}")
            netz = br.net_fehler()
            if netz:
                fail(name, f"HTTP: {netz[0][:160]}")
            if name == "dashboard":
                viol = (br.axe().get("violations") or [])
                if viol:
                    ids = ", ".join(f"{x.get('id')}({x.get('impact')})" for x in viol[:5])
                    warn(name, f"axe: {len(viol)} Verstöße: {ids}")
            br.screenshot(shot)
            shots.append((name, shot.name))
            merke(name)
            if status[name][0] == "ok":
                print(f"  ok   {name}")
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

    # Kontaktbogen — je Bild Status und Befunde
    teile = [BOGEN_HEAD.format(stamp=stamp.replace("-", " "), version=v.repo_version(),
                               fails=len(fails), warns=len(warns))]
    for name, datei in shots:
        st, texte = status.get(name, ("ok", []))
        stk = {"ok": "OK", "warn": "WARN", "fail": "FAIL"}[st]
        li = "".join(f"<li>{t}</li>" for t in texte)
        teile.append(
            f'<figure class="{st}"><img src="{datei}" alt="{name}">'
            f'<figcaption><span class="st {st}">{stk}</span>{name}'
            + (f"<ul>{li}</ul>" if li else "") + "</figcaption></figure>\n")
    teile.append("</div></body></html>\n")
    bogen = out / "index.html"
    bogen.write_text("".join(teile), encoding="utf-8")

    print(f"\nMobiler QuickCheck: {len(shots)} Seiten · FAIL {len(fails)} · WARN {len(warns)}")
    for f in fails:
        print("  FAIL " + f)
    for w in warns:
        print("  WARN " + w)
    print(f"Bogen: {bogen}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
