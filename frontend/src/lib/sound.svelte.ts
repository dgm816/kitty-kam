const KEY = 'kitty-sound';

function read(): boolean {
  try {
    return localStorage.getItem(KEY) === '1';
  } catch {
    return false;
  }
}

/**
 * A short chime when a cat comes back, made with the Web Audio API so there is nothing to
 * download. Browsers only let a page make sound after the person has touched it, so turning
 * the switch on (a tap) unlocks it, and any later tap re-unlocks it after a reload.
 */
class Sound {
  enabled = $state(read());
  #context: AudioContext | undefined;

  /** Call from a tap. Safe to call as often as you like. */
  unlock(): void {
    try {
      this.#context ??= new AudioContext();
      if (this.#context.state === 'suspended') void this.#context.resume();
    } catch {
      /* no audio on this device */
    }
  }

  set(on: boolean): void {
    this.enabled = on;
    try {
      localStorage.setItem(KEY, on ? '1' : '0');
    } catch {
      /* remembered for this visit only */
    }
    if (on) {
      this.unlock();
      void this.chime(true);
    }
  }

  /**
   * Two rising notes. `force` is for a tap on the Test button or the switch: it plays even if
   * sound is off, and may wait for the audio engine to start. Without it (a cat arriving) we
   * only play if the page has already been unlocked, and otherwise stay quiet.
   */
  async chime(force = false): Promise<void> {
    if (!this.enabled && !force) return;
    const ctx = this.#context;
    if (!ctx) return;
    if (ctx.state === 'suspended' && force) {
      try {
        await ctx.resume();
      } catch {
        return;
      }
    }
    if (ctx.state !== 'running') return;
    const start = ctx.currentTime + 0.02;
    [660, 880].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      const t = start + i * 0.18;
      osc.type = 'sine';
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.exponentialRampToValueAtTime(0.25, t + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.4);
      osc.connect(gain).connect(ctx.destination);
      osc.start(t);
      osc.stop(t + 0.45);
    });
  }
}

export const sound = new Sound();
