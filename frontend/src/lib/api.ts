export interface Health {
  status: string;
  mock: boolean;
  version: string;
}

export type CatState = 'inside' | 'outside' | 'unknown';

export interface Presence {
  cat: string;
  state: CatState;
  confidence: number;
  last_seen: string | null;
  last_seen_where: 'inside' | 'outside' | null;
}

export interface Me {
  required: boolean;
  authenticated: boolean;
  via: 'open' | 'lan' | 'session' | null;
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

export async function logout(): Promise<void> {
  await fetch('/api/logout', { method: 'POST' });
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
  cats: Record<string, { left: number; arrived: number; out_seconds: number }>;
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

export interface TripsData {
  trips: Trip[];
  first_at: string | null;
}

export async function getTrips(start: Date, end: Date): Promise<TripsData> {
  const query = new URLSearchParams({ start: start.toISOString(), end: end.toISOString() });
  const res = await api(`/api/trips?${query}`);
  if (!res.ok) throw new Error(`trips failed: ${res.status}`);
  return res.json();
}
