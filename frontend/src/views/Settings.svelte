<script lang="ts">
  import type { Me } from '../lib/api';
  import { install } from '../lib/install.svelte';
  import { sound } from '../lib/sound.svelte';

  let { me, version, onsignout }: { me: Me | null; version: string; onsignout: () => void } = $props();

  const help = $derived(install.help);
</script>

<section class="settings">
  <h1>Settings</h1>

  <!-- Hidden on plain-http addresses (like the kiosk's), where installing isn't possible anyway. -->
  {#if help !== 'unavailable'}
    <div class="card">
      <h2>Home screen app</h2>
      {#if help === 'installed'}
        <p>✓ Kitty Kam is installed on this device.</p>
      {:else if help === 'prompt'}
        <p>Put Kitty Kam on your home screen so it opens like an app.</p>
        <button class="primary" onclick={() => install.install()}>Install Kitty Kam</button>
      {:else if help === 'ios'}
        <p>On an iPhone or iPad, using Safari:</p>
        <ol>
          <li>Tap the <b>Share</b> button <span aria-hidden="true">⬆️</span> at the bottom of the screen.</li>
          <li>Scroll down and tap <b>Add to Home Screen</b>.</li>
          <li>Tap <b>Add</b>. Kitty Kam appears on your home screen.</li>
        </ol>
      {:else}
        <p>Open your browser's menu and choose <b>Install app</b> or <b>Add to Home screen</b>.</p>
      {/if}
    </div>
  {/if}

  <div class="card">
    <h2>Sound</h2>
    <div class="row">
      <div>
        <strong>Chime when a cat comes back</strong>
        <p class="hint">Plays on this device, while Kitty Kam is open.</p>
      </div>
      <button
        class="switch" class:on={sound.enabled} role="switch" aria-checked={sound.enabled}
        aria-label="Chime when a cat comes back" onclick={() => sound.set(!sound.enabled)}
      ><span></span></button>
    </div>
    <button onclick={() => { sound.unlock(); void sound.chime(true); }}>Play a test</button>
  </div>

  <div class="card">
    <h2>Account</h2>
    {#if me?.via === 'session'}
      <p>Signed in on this device.</p>
      <button onclick={onsignout}>Sign out</button>
    {:else if me?.via === 'lan'}
      <p>You're on the home network, so no sign-in is needed.</p>
    {:else}
      <p>Sign-in is turned off.</p>
    {/if}
    <p class="hint">Version {version || 'dev'}</p>
  </div>
</section>

<style>
  .settings { height: 100%; overflow-y: auto; display: flex; flex-direction: column; gap: 14px; padding-bottom: 12px; }
  h1 { margin: 0; font-size: clamp(1.4rem, 4vmin, 2rem); }
  .card { display: flex; flex-direction: column; gap: 12px; align-items: flex-start; padding: 18px; border-radius: var(--radius); background: var(--surface); }
  h2 { margin: 0; font-size: 1.15rem; }
  p { margin: 0; }
  ol { margin: 0; padding-left: 1.3em; display: grid; gap: 8px; line-height: 1.4; }
  .hint { color: var(--muted); font-size: 0.9rem; }
  .row { display: flex; align-items: center; justify-content: space-between; gap: 16px; width: 100%; }

  button {
    min-height: 48px; padding: 0 22px; border: 0; border-radius: 999px; cursor: pointer;
    background: var(--surface-2); color: var(--text); font: inherit; font-weight: 600;
  }
  button.primary { background: var(--accent); color: #000; font-weight: 700; }

  .switch { position: relative; flex: none; width: 64px; min-height: 36px; height: 36px; padding: 0; background: var(--surface-2); box-shadow: inset 0 0 0 2px var(--muted); }
  .switch span { position: absolute; top: 4px; left: 4px; width: 28px; height: 28px; border-radius: 50%; background: var(--muted); transition: transform 0.15s, background 0.15s; }
  .switch.on { background: color-mix(in srgb, var(--home) 35%, var(--surface-2)); box-shadow: inset 0 0 0 2px var(--home); }
  .switch.on span { transform: translateX(28px); background: var(--home); }
</style>
