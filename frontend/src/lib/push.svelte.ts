import {
  getPushConfig, getPushSubscription, setPushPrefs, subscribePush, testPush, unsubscribePush,
  type PushConfig,
} from './api';
import { isIos } from './platform';
import {
  pushSupport, urlBase64ToUint8Array, usesServerKey, withTimeout, type PushPrefs, type PushSupport,
} from './push';

const standalone = () =>
  matchMedia('(display-mode: standalone)').matches ||
  (navigator as Navigator & { standalone?: boolean }).standalone === true;

/** The service worker, or an error after a while: `ready` alone waits forever if it never registered. */
async function workerReady(seconds = 10): Promise<ServiceWorkerRegistration> {
  return Promise.race([
    navigator.serviceWorker.ready,
    new Promise<never>((_, reject) =>
      setTimeout(() => reject(new Error('the background helper did not start; reload the page')), seconds * 1000),
    ),
  ]);
}

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));

/**
 * Push notifications for this device: whether they can be turned on here, whether they are,
 * and which ones. The subscription itself lives in the browser; the server keeps a copy of it
 * with this device's preferences.
 */
class PushState {
  support = $state<PushSupport>('unsupported');
  subscribed = $state(false);
  prefs = $state<PushPrefs>({ back: true, left: false, away_hours: 8, cats: null });
  cats = $state<string[]>([]);
  busy = $state(false);
  loading = $state(true); // checking this device and fetching the server's key
  message = $state('');

  #config: PushConfig | null = null;
  #endpoint: string | null = null;

  async refresh(): Promise<void> {
    this.loading = true;
    try {
      await this.#refresh();
    } finally {
      this.loading = false;
    }
  }

  async #refresh(): Promise<void> {
    this.message = '';
    this.support = pushSupport({
      secure: window.isSecureContext,
      hasApis: 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window,
      ios: isIos(navigator.userAgent, navigator.platform, navigator.maxTouchPoints),
      standalone: standalone(),
      permission: 'Notification' in window ? Notification.permission : 'unsupported',
    });
    if (this.support !== 'ready' && this.support !== 'blocked') return;
    try {
      this.#config = await getPushConfig();
      this.cats = this.#config.cats;
      this.prefs = this.#config.defaults;
      if (this.support === 'blocked') return;
      const registration = await workerReady();
      const existing = await registration.pushManager.getSubscription();
      this.#endpoint = existing?.endpoint ?? null;
      this.subscribed = false;
      // A subscription from before the server's key changed can never be delivered to: treat it as
      // "off", so turning notifications on replaces it with a working one.
      if (existing && usesServerKey(existing.options.applicationServerKey, this.#config.public_key)) {
        const state = await getPushSubscription(existing.endpoint);
        this.subscribed = state.subscribed;
        if (state.prefs) this.prefs = state.prefs;
      }
    } catch (error) {
      this.message = `Couldn't check notifications: ${messageOf(error)}`;
    }
  }

  /** Turn notifications on. Must be called from a tap: browsers only ask permission then. */
  async enable(): Promise<void> {
    this.busy = true;
    this.message = 'Turning on... the first time can take a few seconds.';
    try {
      if (!this.#config) await this.refresh(); // tapped before we had the server's key: get it first
      if (!this.#config) {
        this.message ||= "Couldn't reach the server to turn on notifications.";
        return;
      }
      const permission = await Notification.requestPermission();
      if (permission !== 'granted') {
        this.support = permission === 'denied' ? 'blocked' : this.support;
        this.message = "Notifications weren't allowed, so nothing was turned on.";
        return;
      }
      const registration = await workerReady();
      const key = urlBase64ToUint8Array(this.#config.public_key);
      let sub = await registration.pushManager.getSubscription();
      if (sub && !usesServerKey(sub.options.applicationServerKey, this.#config.public_key)) {
        await sub.unsubscribe(); // made with a key the server no longer uses: replace it
        sub = null;
      }
      const subscribe = () =>
        withTimeout(
          registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }),
          45_000,
          "The push service didn't answer. Try again in a moment.",
        );
      try {
        sub ??= await subscribe();
      } catch (error) {
        if (messageOf(error).startsWith("The push service didn't")) throw error;
        // An old subscription made with a different server key blocks a new one: replace it.
        await (await registration.pushManager.getSubscription())?.unsubscribe();
        sub = await subscribe();
      }
      this.prefs = await subscribePush(sub.toJSON(), this.prefs);
      this.#endpoint = sub.endpoint;
      this.subscribed = true;
      this.message = '';
    } catch (error) {
      this.message = `Couldn't turn on notifications: ${messageOf(error)}`;
    } finally {
      this.busy = false;
    }
  }

  async disable(): Promise<void> {
    this.busy = true;
    this.message = '';
    try {
      const registration = await workerReady();
      const sub = await registration.pushManager.getSubscription();
      if (sub) {
        await unsubscribePush(sub.endpoint);
        await sub.unsubscribe();
      }
      this.#endpoint = null;
      this.subscribed = false;
    } catch (error) {
      this.message = `Couldn't turn off notifications: ${messageOf(error)}`;
    } finally {
      this.busy = false;
    }
  }

  /** Save a change straight away; the old choice is put back if the server says no. */
  async save(change: Partial<PushPrefs>): Promise<void> {
    if (!this.#endpoint) return;
    const before = this.prefs;
    this.prefs = { ...before, ...change };
    this.message = '';
    try {
      this.prefs = await setPushPrefs(this.#endpoint, this.prefs);
    } catch (error) {
      this.prefs = before;
      this.message = `Couldn't save that: ${messageOf(error)}`;
    }
  }

  async test(): Promise<void> {
    if (!this.#endpoint) return;
    this.busy = true;
    this.message = '';
    try {
      const sent = await testPush(this.#endpoint);
      this.message = sent
        ? 'Sent. It should arrive in a moment.'
        : 'The test could not be delivered. Try turning notifications off and on again.';
    } catch (error) {
      this.message = `Couldn't send a test: ${messageOf(error)}`;
    } finally {
      this.busy = false;
    }
  }
}

export const push = new PushState();
