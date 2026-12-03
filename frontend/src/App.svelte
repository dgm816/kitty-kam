<script lang="ts">
  import { views, type ViewId } from './lib/nav';
  import { getHealth } from './lib/api';
  import { watchForNewVersion } from './lib/version';
  import Live from './views/Live.svelte';
  import Placeholder from './views/Placeholder.svelte';

  let current: ViewId = $state('home');
  let mock = $state(false);
  let version = $state('');

  getHealth()
    .then((h) => {
      mock = h.mock;
      version = h.version;
    })
    .catch(() => {});
  watchForNewVersion();
</script>

<div class="shell">
  <nav aria-label="Main">
    {#each views as v (v.id)}
      <button class:active={current === v.id} onclick={() => (current = v.id)}>
        <span class="icon">{v.icon}</span>
        <span class="text">{v.label}</span>
      </button>
    {/each}
    {#if version}<div class="version">v{version}</div>{/if}
  </nav>

  <main>
    {#if current === 'home'}
      <Live />
    {:else if current === 'who'}
      <Placeholder title="Who's Home" note="Pete and Pedro status goes here." />
    {:else if current === 'journal'}
      <Placeholder title="Journal" note="Today's cat journal goes here." />
    {:else}
      <Placeholder title="Stats" note="Arrival heatmap and counts go here." />
    {/if}
    {#if mock}<div class="mock">mock data</div>{/if}
  </main>
</div>

<style>
  .shell {
    display: grid;
    grid-template-columns: var(--nav-w) 1fr;
    height: 100%;
    padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left);
  }
  nav {
    display: flex; flex-direction: column; gap: 12px;
    padding: 12px; background: var(--surface);
  }
  nav button {
    flex: 1; min-height: 64px;
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px;
    border: 0; border-radius: var(--radius);
    background: transparent; color: var(--muted); cursor: pointer;
  }
  nav button.active { background: var(--surface-2); color: var(--accent); }
  .version { text-align: center; font-size: 0.65rem; color: var(--muted); opacity: 0.6; }
  .icon { font-size: 2rem; line-height: 1; }
  .text { font-size: 0.8rem; font-weight: 600; text-align: center; }
  main { position: relative; padding: 16px; min-width: 0; min-height: 0; }
  .mock {
    position: absolute; top: 24px; right: 24px;
    padding: 4px 10px; border-radius: 999px;
    background: var(--accent); color: #000; font-size: 0.75rem; font-weight: 700;
  }

  /* Phone portrait: nav moves to the bottom. */
  @media (max-width: 720px), (orientation: portrait) {
    .shell { grid-template-columns: 1fr; grid-template-rows: 1fr var(--nav-h); }
    nav { grid-row: 2; flex-direction: row; padding: 6px 8px; gap: 6px; }
    nav button { flex-direction: column; min-height: 0; }
    .icon { font-size: 1.5rem; }
    .text { font-size: 0.7rem; }
    main { grid-row: 1; padding: 12px; }
  }
</style>
