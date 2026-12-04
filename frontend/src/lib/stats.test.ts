import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  binOf, formatHour, heatmap, homeByDay, hourSpan, maxCell, outings, peakHour, shareHome,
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

const at = (d: number, h: number, m = 0) => new Date(2026, 11, d, h, m);
const stay = (cat: string, from: Date, to: Date) => ({
  cat, start: from.toISOString(), end: to.toISOString(), seen_seconds: 0, ongoing: false,
});

test('a day splits into time with us and away, up to now and from the first sighting', () => {
  const now = at(21, 22); // 10 PM
  const known = { Pete: at(21, 8).toISOString() };
  const [today] = homeByDay([stay('Pete', at(21, 8), at(21, 20))], known, ['Pete'], 1, now);
  assert.equal(today.covered, 14 * 3600); // 8 AM to 10 PM: before 8 AM is unknown
  assert.equal(today.home, 12 * 3600);
  assert.equal(today.away, 2 * 3600);
});

test('days before a cat was first seen are unknown, not away', () => {
  const now = at(21, 12);
  const known = { Pete: at(20, 6).toISOString() };
  const days = homeByDay([], known, ['Pete'], 3, now);
  assert.deepEqual(days.map((d) => d.covered > 0), [false, true, true]);
  assert.deepEqual(days.map((d) => d.day.getDate()), [19, 20, 21]);
  assert.equal(days[0].away, 0); // never counted as away
});

test('a stay that crosses midnight is split between the two days', () => {
  const now = at(21, 12);
  const known = { Pete: at(19, 0).toISOString() };
  const days = homeByDay([stay('Pete', at(20, 22), at(21, 6))], known, ['Pete'], 2, now);
  assert.equal(days[0].home, 2 * 3600); // 10 PM to midnight on the 20th
  assert.equal(days[1].home, 6 * 3600); // midnight to 6 AM on the 21st
});

test('several cats are averaged per cat, ignoring cats we know nothing about yet', () => {
  const now = at(21, 12);
  const known = { Pete: at(21, 0).toISOString(), Pedro: at(21, 0).toISOString(), Ghost: null };
  const stays = [stay('Pete', at(21, 0), at(21, 12)), stay('Pedro', at(21, 0), at(21, 6))];
  const [today] = homeByDay(stays, known, ['Pete', 'Pedro', 'Ghost'], 1, now);
  assert.equal(today.home, 9 * 3600); // (12 h + 6 h) / 2
  assert.equal(today.away, 3 * 3600); // (0 + 6 h) / 2
  assert.equal(today.covered, 12 * 3600);
});

test('time that has not happened yet is not counted', () => {
  const now = at(21, 6);
  const known = { Pete: at(21, 0).toISOString() };
  const [today] = homeByDay([stay('Pete', at(21, 0), at(21, 6))], known, ['Pete'], 1, now);
  assert.equal(today.covered, 6 * 3600);
  assert.equal(today.home, 6 * 3600);
});

test('the share of time with us is null with no data, and a clamped ratio otherwise', () => {
  assert.equal(shareHome(homeByDay([], {}, ['Pete'], 3, at(21, 12))), null);
  const now = at(21, 12);
  const known = { Pete: at(21, 0).toISOString() };
  assert.equal(shareHome(homeByDay([stay('Pete', at(21, 0), at(21, 9))], known, ['Pete'], 1, now)), 0.75);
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

// Saturday exists so the weekday table above is checked against a second known date.
test('a Saturday lands in row 5', () => {
  assert.equal(heatmap([trip('left', 'Pete', ...(SAT as [number, number, number]), 10)], 'left')[5][10], 1);
});
