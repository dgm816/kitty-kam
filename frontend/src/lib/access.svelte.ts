import type { Me } from './api';

/** What this device is allowed to do. A view-only guest sees the app without its buttons. */
class Access {
  readonly = $state(false);
  expiresAt = $state<string | null>(null);

  set(me: Me | null): void {
    this.readonly = !!me?.readonly;
    this.expiresAt = me?.expires_at ?? null;
  }
}

export const access = new Access();
