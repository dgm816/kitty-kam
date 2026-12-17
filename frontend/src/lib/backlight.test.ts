import assert from 'node:assert/strict';
import { test } from 'node:test';
import { DIM_DAY, DIM_NIGHT, backlightEnabled, backlightLevel } from './backlight.ts';

test('only the kiosk, opened with ?backlight, talks to the helper', () => {
  assert.equal(backlightEnabled('?backlight=1'), true);
  assert.equal(backlightEnabled('?idle=10&backlight'), true);
  assert.equal(backlightEnabled(''), false);
  assert.equal(backlightEnabled('?idle=10'), false);
});

test('awake is full brightness, day or night', () => {
  assert.equal(backlightLevel(false, false), 1);
  assert.equal(backlightLevel(false, true), 1);
});

test('dimmed is 25% by day and the lowest setting at night', () => {
  assert.equal(backlightLevel(true, false), DIM_DAY);
  assert.equal(DIM_DAY, 0.25);
  assert.equal(backlightLevel(true, true), DIM_NIGHT);
  assert.equal(DIM_NIGHT, 0);
});
