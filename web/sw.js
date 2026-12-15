// Do not cache world state, credentials, pairing, archives or correspondence.
const cacheName = "yggdrasil-public-offline-v1";

self.addEventListener("install", event => {
  event.waitUntil(caches.open(cacheName).then(cache => cache.add("/offline.html")));
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key.startsWith("yggdrasil-public-") &&
    key !== cacheName).map(key => caches.delete(key)))));
});

self.addEventListener("fetch", event => {
  if (event.request.mode !== "navigate" || new URL(event.request.url).pathname !== "/") return;
  event.respondWith(fetch(event.request).catch(() => caches.match("/offline.html")));
});
