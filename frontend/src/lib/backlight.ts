/**
 * Real backlight control on the kiosk. A page can't touch the screen's backlight, so the
 * kiosk opens the app with ?backlight=1 and a helper on the Pi (kiosk/kitty-backlight,
 * listening on 127.0.0.1) does it. Phones never have the parameter, so they never call it.
 */

export const HELPER_URL = 'http://127.0.0.1:8765/backlight';

/** Levels while dimmed (0..1). 0 is the panel's lowest setting, not off. Fixed for now. */
export const DIM_DAY = 0.25;
export const DIM_NIGHT = 0;

/** How often the page repeats its level, so the helper's watchdog knows it is alive. */
export const RESEND_MS = 60_000;

export function backlightEnabled(search: string): boolean {
  return new URLSearchParams(search).has('backlight');
}

export function backlightLevel(dim: boolean, night: boolean): number {
  if (!dim) return 1;
  return night ? DIM_NIGHT : DIM_DAY;
}

/** Best effort: if the helper isn't there, the CSS veil still dims the picture. */
export function sendBacklight(level: number): void {
  // A plain string body is a "simple" request: no CORS preflight.
  fetch(HELPER_URL, { method: 'POST', body: JSON.stringify({ level }) }).catch(() => {});
}
