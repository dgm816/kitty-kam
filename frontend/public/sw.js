// Kitty Kam service worker.
//
// It keeps the app installable, shows a friendly page when the server can't be reached, and
// (further down) receives push notifications. It deliberately caches almost nothing: the app
// reloads itself when a new version is deployed, and cached assets would fight that.

const CACHE = 'kitty-kam-offline-v1';
const OFFLINE = '/offline.html';

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.add(OFFLINE))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys()) if (key !== CACHE) await caches.delete(key);
      await self.clients.claim();
    })(),
  );
});

// Only page loads are handled. API calls, video and everything else go straight to the network.
// The page itself is always fetched fresh (it is tiny, and its assets are content-hashed), so a
// stale cached copy can neither hide a new deploy nor stand in for a server that is down.
self.addEventListener('fetch', (event) => {
  if (event.request.mode !== 'navigate') return;
  event.respondWith(
    fetch(event.request, { cache: 'no-store' }).catch(
      async () => (await caches.match(OFFLINE)) ?? Response.error(),
    ),
  );
});
