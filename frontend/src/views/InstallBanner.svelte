<script lang="ts">
  import { install } from '../lib/install.svelte';

  const help = $derived(install.help);
</script>

{#if install.nudge}
  <div class="banner" role="region" aria-label="Install the app">
    <span class="paw" aria-hidden="true">🐾</span>
    <p>
      {#if help === 'prompt'}
        Put Kitty Kam on your home screen so it opens like an app.
      {:else}
        Put Kitty Kam on your home screen: tap <b>Share</b> <span aria-hidden="true">⬆️</span>, then
        <b>Add to Home Screen</b>.
      {/if}
    </p>
    <div class="actions">
      {#if help === 'prompt'}
        <button class="primary" onclick={() => install.install()}>Install</button>
      {/if}
      <button onclick={() => install.dismiss()}>{help === 'prompt' ? 'Not now' : 'Got it'}</button>
    </div>
  </div>
{/if}

<style>
  .banner {
    position: fixed; z-index: 45; left: 12px; right: 12px;
    bottom: calc(var(--nav-h) + 12px + env(safe-area-inset-bottom));
    display: grid; grid-template-columns: auto 1fr; gap: 6px 12px; align-items: center;
    padding: 14px 16px; border-radius: var(--radius);
    background: var(--surface-2); border: 2px solid var(--accent);
    box-shadow: 0 8px 40px rgb(0 0 0 / 0.5);
  }
  .paw { font-size: 1.8rem; grid-row: span 2; }
  p { margin: 0; font-size: 0.95rem; line-height: 1.35; }
  .actions { grid-column: 2; display: flex; gap: 10px; justify-content: flex-end; }
  button {
    min-height: 44px; padding: 0 20px; border: 0; border-radius: 999px; cursor: pointer;
    background: var(--surface); color: var(--text); font: inherit; font-weight: 600;
  }
  button.primary { background: var(--accent); color: #000; font-weight: 700; }

  /* Wide screens have no bottom bar. */
  @media (min-width: 721px) and (orientation: landscape) {
    .banner { left: auto; right: 24px; bottom: 24px; width: min(420px, calc(100% - 48px)); }
  }
</style>
