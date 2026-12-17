<script lang="ts">
  import { views, type ViewId } from './lib/nav';
  import { ambient } from './lib/ambient.svelte';
  import { RESEND_MS, backlightEnabled, backlightLevel, sendBacklight } from './lib/backlight';
  import { access } from './lib/access.svelte';
  import { getHealth, getMe, getSettings, join, setUnauthorizedHandler, type Me } from './lib/api';
  import { install } from './lib/install.svelte';
  import { presence } from './lib/presence.svelte';
  import { registerServiceWorker } from './lib/pwa';
  import { sound } from './lib/sound.svelte';
  import { watchForNewVersion } from './lib/version';
  import Ambient from './views/Ambient.svelte';
  import InstallBanner from './views/InstallBanner.svelte';
  import Journal from './views/Journal.svelte';
  import Live from './views/Live.svelte';
  import Login from './views/Login.svelte';
  import Offline from './views/Offline.svelte';
  import Settings from './views/Settings.svelte';
  import WhosHome from './views/WhosHome.svelte';
  import Stats from './views/Stats.svelte';

  const fromHash = (): ViewId => {
    const id = location.hash.slice(1);
    return views.some((v) => v.id === id) ? (id as ViewId) : 'home';
  };
  let current: ViewId = $state(fromHash());

  function go(id: ViewId) {
    current = id;
    history.replaceState(null, '', `#${id}`);
  }
  let mock = $state(false);
  let version = $state('');

  // 'checking' until we know whether a login is needed; the app never flashes behind it.
  let gate: 'checking' | 'login' | 'ok' | 'offline' = $state('checking');
  let me: Me | null = $state(null);
  let notice = $state('');

  async function checkAccess() {
    try {
      me = await getMe();
      access.set(me);
      gate = me.authenticated ? 'ok' : 'login';
    } catch {
      gate = 'offline'; // can't reach the server: say so, and keep trying (see below)
    }
  }
  setUnauthorizedHandler(() => (gate = 'login'));

  // A link or QR code from the admin page looks like /?join=TOKEN. Use it once, then take it out
  // of the address bar so it can't be bookmarked, shared by accident, or fail on a reload.
  async function start() {
    const token = new URLSearchParams(location.search).get('join');
    if (token) {
      history.replaceState(null, '', location.pathname + location.hash);
      try {
        notice = (await join(token)) ?? '';
      } catch {
        notice = 'Could not reach the server. Open the link again.';
      }
    }
    await checkAccess();
  }
  start();

  // While the server is unreachable (it is restarting, or the connection dropped) keep retrying,
  // so the kiosk recovers by itself the moment it is back.
  $effect(() => {
    if (gate !== 'offline') return;
    const retry = setInterval(checkAccess, 5000);
    return () => clearInterval(retry);
  });

  getHealth()
    .then((h) => {
      mock = h.mock;
      version = h.version;
    })
    .catch(() => {});
  watchForNewVersion();
  install.start();
  registerServiceWorker();

  // Testing aids: ?idle=15 dims after 15 seconds; ?demo=1 fakes a cat arriving or leaving
  // (every 30 seconds, or ?demo=10 for every 10) so wake-up and toasts can be seen.
  const params = new URLSearchParams(location.search);
  const idleOverride = params.has('idle') ? Number(params.get('idle')) : undefined;
  const demoEvery = params.has('demo') ? Number(params.get('demo')) || 30 : 0;

  // The kiosk (?backlight=1) also dims the real backlight through its helper on the Pi.
  // Repeating the level every minute tells the helper the page is still alive.
  const backlight = backlightEnabled(location.search);
  $effect(() => {
    if (!backlight) return;
    const level = backlightLevel(ambient.dim, ambient.night);
    sendBacklight(level);
    const resend = setInterval(() => sendBacklight(level), RESEND_MS);
    return () => clearInterval(resend);
  });

  // Everything that runs only while signed in: shared polling and ambient mode.
  $effect(() => {
    if (gate !== 'ok') return;
    presence.start();
    ambient.onDim = () => go('home'); // back to the live view when the screen dims
    getSettings()
      .then((settings) => ambient.start(settings, idleOverride))
      .catch(() => {});

    const stopListening = presence.onChange(({ cat, state }) => {
      ambient.wakeForEvent();
      if (state === 'back') void sound.chime();
      ambient.showToast(state === 'back' ? '🏠' : '🌳', state === 'back' ? `${cat} is back!` : `${cat} wandered off`);
    });

    let demo: ReturnType<typeof setInterval> | undefined;
    if (demoEvery > 0) {
      let comingHome = true;
      demo = setInterval(() => {
        presence.emit({ cat: presence.cats[0]?.cat ?? 'Pete', state: comingHome ? 'back' : 'away' });
        comingHome = !comingHome;
      }, demoEvery * 1000);
    }

    const unlockAudio = () => sound.enabled && sound.unlock();
    window.addEventListener('pointerdown', unlockAudio);

    return () => {
      window.removeEventListener('pointerdown', unlockAudio);
      presence.stop();
      ambient.stop();
      stopListening();
      clearInterval(demo);
    };
  });
