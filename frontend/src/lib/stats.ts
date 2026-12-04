import type { Stay, Trip } from './api';

export type Kind = 'left' | 'arrived';

export const WEEKDAYS = [
  'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday',
] as const;

/** Rows are weekdays, Monday first; columns are hours 0-23. Local time, so daylight saving is right. */
export function heatmap(trips: Trip[], kind: Kind): number[][] {
  const grid = WEEKDAYS.map(() => new Array<number>(24).fill(0));
  for (const trip of trips) {
    if (trip.kind !== kind) continue;
    const when = new Date(trip.at);
    grid[(when.getDay() + 6) % 7][when.getHours()]++;
  }
  return grid;
}

export function maxCell(grid: number[][]): number {
  return Math.max(0, ...grid.flat());
}

/** 0 = none; 1-5 = five steps from "a few" to "the most", relative to the busiest cell. */
export function binOf(count: number, max: number): 0 | 1 | 2 | 3 | 4 | 5 {
  if (count <= 0 || max <= 0) return 0;
  return Math.min(5, Math.max(1, Math.ceil((count / max) * 5))) as 1 | 2 | 3 | 4 | 5;
}

/** The hour of day with the most trips, or null if there are none. */
export function peakHour(grid: number[][]): { hour: number; count: number } | null {
  const byHour = new Array<number>(24).fill(0);
  for (const row of grid) row.forEach((n, h) => (byHour[h] += n));
  const best = Math.max(...byHour);
  return best > 0 ? { hour: byHour.indexOf(best), count: best } : null;
}

export interface Outing {
  cat: string;
  start: Date;
  end: Date;
  seconds: number;
}

/** Completed absences: each departure paired with the same cat's next arrival. */
export function outings(trips: Trip[]): Outing[] {
  const result: Outing[] = [];
  const cats = new Set(trips.map((t) => t.cat));
  for (const cat of cats) {
    const mine = trips
      .filter((t) => t.cat === cat)
      .sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime());
    let left: Date | null = null;
    for (const trip of mine) {
      const when = new Date(trip.at);
      if (trip.kind === 'left') left = when;
      else if (left) {
        result.push({ cat, start: left, end: when, seconds: (when.getTime() - left.getTime()) / 1000 });
        left = null;
      }
      // An arrival with no departure before it: we don't know when they left, so no outing.
    }
  }
  return result;
}

const ms = (iso: string) => new Date(iso).getTime();
const overlap = (aStart: number, aEnd: number, bStart: number, bEnd: number) =>
  Math.max(0, Math.min(aEnd, bEnd) - Math.max(aStart, bStart)) / 1000;

export interface DayHome {
  day: Date;
  /** Seconds with us, away, and the time we can speak about (after the first sighting, up to now). */
  home: number;
  away: number;
  covered: number;
}

/**
 * Time with us and away for each local day, oldest first, ending today. For several cats it is
 * the per-cat average over the cats we have data for that day. A day before we ever saw a cat
 * has `covered: 0`: unknown, neither home nor away.
 */
export function homeByDay(
  stays: Stay[],
  knownFrom: Record<string, string | null>,
  cats: string[],
  days: number,
  now: Date,
): DayHome[] {
  return Array.from({ length: days }, (_, i) => {
    const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() - (days - 1 - i));
    const next = new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1);
    const [from, to] = [day.getTime(), Math.min(next.getTime(), now.getTime())];
    let [home, away, covered, counted] = [0, 0, 0, 0];
    for (const cat of cats) {
      const known = knownFrom[cat];
      if (!known) continue;
      const seconds = overlap(ms(known), now.getTime(), day.getTime(), next.getTime());
      if (seconds <= 0) continue;
      const atHome = stays
        .filter((s) => s.cat === cat)
        .reduce((sum, s) => sum + overlap(ms(s.start), ms(s.end), from, to), 0);
      home += atHome;
      away += Math.max(0, seconds - atHome);
      covered += seconds;
      counted++;
    }
    return counted
      ? { day, home: home / counted, away: away / counted, covered: covered / counted }
      : { day, home: 0, away: 0, covered: 0 };
  });
}

/** The share (0 to 1) of the time we could tell that the cats were with us; null if we know nothing yet. */
export function shareHome(days: DayHome[]): number | null {
  const covered = days.reduce((sum, d) => sum + d.covered, 0);
  if (covered <= 0) return null;
  return Math.min(1, days.reduce((sum, d) => sum + d.home, 0) / covered);
}

/** "8 AM", "12 PM", "12 AM". */
export function formatHour(hour: number): string {
  const h12 = hour % 12 === 0 ? 12 : hour % 12;
  return `${h12} ${hour < 12 ? 'AM' : 'PM'}`;
}

/** "8-9 AM", or "11 AM-12 PM" when the hour straddles noon. */
export function hourSpan(hour: number): string {
  const a = formatHour(hour);
  const b = formatHour((hour + 1) % 24);
  return a.slice(-2) === b.slice(-2) ? `${a.slice(0, -3)}–${b}` : `${a}–${b}`;
}
