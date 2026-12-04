/** Registers the service worker, which keeps the app installable and is where push arrives. */
export function registerServiceWorker(): void {
  // Service workers only exist on secure pages: https, or localhost. The kiosk's plain-http
  // local address simply doesn't get one, which is fine.
  if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
  addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {
      /* the app works without it */
    });
  });
}
