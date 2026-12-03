import assert from 'node:assert/strict';
import { test } from 'node:test';
import { isNight } from './night.ts';

const at = (h: number, m = 0) => new Date(2026, 11, 20, h, m);

test('a night that wraps past midnight covers late evening and early morning', () => {
  for (const [h, m] of [[21, 0], [23, 59], [0, 0], [3, 30], [6, 59]]) {
    assert.equal(isNight(at(h, m), '21:00', '07:00'), true, `${h}:${m}`);
  }
});

test('daytime is not night, and the end time itself is already day', () => {
  for (const [h, m] of [[7, 0], [12, 0], [20, 59]]) {
    assert.equal(isNight(at(h, m), '21:00', '07:00'), false, `${h}:${m}`);
  }
});

test('a range inside one day works too', () => {
  assert.equal(isNight(at(13), '12:00', '14:00'), true);
  assert.equal(isNight(at(14), '12:00', '14:00'), false);
  assert.equal(isNight(at(11, 59), '12:00', '14:00'), false);
});

test('equal start and end means there is no night', () => {
  assert.equal(isNight(at(3), '07:00', '07:00'), false);
});
