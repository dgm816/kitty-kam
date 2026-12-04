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

// --- push notifications -------------------------------------------------------------------

// The server sends a small JSON message: { title, body, tag, url, icon, badge }.
// Browsers (iOS especially) require every push to show a notification, so we always do.
self.addEventListener('push', (event) => {
  let message = {};
  try {
    message = event.data ? event.data.json() : {};
  } catch {
    message = { body: event.data ? event.data.text() : '' };
  }
  event.waitUntil(
    self.registration.showNotification(message.title || 'Kitty Kam', {
      body: message.body || '',
      tag: message.tag, // a newer notification with the same tag replaces the older one
      icon: message.icon || '/icon-192.png',
      badge: message.badge || '/icon-192.png',
      data: { url: message.url || '/' },
    }),
  );
});

// Tapping a notification brings the app to the front (or opens it) at the right screen.
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil(
    (async () => {
      // Only ever open our own pages, whatever the message said.
      let target = new URL('/', self.location.origin);
      try {
        const asked = new URL(event.notification.data?.url || '/', self.location.origin);
        if (asked.origin === self.location.origin) target = asked;
      } catch {
        /* keep the home page */
      }
      const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
      const open = windows.find((w) => new URL(w.url).origin === self.location.origin);
      if (open) {
        await open.focus();
        if ('navigate' in open) await open.navigate(target.href).catch(() => {});
      } else {
        await self.clients.openWindow(target.href);
      }
    })(),
  );
});
