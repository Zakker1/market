/* Sauda service worker: makes the site installable and keeps it usable on a bad connection.
   - Static files (/static, versioned with ?v=) are served from the cache first.
   - Pages always come from the network; without a connection the offline page is shown.
     Pages are not cached on purpose: profile, chats and payments must not stay on a shared phone.
   - API calls are never touched. */
// The server fills in the current stylesheet and script URLs (with their ?v=) and the version from them,
// so a new release replaces the old cache.
const ASSETS = [/*ASSETS*/];
const VERSION = "sauda-/*RELEASE*/"; // made from the content of every file in /static
const PRECACHE = ["/offline", "/static/icons/icon-192.png", ...ASSETS];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

// Web Push: show the notification and open its page on a click (only our own pages).
self.addEventListener("push", (event) => {
  let d = {};
  try { d = event.data ? event.data.json() : {}; } catch (e) { d = { body: event.data && event.data.text() }; }
  event.waitUntil(self.registration.showNotification(d.title || "Sauda", {
    body: d.body || "", icon: "/static/icons/icon-192.png", badge: "/static/icons/icon-192.png",
    data: { link: typeof d.link === "string" && d.link.startsWith("/") ? d.link : "/notifications" },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data.link, location.origin).href;
  event.waitUntil(self.clients.matchAll({ type: "window" }).then((list) => {
    const open = list.find((c) => c.url === url);
    return open ? open.focus() : self.clients.openWindow(url);
  }));
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(() => caches.match("/offline")));
    return;
  }
  if (url.pathname.startsWith("/static/video/")) return; // asked for in parts (206), which this cache cannot hold
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(caches.open(VERSION).then(async (cache) => {
      const hit = await cache.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) cache.put(req, res.clone());
      return res;
    }));
  }
});
