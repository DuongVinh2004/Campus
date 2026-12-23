/* Campus 24/7 service worker.
 *
 * It shows an "offline" page when a page cannot be loaded, keeps the build's hashed static files so the app opens faster, and
 * shows Web Push notifications the person turned on (a title and a link only; the content stays in the app's inbox). It never stores anything from the API, anything with cookies, or anything the server marked no-store,
 * so signing out or switching accounts cannot leave another person's data on the device.
 */
const VERSION = "campus247-sw-v1";
const STATIC_CACHE = `${VERSION}-static`;
const PAGE_CACHE = `${VERSION}-pages`;
const PRECACHE = ["/offline", "/icons/icon-192.png", "/icons/icon-512.png"];

/** The scripts and styles the offline page names: without them its own code fails and an error replaces the page. The browser
 *  has most of them already, from the page that installed this worker. */
async function keepOfflineFiles(cache) {
  const page = await cache.match("/offline");
  const files = page ? (await page.text()).match(/\/_next\/static\/[^"'\\\s]+\.(?:js|css)/g) || [] : [];
  await Promise.all([...new Set(files)].map((path) => cache.add(path).catch(() => undefined)));
}

/** Never answered from or written to a cache: the API, the health endpoints, downloads (Range requests) and anything not GET. */
function isUncacheable(request, url) {
  return (
    request.method !== "GET" ||
    url.origin !== self.location.origin ||
    url.pathname.startsWith("/v1/") ||
    url.pathname.startsWith("/api/") ||
    url.pathname.startsWith("/health") ||
    url.pathname === "/metrics" ||
    request.headers.has("range")
  );
}

/** A response that is safe to keep: it succeeded, and the server did not ask for it to stay private or set a cookie. */
function isStorable(response) {
  if (!response || response.status !== 200 || response.type === "opaque") return false;
  const control = (response.headers.get("cache-control") || "").toLowerCase();
  return !control.includes("no-store") && !control.includes("private") && !response.headers.has("set-cookie");
}

self.addEventListener("install", (event) => {
  // One missing file must not stop the worker from installing: keep what can be fetched, skip the rest.
  event.waitUntil(
    caches
      .open(STATIC_CACHE)
      .then((cache) => cache
        .addAll(PRECACHE)
        .catch(() => Promise.all(PRECACHE.map((path) => cache.add(path).catch(() => undefined))))
        .then(() => keepOfflineFiles(cache))
        .catch(() => undefined))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((name) => !name.startsWith(VERSION)).map((name) => caches.delete(name))))
      // The browser asks for the page while this worker is still starting, which takes a phone a noticeable moment.
      .then(() => self.registration.navigationPreload && self.registration.navigationPreload.enable())
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (isUncacheable(request, url)) return; // the browser handles it as if there were no service worker

  if (request.mode === "navigate") {
    // Pages: always try the network; offline, show the offline page. Pages themselves are never stored (they can hold personal data).
    event.respondWith(Promise.resolve(event.preloadResponse).then((page) => page || fetch(request)).catch(() => caches.match("/offline").then((page) => page || Response.error())));
    return;
  }

  if (url.pathname.startsWith("/_next/static/") || url.pathname.startsWith("/icons/")) {
    event.respondWith(
      caches.match(request).then(
        (hit) =>
          hit ||
          fetch(request).then((response) => {
            if (isStorable(response)) {
              const copy = response.clone();
              caches.open(STATIC_CACHE).then((cache) => cache.put(request, copy));
            }
            return response;
          }),
      ),
    );
  }
});

/** The page tells the worker to forget everything, for example when a person signs out. */
self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "campus247:clear-caches") {
    event.waitUntil(caches.keys().then((names) => Promise.all(names.map((name) => caches.delete(name)))));
  }
});

/** Only a path on this site may be opened from a notification; anything else opens the inbox. */
function safeLink(link) {
  try {
    const url = new URL(typeof link === "string" ? link : "/notifications", self.location.origin);
    if (url.origin !== self.location.origin) return "/notifications";
    // Announcement notices sent before 22/12/2026 carry "/announcements/<id>", which is not a page.
    const old = /^\/announcements\/([0-9a-f-]{36})$/i.exec(url.pathname);
    return old ? "/announcements?id=" + old[1] : url.pathname + url.search + url.hash;
  } catch (error) {
    return "/notifications";
  }
}

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (error) {
    data = {};
  }
  const title = typeof data.title === "string" && data.title ? data.title.slice(0, 120) : "Campus 24/7 có thông báo mới";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: "Mở để xem chi tiết.",
      icon: "/icons/icon-192.png",
      badge: "/icons/icon-192.png",
      tag: typeof data.tag === "string" ? data.tag : undefined,
      data: { link: safeLink(data.link) },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const link = safeLink(event.notification.data && event.notification.data.link);
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      for (const client of windows) {
        if (new URL(client.url).origin === self.location.origin && "focus" in client) {
          return client.focus().then((focused) => (focused && "navigate" in focused ? focused.navigate(link) : undefined));
        }
      }
      return self.clients.openWindow(link);
    }),
  );
});
