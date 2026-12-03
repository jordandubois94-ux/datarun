// Appli installée sur le téléphone : fichiers du site gardés en mémoire, feuille de route lisible sans réseau.
const C = "datarun-4";
const GARDE = ["/hors-ligne", "/feuille?pour=moi", "/feuille?pour=poche", "/feuille?pour=proches"];
self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(C).then((c) => Promise.allSettled(GARDE.map((u) => c.add(u)))).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== C).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin) return;
  if (u.pathname.startsWith("/dr/") && (u.search || u.pathname.includes("/fonts/"))) {            // fichiers versionnés : la copie suffit
    e.respondWith(caches.match(r).then((m) => m || fetch(r).then((x) => { if (x.ok) { const y = x.clone(); caches.open(C).then((c) => c.put(r, y)); } return x; })));
  } else if (r.mode === "navigate") {
    e.respondWith(fetch(r).then((x) => {
      if (x.ok && !x.redirected && u.pathname === "/feuille") { const y = x.clone(); caches.open(C).then((c) => c.put(r, y)); }
      return x;
    }).catch(() => caches.match(r).then((m) => m || caches.match("/hors-ligne"))));
  }
});
