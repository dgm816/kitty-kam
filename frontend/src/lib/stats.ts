import type { Trip } from './api';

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

/** Completed outings: each departure paired with the same cat's next arrival. */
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

const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const dayKey = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;

/** One entry per local day, oldest first, ending today, with that day's count of `kind`. */
export function perDay(trips: Trip[], kind: Kind, days: number, now: Date): { day: Date; count: number }[] {
  const counts = new Map<string, number>();
  for (const trip of trips) {
    if (trip.kind !== kind) continue;
    const key = dayKey(new Date(trip.at));
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return Array.from({ length: days }, (_, i) => {
    const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() - (days - 1 - i));
    return { day, count: counts.get(dayKey(day)) ?? 0 };
  });
}

/**
 * How many days to average over: the days in the range, but never counting days before the
 * very first recorded trip, so a new install isn't diluted by weeks of nothing.
 */
export function activeDays(rangeStart: Date, firstAt: Date | null, now: Date): number {
  const from = firstAt && firstAt > rangeStart ? firstAt : rangeStart;
  const span = (startOfDay(now).getTime() - startOfDay(from).getTime()) / 86_400_000;
  return Math.max(1, Math.round(span) + 1);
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

/** Average to one decimal, without a trailing ".0": 2, 2.5, 0.3. */
export function oneDecimal(n: number): string {
  return (Math.round(n * 10) / 10).toString();
}
