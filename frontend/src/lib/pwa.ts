/** Registers the service worker, which keeps the app installable and is where push arrives. */
export function registerServiceWorker(): void {
  // Service workers only exist on secure pages: https, or localhost. The kiosk's plain-http
  // local address simply doesn't get one, which is fine.
  if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
  // Straight away rather than after the page's "load" event: the app is tiny, and waiting made the
  // worker (and so push) unavailable for as long as anything on the page was still loading.
  navigator.serviceWorker.register('/sw.js').catch(() => {
    /* the app works without it */
  });
}
