import { installHelp, isIos, shouldNudge, type InstallHelp } from './platform';

/** The browser's own "install this app" dialog, which Chrome and friends hand to the page. */
interface InstallPromptEvent extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>;
}

const DISMISSED_KEY = 'kitty-install-nudge-dismissed';

function readDismissed(): boolean {
  try {
    return localStorage.getItem(DISMISSED_KEY) === '1';
  } catch {
    return false; // storage can be blocked (private windows); just nudge again
  }
}

const isStandalone = () =>
  matchMedia('(display-mode: standalone)').matches ||
  (navigator as Navigator & { standalone?: boolean }).standalone === true;

/** Putting Kitty Kam on the home screen: what this device can do, and a one-time nudge. */
class Install {
  #prompt = $state<InstallPromptEvent | null>(null);
  #installedNow = $state(false);
  dismissed = $state(readDismissed());

  get help(): InstallHelp {
    return installHelp({
      standalone: isStandalone() || this.#installedNow,
      secure: window.isSecureContext,
      ios: isIos(navigator.userAgent, navigator.platform, navigator.maxTouchPoints),
      hasPrompt: this.#prompt !== null,
    });
  }

  /** Show the banner? Only on a touch device where we can say exactly how, and only until dismissed. */
  get nudge(): boolean {
    return !this.dismissed && shouldNudge(this.help, matchMedia('(pointer: coarse)').matches);
  }

  start(): void {
    window.addEventListener('beforeinstallprompt', (event) => {
      event.preventDefault(); // keep it for our own button
      this.#prompt = event as InstallPromptEvent;
    });
    window.addEventListener('appinstalled', () => {
      this.#installedNow = true;
      this.#prompt = null;
    });
  }

  async install(): Promise<void> {
    const prompt = this.#prompt;
    if (!prompt) return;
    await prompt.prompt();
    await prompt.userChoice;
    this.#prompt = null; // a prompt can only be used once
  }

  dismiss(): void {
    this.dismissed = true;
    try {
      localStorage.setItem(DISMISSED_KEY, '1');
    } catch {
      /* fine: it will come back next visit */
    }
  }
}

export const install = new Install();
