import assert from 'node:assert/strict';
import { test } from 'node:test';
import { bytesToUrlBase64, catsPref, followedCats, pushSupport, urlBase64ToUint8Array, usesServerKey, withTimeout } from './push.ts';

const base = { secure: true, hasApis: true, ios: false, standalone: false, permission: 'default' as const };

test('the server key is decoded from URL-safe base64, with or without padding', () => {
  // 0xfb 0xff 0xfe is "+//+" in standard base64 and "-__-" in the URL-safe form.
  assert.deepEqual([...urlBase64ToUint8Array('-__-')], [0xfb, 0xff, 0xfe]);
  assert.deepEqual([...urlBase64ToUint8Array('AQID')], [1, 2, 3]);
  assert.deepEqual([...urlBase64ToUint8Array('AQI')], [1, 2]); // padding restored
  assert.equal(urlBase64ToUint8Array('A'.repeat(87)).length, 65); // the length of our real key
});

test('push needs an https page, before anything else', () => {
  assert.equal(pushSupport({ ...base, secure: false }), 'insecure');
  assert.equal(pushSupport({ ...base, secure: false, ios: true }), 'insecure');
});

test('on an iPhone push only works from the installed Home Screen app', () => {
  assert.equal(pushSupport({ ...base, ios: true, standalone: false, hasApis: false }), 'install-first');
  assert.equal(pushSupport({ ...base, ios: true, standalone: true }), 'ready');
});

test('a browser without the push APIs is unsupported', () => {
  assert.equal(pushSupport({ ...base, hasApis: false }), 'unsupported');
});

test('a denied permission is reported as blocked, and a fresh one is ready', () => {
  assert.equal(pushSupport({ ...base, permission: 'denied' }), 'blocked');
  assert.equal(pushSupport({ ...base, permission: 'default' }), 'ready');
  assert.equal(pushSupport({ ...base, permission: 'granted' }), 'ready');
});

test('a phone follows every cat unless it picked some', () => {
  const all = ['Pete', 'Pedro'];
  assert.deepEqual(followedCats({ back: true, left: false, away_hours: 8, cats: null }, all), all);
  assert.deepEqual(followedCats({ back: true, left: false, away_hours: 8, cats: ['Pedro'] }, all), ['Pedro']);
});

test('choosing every cat means "all", and a subset keeps the configured order', () => {
  const all = ['Pete', 'Pedro'];
  assert.equal(catsPref(['Pedro', 'Pete'], all), null);
  assert.deepEqual(catsPref(['Pedro'], all), ['Pedro']);
});

test('keys survive a round trip between the server\'s text form and bytes', () => {
  const serverKey = 'BLw_T7g7EDC2ZHXJf43HqZycZqX7vM_E3qRrwKuhrQpnjIHl-5hGMCQ8wXtq3QeSaJYVa6IHtGBXaN7qUnxA7Ag';
  const bytes = urlBase64ToUint8Array(serverKey);
  assert.equal(bytes.length, 65);
  assert.equal(bytesToUrlBase64(bytes), serverKey);
  assert.equal(bytesToUrlBase64(bytes.buffer), serverKey); // a bare ArrayBuffer, as browsers give it
});

test('a subscription made with an older server key is recognised as stale', () => {
  const current = 'BCIEYKb7oHi6G5ch40oUXp2bG_eahpr_EindRoek5cHtmk1ZRRyCmLi2TV0TfKdZ9ctkQ457NgHuMKqPBIDhdeE';
  const older = 'BLw_T7g7EDC2ZHXJf43HqZycZqX7vM_E3qRrwKuhrQpnjIHl-5hGMCQ8wXtq3QeSaJYVa6IHtGBXaN7qUnxA7Ag';
  assert.equal(usesServerKey(urlBase64ToUint8Array(current).buffer, current), true);
  assert.equal(usesServerKey(urlBase64ToUint8Array(older).buffer, current), false);
  assert.equal(usesServerKey(null, current), false);
  assert.equal(usesServerKey(urlBase64ToUint8Array(current).buffer, current + '=='), true); // padding is irrelevant
});

test('a push service that never answers becomes an error after the deadline', async () => {
  const never = new Promise<string>(() => {});
  await assert.rejects(withTimeout(never, 20, 'no answer'), { message: 'no answer' });
});

test('an answer that arrives in time is passed through, and a failure is not swallowed', async () => {
  assert.equal(await withTimeout(Promise.resolve('ok'), 1000, 'late'), 'ok');
  await assert.rejects(withTimeout(Promise.reject(new Error('boom')), 1000, 'late'), { message: 'boom' });
});
