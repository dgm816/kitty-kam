export interface Health {
  status: string;
  mock: boolean;
  version: string;
}

export async function getHealth(): Promise<Health> {
  const res = await fetch('/api/health');
  if (!res.ok) throw new Error(`health check failed: ${res.status}`);
  return res.json();
}

export type CatState = 'inside' | 'outside' | 'unknown';

export interface Presence {
  cat: string;
  state: CatState;
  confidence: number;
  last_seen: string | null;
  last_seen_where: 'inside' | 'outside' | null;
}

export async function getPresence(): Promise<Presence[]> {
  const res = await fetch('/api/presence');
  if (!res.ok) throw new Error(`presence failed: ${res.status}`);
  return res.json();
}
