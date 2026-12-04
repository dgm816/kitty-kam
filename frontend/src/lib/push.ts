export interface PushPrefs {
  back: boolean;
  left: boolean;
  away_hours: number | null;
  cats: string[] | null; // null means every cat
}

/** The away-alert choices offered, in hours. */
export const AWAY_CHOICES = [2, 4, 8, 12, 24] as const;

/** The browser wants the server's key as bytes; the server sends it as URL-safe base64. */
export function urlBase64ToUint8Array(base64: string): Uint8Array<ArrayBuffer> {
  const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4);
  const raw = atob(padded.replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

/** The reverse: bytes to URL-safe base64 without padding, the form the server advertises. */
export function bytesToUrlBase64(bytes: ArrayBuffer | ArrayBufferView): string {
  const view = bytes instanceof ArrayBuffer ? new Uint8Array(bytes) : new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  return btoa(String.fromCharCode(...view)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

/**
 * Was this subscription made with the key the server uses now? A push service only accepts messages
 * signed with the key a subscription was created with, so a subscription from before the server's key
 * changed (a wiped data folder, say) looks fine but can never be delivered to.
 */
export function usesServerKey(subscriptionKey: ArrayBuffer | null | undefined, serverKey: string): boolean {
  if (!subscriptionKey) return false;
  return bytesToUrlBase64(subscriptionKey) === serverKey.replace(/=+$/, '');
}

export type PushSupport =
  | 'ready' // notifications can be turned on here
  | 'insecure' // not an https page: the browser won't allow push at all
  | 'install-first' // an iPhone browser tab: push only works from the Home Screen app
  | 'unsupported' // this browser has no push
  | 'blocked'; // the person said "don't allow"

/** Can this device get push notifications, and if not, what should we tell them? */
export function pushSupport(env: {
  secure: boolean;
  hasApis: boolean;
  ios: boolean;
  standalone: boolean;
  permission: NotificationPermission | 'unsupported';
}): PushSupport {
  if (!env.secure) return 'insecure';
  if (env.ios && !env.standalone) return 'install-first';
  if (!env.hasApis) return 'unsupported';
  if (env.permission === 'denied') return 'blocked';
  return 'ready';
}

/** Which cats a phone follows: every cat unless it chose some. */
export function followedCats(prefs: PushPrefs, all: string[]): string[] {
  return prefs.cats ?? all;
}

/** Turn a set of chosen cats back into preferences; choosing every cat means "all" (null). */
export function catsPref(chosen: string[], all: string[]): string[] | null {
  return all.every((c) => chosen.includes(c)) ? null : all.filter((c) => chosen.includes(c));
}

/** Give a promise a deadline, so a push service that never answers becomes an error rather than a hang. */
export function withTimeout<T>(promise: Promise<T>, ms: number, message: string): Promise<T> {
  let timer: ReturnType<typeof setTimeout>;
  const deadline = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error(message)), ms);
  });
  return Promise.race([promise, deadline]).finally(() => clearTimeout(timer));
}
