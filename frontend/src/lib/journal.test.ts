import assert from 'node:assert/strict';
import { test } from 'node:test';
import { QUICK, dayRange, dayTitle, describeEntry, duration } from './journal.ts';

test('automatic entries read like a sentence about the cat', () => {
  assert.deepEqual(describeEntry({ kind: 'arrived', cat: 'Pete', source: 'auto' }), {
    icon: '🏠',
    text: 'Pete is back',
  });
  assert.equal(describeEntry({ kind: 'left', cat: 'Pedro', source: 'auto' }).text, 'Pedro wandered off');
});

test('tapped entries use the button wording, with the cat if one was given', () => {
  assert.equal(describeEntry({ kind: 'fed', cat: null, source: 'manual' }).text, 'Fed them');
  assert.equal(describeEntry({ kind: 'treats', cat: 'Pete', source: 'manual' }).text, 'Treats (Pete)');
  assert.equal(describeEntry({ kind: 'mystery', cat: null, source: 'manual' }).icon, '📝');
});

test('every quick button has an icon, a label and a unique kind', () => {
  assert.equal(new Set(QUICK.map((q) => q.kind)).size, QUICK.length);
  for (const q of QUICK) assert.ok(q.icon && q.label);
});

test('a day runs from local midnight to the next local midnight', () => {
  const now = new Date(2026, 11, 20, 15, 30);
  const { start, end } = dayRange(0, now);
  assert.deepEqual([start.getDate(), start.getHours(), start.getMinutes()], [20, 0, 0]);
  assert.deepEqual([end.getDate(), end.getHours()], [21, 0]);
  assert.equal(dayRange(1, now).end.getTime(), start.getTime()); // days tile with no gap
});

test('going back across a month boundary works', () => {
  const now = new Date(2026, 0, 2, 9, 0); // Jan 2
  assert.deepEqual([dayRange(2, now).start.getMonth(), dayRange(2, now).start.getDate()], [11, 31]);
});

test('day titles', () => {
  const now = new Date(2026, 11, 20, 15, 30);
  assert.equal(dayTitle(0, now), 'Today');
  assert.equal(dayTitle(1, now), 'Yesterday');
  assert.match(dayTitle(3, now), /17/);
});

test('durations are friendly', () => {
  assert.equal(duration(20), 'under a minute');
  assert.equal(duration(45 * 60), '45 min');
  assert.equal(duration(2 * 3600), '2 h');
  assert.equal(duration(2 * 3600 + 10 * 60), '2 h 10 min');
  assert.equal(duration(23 * 3600 + 59 * 60), '23 h 59 min');
  assert.equal(duration(26 * 3600), '1 d 2 h'); // long absences read in days
  assert.equal(duration(2 * 86400), '2 d');
  assert.equal(duration(66 * 3600), '2 d 18 h');
});
