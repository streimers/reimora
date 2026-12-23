"use strict";
// Theme vor dem ersten Render setzen (synchron im <head>, CSP: script-src 'self' erlaubt keine Inline-Skripte).
(() => {
  let saved = null;
  try { saved = localStorage.getItem("reimora-theme"); } catch (_) { /* Speicher gesperrt */ }
  const dunkel = saved === "dark" || saved === "light" ? saved === "dark" : !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dunkel ? "dark" : "light";
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = dunkel ? "#0f1413" : "#1d2423";
})();
