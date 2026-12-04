import type { Presence } from './api';
import { duration } from './journal';
import { ago } from './time';

export type Tone = 'home' | 'nap' | 'out' | 'away' | 'unsure';

export interface Card {
  tone: Tone;
  icon: string;
  headline: string;
  detail: string;
}

/**
 * Kid-friendly wording for where a cat is. Hedges where we're guessing: a cat out of view
 * in the cat house is "probably napping", not "definitely there".
 */
export function describe(p: Presence, now: Date): Card {
  const seen = p.last_seen ? ago(p.last_seen, now) : null;
  switch (p.state) {
    case 'here':
      return { tone: 'home', icon: '🏠', headline: `${p.cat} is here`, detail: `Seen ${seen}` };
    case 'resting':
      return {
        tone: 'nap',
        icon: '😴',
        headline: `${p.cat} is probably napping`,
        detail: `Last seen in the cat house ${seen}`,
      };
    case 'nearby':
      return { tone: 'out', icon: '🌳', headline: `${p.cat} is nearby`, detail: `Last seen outside ${seen}` };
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
