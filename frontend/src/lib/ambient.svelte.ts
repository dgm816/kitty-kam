import type { Settings } from './api';
import { isNight } from './night';

const MOVE_PX = 6; // ignore mouse jitter and the synthetic moves browsers fire after layout
const EVENT_WAKE_MS = 60_000; // after a cat event, stay awake this long before dimming again
const TOAST_MS = 12_000;

/**
 * Ambient mode: after a while with no touch, fade the screen down; wake on touch
 * or when a cat comes or goes. A dim screen swallows the tap that wakes it, so
 * nobody presses a button they can't see.
 */
class Ambient {
  dim = $state(false);
  level = $state(0.8);
  night = $state(false);
  now = $state(new Date());
  toast: { icon: string; text: string } | null = $state(null);

  /** Called when the screen dims (the app uses it to return to the live view). */
  onDim: (() => void) | null = null;

  #settings: Settings | null = null;
  #idleMs = 0;
  #deadline = 0;
  #swallowClicksUntil = 0;
  #pointer = { x: -1, y: -1 };
  #tick: ReturnType<typeof setInterval> | undefined;
  #toastTimer: ReturnType<typeof setTimeout> | undefined;
  #stop: (() => void) | undefined;

  /** `idleSeconds` overrides the server setting (used by ?idle=N for testing). */
  start(settings: Settings, idleSeconds?: number): void {
    this.stop();
    this.#settings = settings;
    this.#idleMs = (idleSeconds ?? settings.idle_seconds) * 1000;
    this.poke();
    this.#update();

    const activity = (event: Event) => this.#activity(event as PointerEvent);
    const click = (event: Event) => {
      if (Date.now() < this.#swallowClicksUntil) {
        event.stopPropagation();
        event.preventDefault();
      }
    };
    const events = ['pointerdown', 'pointermove', 'keydown', 'wheel'] as const;
    for (const name of events) window.addEventListener(name, activity, true);
    window.addEventListener('click', click, true);
    this.#stop = () => {
      for (const name of events) window.removeEventListener(name, activity, true);
      window.removeEventListener('click', click, true);
    };
    this.#tick = setInterval(() => this.#update(), 1000);
  }

  stop(): void {
    this.#stop?.();
    this.#stop = undefined;
    clearInterval(this.#tick);
    this.dim = false;
  }

  /** Count this moment as activity: wake up and restart the idle countdown. */
  poke(): void {
    this.#deadline = Date.now() + this.#idleMs;
    this.dim = false;
  }

  /** Wake for a cat event, then dim again after a minute rather than the full idle time. */
  wakeForEvent(): void {
    this.#deadline = Date.now() + Math.min(this.#idleMs || EVENT_WAKE_MS, EVENT_WAKE_MS);
    this.dim = false;
  }

  showToast(icon: string, text: string): void {
    this.toast = { icon, text };
    clearTimeout(this.#toastTimer);
    this.#toastTimer = setTimeout(() => (this.toast = null), TOAST_MS);
  }

  #activity(event: PointerEvent): void {
    if (event.type === 'pointermove') {
      const moved = Math.hypot(event.clientX - this.#pointer.x, event.clientY - this.#pointer.y);
      this.#pointer = { x: event.clientX, y: event.clientY };
      if (moved < MOVE_PX) return;
    }
    if (this.dim && (event.type === 'pointerdown' || event.type === 'keydown')) {
      event.stopPropagation();
      event.preventDefault();
      this.#swallowClicksUntil = Date.now() + 500;
    }
    this.poke();
  }

  #update(): void {
    this.now = new Date();
    const s = this.#settings;
    if (!s) return;
    this.night = isNight(this.now, s.night.start, s.night.end);
    this.level = this.night ? s.night.dim_level : s.dim_level;
    if (!this.dim && this.#idleMs > 0 && Date.now() >= this.#deadline) {
      this.dim = true;
      this.onDim?.();
    }
  }
}

export const ambient = new Ambient();
