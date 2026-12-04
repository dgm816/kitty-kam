import type { PushPrefs } from './push';

export interface Health {
  status: string;
  mock: boolean;
  version: string;
}

/** here: in view now. out_of_view: not in view, but seen within the gap, so it still counts as here. */
export type CatState = 'here' | 'out_of_view' | 'away' | 'unknown';

export interface Presence {
  cat: string;
  state: CatState;
  since: string | null;
  last_seen: string | null;
  last_seen_where: 'inside' | 'outside' | null;
}

export interface Me {
  required: boolean;
  authenticated: boolean;
  via: 'open' | 'lan' | 'session' | null;
  /** A view-only guest: can look, can't change anything. */
  readonly: boolean;
  /** The address the server sees (behind the proxy, the one the proxy saw), and whether it came via a proxy. */
  client_ip: string | null;
  proxied: boolean;
  /** When a guest's access ends (it is never extended); null for everyone else. */
  expires_at: string | null;
}

// Called when the server says we need to log in (e.g. the session expired).
let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(handler: () => void): void {
  onUnauthorized = handler;
}

async function api(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(path, init);
  if (res.status === 401 && path !== '/api/login') onUnauthorized();
  return res;
}

export async function getHealth(): Promise<Health> {
  const res = await fetch('/api/health'); // open to everyone; the version check relies on it
  if (!res.ok) throw new Error(`health check failed: ${res.status}`);
  return res.json();
}

export async function getMe(): Promise<Me> {
  const res = await fetch('/api/me');
  if (!res.ok) throw new Error(`me failed: ${res.status}`);
  return res.json();
}

/** Returns an error message to show, or null on success. */
export async function login(user: string, password: string): Promise<string | null> {
  const res = await api('/api/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ user, password }),
  });
  if (res.ok) return null;
  const body = await res.json().catch(() => ({}));
  return body.detail ?? 'Could not log in.';
}

/** Trade a one-time link (or QR code) for a signed-in session. Returns an error message, or null. */
export async function join(token: string): Promise<string | null> {
  const res = await api('/api/join', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token }),
  });
  if (res.ok) return null;
  const body = await res.json().catch(() => ({}));
  return body.detail ?? 'This link has expired or was already used.';
}

export async function getPresence(): Promise<Presence[]> {
  const res = await api('/api/presence');
  if (!res.ok) throw new Error(`presence failed: ${res.status}`);
  return res.json();
}

export interface Settings {
  idle_seconds: number;
  dim_level: number;
  night: { start: string; end: string; dim_level: number };
}

export async function getSettings(): Promise<Settings> {
  const res = await api('/api/settings');
  if (!res.ok) throw new Error(`settings failed: ${res.status}`);
  return res.json();
}

export interface JournalEntry {
  id: number;
  at: string;
  kind: string;
  cat: string | null;
  source: 'auto' | 'manual';
}

export interface JournalSummary {
  cats: Record<string, { left: number; arrived: number; home_seconds: number; away_seconds: number }>;
  manual: Record<string, number>;
}

export interface JournalData {
  entries: JournalEntry[];
  summary: JournalSummary;
}

export async function getJournal(start: Date, end: Date): Promise<JournalData> {
  const query = new URLSearchParams({ start: start.toISOString(), end: end.toISOString() });
  const res = await api(`/api/journal?${query}`);
  if (!res.ok) throw new Error(`journal failed: ${res.status}`);
  return res.json();
}

export async function addJournalEntry(kind: string): Promise<JournalEntry> {
  const res = await api('/api/journal', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ kind }),
  });
  if (!res.ok) throw new Error(`add failed: ${res.status}`);
  return res.json();
}

export async function deleteJournalEntry(id: number): Promise<void> {
  await api(`/api/journal/${id}`, { method: 'DELETE' });
}

export interface Trip {
  at: string;
  kind: 'left' | 'arrived';
  cat: string;
}

/** One unbroken stretch at home: in view, or out of view for less than the gap. */
export interface Stay {
  cat: string;
  start: string;
  end: string;
  seen_seconds: number;
  ongoing: boolean;
}

export interface TripsData {
  trips: Trip[];
  stays: Stay[];
  known_from: Record<string, string | null>;
}

export async function getTrips(start: Date, end: Date): Promise<TripsData> {
  const query = new URLSearchParams({ start: start.toISOString(), end: end.toISOString() });
  const res = await api(`/api/trips?${query}`);
  if (!res.ok) throw new Error(`trips failed: ${res.status}`);
  return res.json();
}

export interface PushConfig {
  public_key: string;
  cats: string[];
  defaults: PushPrefs;
}

export async function getPushConfig(): Promise<PushConfig> {
  const res = await api('/api/push/config');
  if (!res.ok) throw new Error(`push config failed: ${res.status}`);
  return res.json();
}

export async function getPushSubscription(
  endpoint: string,
): Promise<{ subscribed: boolean; prefs: PushPrefs | null }> {
  const res = await api(`/api/push/subscription?${new URLSearchParams({ endpoint })}`);
  if (!res.ok) throw new Error(`push state failed: ${res.status}`);
  return res.json();
}

async function pushCall(method: string, path: string, body: unknown): Promise<Response> {
  return api(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
}

export async function subscribePush(sub: PushSubscriptionJSON, prefs: PushPrefs): Promise<PushPrefs> {
  const res = await pushCall('POST', '/api/push/subscribe', { endpoint: sub.endpoint, keys: sub.keys, prefs });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? `subscribe failed: ${res.status}`);
  return (await res.json()).prefs;
}

export async function setPushPrefs(endpoint: string, prefs: PushPrefs): Promise<PushPrefs> {
  const res = await pushCall('PUT', '/api/push/prefs', { endpoint, prefs });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? `save failed: ${res.status}`);
  return (await res.json()).prefs;
}

export async function unsubscribePush(endpoint: string): Promise<void> {
  await pushCall('POST', '/api/push/unsubscribe', { endpoint });
}

export async function testPush(endpoint: string): Promise<boolean> {
  const res = await pushCall('POST', '/api/push/test', { endpoint });
  return res.ok && (await res.json()).sent === true;
}
