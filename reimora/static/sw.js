// Minimaler Service-Worker: nur die App-Hülle (Shell) wird gecacht — keine Daten, keine /api-Antworten.
const SHELL = "reimora-shell-v11";
const FILES = ["/", "/style.css", "/app.js", "/p2.js", "/p3.js", "/p4.js", "/p5.js", "/manifest.webmanifest", "/icon.svg", "/icon-180.png", "/icon-512.png", "/icon-maskable-512.png", "/logo-mark.svg", "/logo-light.svg"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES))));
self.addEventListener("activate", (e) =>
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL).map((k) => caches.delete(k))))));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api/")) return;
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const k = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, k)); }
    return r;
  }).catch(() => caches.match(e.request)));
});
