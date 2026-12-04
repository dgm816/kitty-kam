/** iPhone, iPod and iPad, including iPadOS, which pretends to be a Mac. */
export function isIos(userAgent: string, platform: string, touchPoints: number): boolean {
  return /iPad|iPhone|iPod/.test(userAgent) || (platform === 'MacIntel' && touchPoints > 1);
}

export type InstallHelp =
  | 'installed' // already running as an installed app
  | 'unavailable' // not a secure (https) page, so the browser won't install it
  | 'prompt' // the browser can show its own install dialog
  | 'ios' // iPhone: only Share > Add to Home Screen
  | 'manual'; // some other browser: point at its menu

/** What we can offer on this device for putting Kitty Kam on the home screen. */
export function installHelp(env: {
  standalone: boolean;
  secure: boolean;
  ios: boolean;
  hasPrompt: boolean;
}): InstallHelp {
  if (env.standalone) return 'installed';
  if (!env.secure) return 'unavailable';
  if (env.hasPrompt) return 'prompt';
  return env.ios ? 'ios' : 'manual';
}

/** Whether to nudge the viewer to install: only where we can actually say how, and only on a touch device. */
export function shouldNudge(help: InstallHelp, touch: boolean): boolean {
  return touch && (help === 'prompt' || help === 'ios');
}
