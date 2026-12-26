#!/usr/bin/env python3
"""Mobiler QuickCheck für Reimora (Sören 26.12.2026: Desktop und mobil gehören zusammen).

Schnell, rein optisch/automatisch für die mobile Variante (390×844):
  - eigene Instanz aus diesem Repo mit frischer DB-Kopie (Mechanik der validierung.py,
    Port 9141, Schreiben dort gefahrlos), Login automatisch
  - alle Seiten (Routen aus `routen_aus_db`) mobil abgelaufen:
      FAIL: horizontaler Überlauf, mehrzeilige Kachel-Labels (`.number-label`, z. B. „Zu
            bestätigen"), JS-/Konsolen-/Netz-Fehler, Textfehler (NaN, undefined, € €)
      WARN: Tap-Ziele kleiner als 40 px (`button`, `.btn`, `.again`, `[role=button]`; die
            Standard-Buttons sind systemweit 42 px hoch — das ist Hausstandard, kein Befund),
            axe-Kontrastverstöße auf dem Dashboard
  - Screenshot je Seite + Kontaktbogen `index.html` (alle Bilder auf einer Seite)

Aufruf (aus reimora-addon/):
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
  const labels = [...document.querySelectorAll(".number-label")].filter(sichtbar).map((el) => {
    const cs = getComputedStyle(el);
    const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.25 || 14;
    const k = el.cloneNode(true);
    const zeilen = Math.max(1, Math.round(el.getBoundingClientRect().height / lh));
    return { text: (el.innerText || "").trim(), zeilen };
  }).filter((x) => x.zeilen > 1);
  const klein = [...document.querySelectorAll("button, .btn, .again, [role=button]")]
    .filter(sichtbar)
    .map((el) => {
      const r = el.getBoundingClientRect();
      return { text: (el.innerText || el.getAttribute("aria-label") || "").trim().slice(0, 24),
               w: Math.round(r.width), h: Math.round(r.height) };
    })
    .filter((x) => x.w < 40 || x.h < 40);
  return JSON.stringify({
    hash: location.hash,
    h1: h1 ? h1.innerText.trim() : null,
    overflow, ueber, labels, klein, bad,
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
 img{{width:100%;display:block;border-radius:6px}} figcaption{{margin-top:6px;font-weight:600}}
 .bad{{color:#a3261a}} .warn{{color:#8a5a00}}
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

    data_dir = v.BASE / "data"
    options = v.BASE / "options.json"
    pw = "Mobilcheck-" + stamp
    if data_dir.exists():
        shutil.rmtree(data_dir)
    v.BASE.mkdir(parents=True, exist_ok=True)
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

    proc = v.server_starten(data_dir, options)
    br = v.Browser(f"reimora-mobil-{os.getpid()}")
    fails: list[str] = []
    warns: list[str] = []
    shots: list[tuple[str, str]] = []

    def fail(name: str, text: str) -> None:
        fails.append(f"{name}: {text}")
        print(f"  FAIL {name}: {text}")

    def warn(name: str, text: str) -> None:
        warns.append(f"{name}: {text}")
        print(f"  WARN {name}: {text}")

    try:
        if not v.warten_health():
            print("FAIL Server: lokale Instanz nicht erreichbar (Port 9141)")
            print(proc.stdout.read()[-1500:] if proc.stdout else "")
            return 1
        br.fehler_leeren()
        br.viewport(*v.VP_MOBIL)
        br.open(v.URL + "/")
        br.wait_bis('!!document.querySelector("input[type=password]")')
        br.eval(f'(() => {{ const p = document.querySelector("input[type=password]"); p.value = {json.dumps(pw)}; p.dispatchEvent(new Event("input", {{bubbles:true}})); }})()')
        br.eval('(() => { const b = [...document.querySelectorAll("button")].find(x => /anmelden/i.test(x.innerText)); b && b.click(); })()')
        if not br.wait_bis('location.hash.includes("dashboard")'):
            print("FAIL Login: Anmeldung auf Testinstanz fehlgeschlagen")
            return 1

        routen = v.routen_aus_db(data_dir / "Datenbank" / "reimora.sqlite")
        js_gemeldet: set[str] = set()
        for name, route, _h1 in routen:
            br.logs_leeren()
            br.open(v.URL + "/" + route)
            br.wait_bis('(() => { const h = document.querySelector("h1"); return !!h && (document.querySelector("main")?.innerText || "").trim().length > 40; })()')
            time.sleep(0.25)
            info = br.eval(MOBIL_EVAL)
            if not isinstance(info, dict):
                fail(name, f"keine Auswertung: {str(info)[:120]}")
                continue
            if not info.get("h1"):
                fail(name, "h1 fehlt/leer")
            if info.get("bad"):
                fail(name, f"Textfehler {info['bad']}")
            if (info.get("overflow") or 0) > 1:
                fail(name, f"horiz. Überlauf {info['overflow']} px" + (f" ({'; '.join(info.get('ueber') or [])})" if info.get("ueber") else ""))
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
            shot = out / f"{name}.png"
            br.screenshot(shot)
            shots.append((name, shot.name))
            if not fails or not fails[-1].startswith(name + ":"):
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

    # Kontaktbogen
    teile = [BOGEN_HEAD.format(stamp=stamp.replace("-", " "), version=v.repo_version(),
                               fails=len(fails), warns=len(warns))]
    for name, datei in shots:
        teile.append(f'<figure><img src="{datei}" alt="{name}"><figcaption>{name}</figcaption></figure>\n')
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
