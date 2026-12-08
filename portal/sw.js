// Guarda la última versión consultada para uso sin señal (RNF-04).
var V = "acopio-v2", SHELL = ["./", "app.js", "fonts/roboto-300.woff2", "fonts/roboto-700.woff2", "data/territorio.json", "assets/portada/1.webp", "assets/isotipo.svg", "assets/elize-gris.svg"];
self.addEventListener("install", function (e) { e.waitUntil(caches.open(V).then(function (c) { return c.addAll(SHELL); }).then(function () { return self.skipWaiting(); })); });
self.addEventListener("activate", function (e) { e.waitUntil(caches.keys().then(function (k) { return Promise.all(k.filter(function (x) { return x !== V; }).map(function (x) { return caches.delete(x); })); }).then(function () { return self.clients.claim(); })); });
self.addEventListener("fetch", function (e) {
  var r = e.request; if (r.method !== "GET") return;
  var u = new URL(r.url); if (u.origin !== location.origin) return;
  if (/^\/(api|panel)\//.test(u.pathname) || u.searchParams.has("vista")) return;  // datos privados del panel: nunca a la caché
  e.respondWith(fetch(r).then(function (res) { var cp = res.clone(); caches.open(V).then(function (c) { c.put(r, cp); }); return res; })
    .catch(function () { return caches.match(r, { ignoreSearch: true }); }));
});
