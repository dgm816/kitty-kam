import type { Presence } from './api';
import { duration } from './journal';
import { ago } from './time';

export type Tone = 'home' | 'out' | 'away' | 'unsure';

export interface Card {
  tone: Tone;
  icon: string;
  headline: string;
  detail: string;
}

/**
 * Kid-friendly wording for where a cat is. A cat that has just dropped out of view still counts
 * as here for a few minutes, so it says "out of view" rather than claiming it left.
 */
export function describe(p: Presence, now: Date): Card {
  const seen = p.last_seen ? ago(p.last_seen, now) : null;
  switch (p.state) {
    case 'here':
      return { tone: 'home', icon: '🏠', headline: `${p.cat} is here`, detail: `Seen ${seen}` };
    case 'out_of_view':
      return { tone: 'out', icon: '🙈', headline: `${p.cat} is out of view`, detail: `Last seen ${seen}` };
    case 'away': {
      const gone = p.since ? (now.getTime() - new Date(p.since).getTime()) / 1000 : 0;
      return {
        tone: 'away',
        icon: '🧭',
        headline: `${p.cat} is away`,
        detail: gone > 0 ? `Away for ${duration(gone)}` : `Last seen ${seen}`,
      };
    }
    default:
      return { tone: 'unsure', icon: '❓', headline: `Where's ${p.cat}?`, detail: 'No sightings yet' };
  }
}
