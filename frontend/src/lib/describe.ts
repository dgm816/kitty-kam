import type { Presence } from './api';
import { ago } from './time';

export type Tone = 'home' | 'out' | 'unsure';

export interface Card {
  tone: Tone;
  icon: string;
  headline: string;
  detail: string;
}

/** Kid-friendly wording for a cat's presence. Hedges when the guess is shaky. */
export function describe(p: Presence, now: Date): Card {
  const seen = p.last_seen ? `Seen ${ago(p.last_seen, now)}` : 'No sightings yet';

  if (p.state === 'inside') {
    const sure = p.confidence >= 0.7;
    return {
      tone: 'home',
      icon: '🏠',
      headline: `${p.cat} is ${sure ? '' : 'probably '}home`,
      detail: seen,
    };
  }
  if (p.state === 'outside') {
    const sure = p.confidence >= 0.6;
    return {
      tone: 'out',
      icon: '🌳',
      headline: `${p.cat} is ${sure ? '' : 'probably '}outside`,
      detail: seen,
    };
  }
  // Unknown: say where we last saw them, if ever.
  const where = p.last_seen_where ? ` ${p.last_seen_where}` : '';
  return {
    tone: 'unsure',
    icon: '❓',
    headline: `Where's ${p.cat}?`,
    detail: p.last_seen ? `Last seen${where} ${ago(p.last_seen, now)}` : seen,
  };
}
