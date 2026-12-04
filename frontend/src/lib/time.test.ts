import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ago, timeLeft } from './time.ts';

const now = new Date('2026-12-20T15:00:00Z');
const before = (seconds: number) => new Date(now.getTime() - seconds * 1000).toISOString();

test('friendly relative times', () => {
  assert.equal(ago(before(10), now), 'just now');
  assert.equal(ago(before(60), now), 'a minute ago');
  assert.equal(ago(before(25 * 60), now), '25 minutes ago');
  assert.equal(ago(before(3600), now), 'an hour ago');
  assert.equal(ago(before(5 * 3600), now), '5 hours ago');
  assert.equal(ago(before(26 * 3600), now), 'yesterday');
  assert.equal(ago(before(3 * 86400), now), '3 days ago');
});

test('a timestamp slightly in the future (clock drift) reads as just now', () => {
  assert.equal(ago(before(-5), now), 'just now');
});

test('how long a guest has left', () => {
  const after = (seconds: number) => new Date(now.getTime() + seconds * 1000).toISOString();
  assert.equal(timeLeft(after(20), now), '1 minute');
  assert.equal(timeLeft(after(45 * 60), now), '45 minutes');
  assert.equal(timeLeft(after(3 * 3600), now), '3 hours');
  assert.equal(timeLeft(after(3 * 86400), now), '3 days');
  assert.equal(timeLeft(after(-100), now), '1 minute'); // never negative
});
