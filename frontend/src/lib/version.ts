import { getHealth } from './api';

const POLL_MS = 60_000;

/**
 * Reload the page when the server reports a different build version, so the
 * kiosk picks up new deploys without anyone touching it. Skipped for "dev"
 * builds, which have no meaningful version.
 */
export function watchForNewVersion(): void {
  let known: string | null = null;

  async function check() {
    try {
      const { version } = await getHealth();
      if (version === 'dev') return;
      if (known === null) known = version;
      else if (version !== known) location.reload();
    } catch {
      // Server restarting or offline; try again next tick.
    }
  }

  check();
  setInterval(check, POLL_MS);
}
