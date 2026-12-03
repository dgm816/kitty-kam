/** True between `start` and `end` (HH:MM), including ranges that wrap past midnight. */
export function isNight(now: Date, start: string, end: string): boolean {
  const minutes = (hhmm: string) => {
    const [h, m] = hhmm.split(':').map(Number);
    return h * 60 + m;
  };
  const t = now.getHours() * 60 + now.getMinutes();
  const a = minutes(start);
  const b = minutes(end);
  if (a === b) return false;
  return a < b ? t >= a && t < b : t >= a || t < b;
}