</script>

{#if gate === 'offline'}
  <Offline onretry={checkAccess} />
{:else if gate === 'login'}
  <Login onsuccess={checkAccess} {notice} />
{:else if gate === 'ok'}
<Ambient />
<InstallBanner />
<div class="shell">
  <nav aria-label="Main">
    {#each views as v (v.id)}
      <button class:active={current === v.id} onclick={() => go(v.id)}>
        <span class="icon">{v.icon}</span>
        <span class="text">{v.label}</span>
      </button>
    {/each}
    {#if mock}<div class="demo">demo data</div>{/if}
    {#if version}<div class="version">v{version}</div>{/if}
  </nav>

  <main>
    {#if current === 'home'}
      <Live />
    {:else if current === 'who'}
      <WhosHome />
    {:else if current === 'journal'}
      <Journal />
    {:else if current === 'stats'}
      <Stats />
    {:else}
      <Settings {me} {version} />
    {/if}
  </main>
</div>
{/if}

<style>
  .shell {
    display: grid;
    grid-template-columns: var(--nav-w) 1fr;
    height: 100%;
    padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left);
  }
  nav {
    display: flex; flex-direction: column; justify-content: center; gap: 12px;
    padding: 12px; background: var(--surface);
  }
  nav button {
    flex: 0 1 112px; min-height: 64px;
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px;
    border: 0; border-radius: var(--radius);
    background: transparent; color: var(--muted); cursor: pointer;
  }
  nav button.active { background: var(--surface-2); color: var(--accent); }
  .demo {
    margin-top: auto; padding: 3px 8px; border-radius: 999px; text-align: center;
    background: var(--accent); color: #000; font-size: 0.65rem; font-weight: 700;
  }
  .demo + .version { margin-top: 0; }
  .version { margin-top: auto; text-align: center; font-size: 0.65rem; color: var(--muted); opacity: 0.6; }
  .icon { font-size: 2rem; line-height: 1; }
  .text { font-size: 0.8rem; font-weight: 600; text-align: center; }
  main { position: relative; padding: 16px; min-width: 0; min-height: 0; }

  /* Phone portrait: nav moves to the bottom. */
  @media (max-width: 720px), (orientation: portrait) {
    .shell { grid-template-columns: 1fr; grid-template-rows: 1fr var(--nav-h); }
    nav { grid-row: 2; flex-direction: row; padding: 6px 8px; gap: 6px; }
    nav { justify-content: stretch; }
    nav button { flex: 1; flex-direction: column; min-height: 0; }
    .icon { font-size: 1.5rem; }
    .text { font-size: 0.7rem; }
    .version { display: none; }
    main { grid-row: 1; padding: 12px; }
    /* Top-right is where screens put their own controls (e.g. the journal's day arrows). */
    nav { position: relative; }
    .demo { position: absolute; top: -9px; left: 12px; margin: 0; padding: 2px 8px; }
  }
</style>
