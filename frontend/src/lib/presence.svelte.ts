import { getPresence, type CatState, type Presence } from './api';

const POLL_MS = 5000;

export interface PresenceChange {
  cat: string;
  state: 'back' | 'away';
}

const isHome = (state: CatState) => state === 'here' || state === 'resting' || state === 'nearby';

/**
 * One shared poll of /api/presence for the whole app. Screens read `cats`;
 * ambient mode listens for changes so it can wake up when a cat comes or goes.
 */
class PresenceStore {
  cats: Presence[] = $state([]);
  loaded = $state(false);
  failed = $state(false);
  now = $state(new Date());

  #last = new Map<string, CatState>();
  #listeners = new Set<(change: PresenceChange) => void>();
  #timer: ReturnType<typeof setInterval> | undefined;

  onChange(listener: (change: PresenceChange) => void): () => void {
    this.#listeners.add(listener);
    return () => this.#listeners.delete(listener);
  }

  start(): void {
    if (this.#timer) return;
    void this.refresh();
    this.#timer = setInterval(() => void this.refresh(), POLL_MS);
  }

  stop(): void {
    clearInterval(this.#timer);
    this.#timer = undefined;
  }

  async refresh(): Promise<void> {
    try {
      const next = await getPresence();
      this.#detect(next);
      this.cats = next;
      this.failed = false;
    } catch {
      this.failed = true; // keep showing the last good data
    } finally {
      this.loaded = true;
      this.now = new Date();
    }
  }

  /** Tell listeners a cat came or went. Also used by ?demo=1 to fake one. */
  emit(change: PresenceChange): void {
    for (const listener of this.#listeners) listener(change);
  }

  // Only a cat coming back or wandering off counts. The first poll just records the starting
  // state, a cat's very first sighting isn't an arrival, and here <-> napping isn't news.
  #detect(next: Presence[]): void {
    for (const p of next) {
      const before = this.#last.get(p.cat);
      this.#last.set(p.cat, p.state);
      if (before === undefined || before === 'unknown') continue;
      if (!isHome(before) && isHome(p.state)) this.emit({ cat: p.cat, state: 'back' });
      else if (isHome(before) && p.state === 'away') this.emit({ cat: p.cat, state: 'away' });
    }
  }
}

export const presence = new PresenceStore();
