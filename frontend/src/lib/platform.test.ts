import assert from 'node:assert/strict';
import { test } from 'node:test';
import { installHelp, isIos, shouldNudge } from './platform.ts';

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15';
const ANDROID = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/124 Mobile Safari/537.36';
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15';

test('iPhones and iPads are recognised, including an iPad posing as a Mac', () => {
  assert.equal(isIos(IPHONE, 'iPhone', 5), true);
  assert.equal(isIos(MAC, 'MacIntel', 5), true); // iPadOS: a "Mac" with a touch screen
  assert.equal(isIos(MAC, 'MacIntel', 0), false); // a real Mac
  assert.equal(isIos(ANDROID, 'Linux armv81', 5), false);
});

test('an installed app has nothing left to install', () => {
  assert.equal(installHelp({ standalone: true, secure: true, ios: true, hasPrompt: false }), 'installed');
});

test('without https nothing can be installed, so we say nothing rather than mislead', () => {
  assert.equal(installHelp({ standalone: false, secure: false, ios: false, hasPrompt: true }), 'unavailable');
});

test('a browser that offers its own install dialog gets our button', () => {
  assert.equal(installHelp({ standalone: false, secure: true, ios: false, hasPrompt: true }), 'prompt');
});

test('iPhone has no install dialog, so it gets the Share instructions', () => {
  assert.equal(installHelp({ standalone: false, secure: true, ios: true, hasPrompt: false }), 'ios');
});

test('anything else is pointed at the browser menu', () => {
  assert.equal(installHelp({ standalone: false, secure: true, ios: false, hasPrompt: false }), 'manual');
});

test('we only nudge touch devices where we can say exactly how to install', () => {
  assert.equal(shouldNudge('prompt', true), true);
  assert.equal(shouldNudge('ios', true), true);
  assert.equal(shouldNudge('prompt', false), false); // a desktop: no banner, Settings still has it
  assert.equal(shouldNudge('manual', true), false);
  assert.equal(shouldNudge('installed', true), false);
  assert.equal(shouldNudge('unavailable', true), false);
});
