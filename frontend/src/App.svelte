<script lang="ts">
  import { views, type ViewId } from './lib/nav';
  import { ambient } from './lib/ambient.svelte';
  import { getHealth, getMe, getSettings, logout, setUnauthorizedHandler, type Me } from './lib/api';
  import { presence } from './lib/presence.svelte';
  import { watchForNewVersion } from './lib/version';
  import Ambient from './views/Ambient.svelte';
  import Journal from './views/Journal.svelte';
  import Live from './views/Live.svelte';
  import Login from './views/Login.svelte';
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
  let gate: 'checking' | 'login' | 'ok' = $state('checking');
  let me: Me | null = $state(null);

  async function checkAccess() {
    try {
      me = await getMe();
      gate = me.authenticated ? 'ok' : 'login';
    } catch {
      gate = 'login'; // server unreachable: show the form, which reports errors itself
    }
  }
  setUnauthorizedHandler(() => (gate = 'login'));
  checkAccess();

  async function signOut() {
    await logout();
    await checkAccess();
  }

  getHealth()
    .then((h) => {
      mock = h.mock;
      version = h.version;
    })
    .catch(() => {});
  watchForNewVersion();

  // Testing aids: ?idle=15 dims after 15 seconds; ?demo=1 fakes a cat arriving or leaving
  // (every 30 seconds, or ?demo=10 for every 10) so wake-up and toasts can be seen.
  const params = new URLSearchParams(location.search);
  const idleOverride = params.has('idle') ? Number(params.get('idle')) : undefined;
  const demoEvery = params.has('demo') ? Number(params.get('demo')) || 30 : 0;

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
      ambient.showToast(state === 'inside' ? '🏠' : '🌳', state === 'inside' ? `${cat} is home!` : `${cat} went outside`);
    });

    let demo: ReturnType<typeof setInterval> | undefined;
    if (demoEvery > 0) {
      let comingHome = true;
      demo = setInterval(() => {
        presence.emit({ cat: presence.cats[0]?.cat ?? 'Pete', state: comingHome ? 'inside' : 'outside' });
        comingHome = !comingHome;
      }, demoEvery * 1000);
    }

    return () => {
      presence.stop();
      ambient.stop();
      stopListening();
      clearInterval(demo);
    };
  });
</script>

{#if gate === 'login'}
  <Login onsuccess={checkAccess} />
{:else if gate === 'ok'}
<Ambient />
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
    {:else}
      <Stats />
    {/if}
    {#if me?.via === 'session'}<button class="signout" onclick={signOut}>Log out</button>{/if}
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

  .signout {
    position: absolute; bottom: 12px; right: 16px; z-index: 1;
    padding: 6px 14px; border: 0; border-radius: 999px; cursor: pointer;
    background: rgb(0 0 0 / 0.55); color: var(--muted); font-size: 0.8rem;
  }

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
