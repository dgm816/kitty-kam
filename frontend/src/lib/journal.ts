import type { JournalEntry } from './api';

/** The one-tap buttons, in the order they appear. Kinds must match the backend's MANUAL_KINDS. */
export const QUICK = [
  { kind: 'fed', icon: '🍽️', label: 'Fed them' },
  { kind: 'treats', icon: '🐟', label: 'Treats' },
  { kind: 'water', icon: '💧', label: 'Water' },
  { kind: 'played', icon: '🧶', label: 'Played' },
  { kind: 'cuddles', icon: '💛', label: 'Cuddles' },
] as const;

const AUTO = {
  arrived: { icon: '🏠', verb: 'is back' },
  left: { icon: '🌳', verb: 'wandered off' },
} as const;

/** Icon and wording for one journal line. */
export function describeEntry(e: Pick<JournalEntry, 'kind' | 'cat' | 'source'>): {
  icon: string;
  text: string;
} {
  if (e.kind in AUTO) {
    const auto = AUTO[e.kind as keyof typeof AUTO];
    return { icon: auto.icon, text: `${e.cat ?? 'A cat'} ${auto.verb}` };
  }
  const quick = QUICK.find((q) => q.kind === e.kind);
  const base = quick?.label ?? e.kind;
  return { icon: quick?.icon ?? '📝', text: e.cat ? `${base} (${e.cat})` : base };
}

/** Local midnight to the next local midnight, `daysAgo` days back. Safe across clock changes. */
export function dayRange(daysAgo: number, now: Date): { start: Date; end: Date } {
  const y = now.getFullYear();
  const m = now.getMonth();
  const d = now.getDate() - daysAgo;
  return { start: new Date(y, m, d), end: new Date(y, m, d + 1) };
}

export function dayTitle(daysAgo: number, now: Date): string {
  if (daysAgo === 0) return 'Today';
  if (daysAgo === 1) return 'Yesterday';
  const { start } = dayRange(daysAgo, now);
  return start.toLocaleDateString([], { weekday: 'long', month: 'short', day: 'numeric' });
}

/** "under a minute", "45 min", "2 h", "2 h 10 min", "2 d 4 h". */
export function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return 'under a minute';
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  if (h >= 24) {
    const days = Math.floor(h / 24);
    return h % 24 ? `${days} d ${h % 24} h` : `${days} d`;
  }
  const rest = minutes % 60;
  return rest ? `${h} h ${rest} min` : `${h} h`;
}
