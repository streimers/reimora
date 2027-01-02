// Minimaler Service-Worker: nur die App-Hülle (Shell) wird gecacht — keine Daten, keine /api-Antworten.
// 0.14.13 (A-213): neuer SW übernimmt sofort (skipWaiting/clients.claim) statt bis zum Schließen aller Fenster zu warten.
const SHELL = "reimora-shell-v60";
const FILES = ["/", "/theme.js", "/wasserzeichen.svg", "/style.css", "/app.js", "/p2.js", "/p3.js", "/p4.js", "/p5.js", "/p6.js", "/manifest.webmanifest", "/icon-k2.svg", "/icon-k2-180.png", "/icon-k2-512.png", "/icon-k2-maskable-512.png"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) =>
  e.waitUntil(caches.keys()
    .then((ks) => Promise.all(ks.filter((k) => k !== SHELL).map((k) => caches.delete(k))))
    .then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api/")) return;
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const k = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, k)); }
    return r;
  }).catch(() => caches.match(e.request)));
});
