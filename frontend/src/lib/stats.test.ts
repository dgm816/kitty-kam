import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  activeDays, binOf, formatHour, heatmap, hourSpan, maxCell, oneDecimal, outings, peakHour, perDay,
} from './stats.ts';

type Trip = { at: string; kind: 'left' | 'arrived'; cat: string };
// Local times, because the charts bucket by the viewer's own clock.
const trip = (kind: 'left' | 'arrived', cat: string, y: number, m: number, d: number, h: number, min = 0): Trip => ({
  at: new Date(y, m, d, h, min).toISOString(), kind, cat,
});
const MON = [2026, 11, 21]; // Monday 21 Dec 2026
const SUN = [2026, 11, 20];
const SAT = [2026, 11, 26];

test('the heatmap puts Monday in the first row and Sunday in the last, by local hour', () => {
  const grid = heatmap(
    [trip('left', 'Pete', ...(MON as [number, number, number]), 8, 30), trip('left', 'Pete', ...(SUN as [number, number, number]), 23, 59)],
    'left',
  );
  assert.equal(grid[0][8], 1);
  assert.equal(grid[6][23], 1);
  assert.equal(grid.flat().reduce((a, b) => a + b), 2);
});

test('departures and arrivals are counted separately', () => {
  const trips = [trip('left', 'Pete', 2026, 11, 21, 8), trip('arrived', 'Pete', 2026, 11, 21, 17)];
  assert.equal(heatmap(trips, 'left')[0][8], 1);
  assert.equal(heatmap(trips, 'left')[0][17], 0);
  assert.equal(heatmap(trips, 'arrived')[0][17], 1);
});

test('bins: nothing is 0, the busiest cell is always the top bin, and the middle is spread out', () => {
  assert.equal(binOf(0, 10), 0);
  assert.equal(binOf(10, 10), 5);
  assert.equal(binOf(1, 100), 1); // a single trip is still visible, never rounded to "none"
  assert.deepEqual([2, 4, 6, 8, 10].map((n) => binOf(n, 10)), [1, 2, 3, 4, 5]);
  assert.equal(binOf(5, 0), 0);
});

test('maxCell and peakHour find the busiest cell and hour', () => {
  const trips = [
    trip('left', 'Pete', 2026, 11, 21, 8), trip('left', 'Pete', 2026, 11, 22, 8),
    trip('left', 'Pedro', 2026, 11, 23, 8), trip('left', 'Pete', 2026, 11, 21, 16),
  ];
  const grid = heatmap(trips, 'left');
  assert.equal(maxCell(grid), 1);
  assert.deepEqual(peakHour(grid), { hour: 8, count: 3 });
  assert.equal(peakHour(heatmap([], 'left')), null);
});

test('outings pair each departure with the same cat\'s next arrival, across interleaved cats', () => {
  const trips = [
    trip('left', 'Pete', 2026, 11, 21, 8), trip('left', 'Pedro', 2026, 11, 21, 9),
    trip('arrived', 'Pedro', 2026, 11, 21, 10), trip('arrived', 'Pete', 2026, 11, 21, 11, 30),
  ];
  const found = outings(trips).map((o) => [o.cat, o.seconds / 3600]).sort();
  assert.deepEqual(found, [['Pedro', 1], ['Pete', 3.5]]);
});

test('an arrival with no earlier departure, or a cat still outside, makes no outing', () => {
  assert.deepEqual(outings([trip('arrived', 'Pete', 2026, 11, 21, 8)]), []);
  assert.deepEqual(outings([trip('left', 'Pete', 2026, 11, 21, 8)]), []);
});

test('outings are paired in time order even if the data arrives shuffled', () => {
  const trips = [trip('arrived', 'Pete', 2026, 11, 21, 11), trip('left', 'Pete', 2026, 11, 21, 10)];
  assert.equal(outings(trips)[0].seconds, 3600);
});

test('perDay has one entry per local day, ending today, with empty days as zero', () => {
  const now = new Date(2026, 11, 21, 15, 0);
  const days = perDay([trip('left', 'Pete', 2026, 11, 21, 8), trip('left', 'Pete', 2026, 11, 19, 9)], 'left', 4, now);
  assert.deepEqual(days.map((d) => d.count), [0, 1, 0, 1]);
  assert.deepEqual(days.map((d) => d.day.getDate()), [18, 19, 20, 21]);
});

test('perDay crosses a month boundary correctly', () => {
  const days = perDay([], 'left', 3, new Date(2026, 0, 1, 12));
  assert.deepEqual(days.map((d) => [d.day.getMonth(), d.day.getDate()]), [[11, 30], [11, 31], [0, 1]]);
});

test('activeDays does not count days before the first trip, but is at least 1', () => {
  const now = new Date(2026, 11, 21, 15);
  const rangeStart = new Date(2026, 11, 1);
  assert.equal(activeDays(rangeStart, null, now), 21); // 1st to 21st inclusive
  assert.equal(activeDays(rangeStart, new Date(2026, 11, 19, 13), now), 3); // 19, 20, 21
  assert.equal(activeDays(rangeStart, new Date(2026, 11, 21, 9), now), 1);
  assert.equal(activeDays(rangeStart, new Date(2026, 10, 1), now), 21); // first trip before the range
});

test('hour labels', () => {
  assert.equal(formatHour(0), '12 AM');
  assert.equal(formatHour(8), '8 AM');
  assert.equal(formatHour(12), '12 PM');
  assert.equal(formatHour(17), '5 PM');
  assert.equal(hourSpan(8), '8–9 AM');
  assert.equal(hourSpan(11), '11 AM–12 PM');
  assert.equal(hourSpan(23), '11 PM–12 AM');
});

test('averages read cleanly', () => {
  assert.equal(oneDecimal(2), '2');
  assert.equal(oneDecimal(2.04), '2');
  assert.equal(oneDecimal(2.46), '2.5');
  assert.equal(oneDecimal(0.333), '0.3');
});

// Saturday exists so the weekday table above is checked against a second known date.
test('a Saturday lands in row 5', () => {
  assert.equal(heatmap([trip('left', 'Pete', ...(SAT as [number, number, number]), 10)], 'left')[5][10], 1);
});
