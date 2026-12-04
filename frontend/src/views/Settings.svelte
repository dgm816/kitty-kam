<script lang="ts">
  import { onMount } from 'svelte';
  import { access } from '../lib/access.svelte';
  import type { Me } from '../lib/api';
  import { install } from '../lib/install.svelte';
  import { AWAY_CHOICES, catsPref, followedCats } from '../lib/push';
  import { push } from '../lib/push.svelte';
  import { sound } from '../lib/sound.svelte';
  import { timeLeft } from '../lib/time';
  import Switch from './Switch.svelte';

  let { me, version }: { me: Me | null; version: string } = $props();

  const help = $derived(install.help);
  const followed = $derived(followedCats(push.prefs, push.cats));

  onMount(() => void push.refresh());

  function toggleCat(cat: string) {
    const now = followed.includes(cat) ? followed.filter((c) => c !== cat) : [...followed, cat];
    if (now.length > 0) void push.save({ cats: catsPref(now, push.cats) }); // follow at least one
  }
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
      <Switch on={sound.enabled} label="Chime when a cat comes back" onchange={(on) => sound.set(on)} />
    </div>
    <button onclick={() => { sound.unlock(); void sound.chime(true); }}>Play a test</button>
  </div>

  <!-- Plain-http addresses (like the kiosk's) can't do push at all, so the card isn't shown there. -->
  {#if push.support !== 'insecure' && !access.readonly}
    <div class="card">
      <h2>Notifications</h2>
      {#if push.support === 'install-first'}
        <p>On an iPhone, notifications only work from the home screen app. Add Kitty Kam to your home
          screen first (see above), open it from there, and come back to this page.</p>
      {:else if push.support === 'unsupported'}
        <p>This browser can't show notifications. Chrome on Android works, as does the home screen app on an iPhone.</p>
      {:else if push.support === 'blocked'}
        <p>Notifications are blocked for Kitty Kam on this device. Allow them in your phone's settings
          for this app or site, then reopen this page.</p>
      {:else}
        <div class="row">
          <div>
            <strong>Notifications on this device</strong>
            <p class="hint">Each phone chooses its own.</p>
          </div>
          <Switch
            on={push.subscribed} label="Notifications on this device" disabled={push.busy || push.loading}
            onchange={(on) => (on ? push.enable() : push.disable())}
          />
        </div>

        {#if push.subscribed}
          <div class="row">
            <strong>A cat comes back</strong>
            <Switch on={push.prefs.back} label="Tell me when a cat comes back" onchange={(on) => push.save({ back: on })} />
          </div>
          <div class="row">
            <strong>A cat wanders off</strong>
            <Switch on={push.prefs.left} label="Tell me when a cat wanders off" onchange={(on) => push.save({ left: on })} />
          </div>
          <div class="row">
            <strong>A cat has been away a long time</strong>
            <Switch
              on={push.prefs.away_hours !== null} label="Tell me when a cat has been away a long time"
              onchange={(on) => push.save({ away_hours: on ? 8 : null })}
            />
          </div>
          {#if push.prefs.away_hours !== null}
            <label class="row indent">
              <span>Tell me after</span>
              <select value={push.prefs.away_hours} onchange={(e) => push.save({ away_hours: Number(e.currentTarget.value) })}>
                {#each AWAY_CHOICES as hours (hours)}
                  <option value={hours}>{hours} hours away</option>
                {/each}
              </select>
            </label>
          {/if}

          {#if push.cats.length > 1}
            <div class="cats" role="group" aria-label="Which cats">
              <span class="hint">About:</span>
              {#each push.cats as cat (cat)}
                <button class="chip" class:on={followed.includes(cat)} aria-pressed={followed.includes(cat)} onclick={() => toggleCat(cat)}>{cat}</button>
              {/each}
            </div>
          {/if}

          <button disabled={push.busy} onclick={() => push.test()}>Send a test notification</button>
        {/if}
      {/if}
      {#if push.message}<p class="hint" role="status">{push.message}</p>{/if}
    </div>
  {/if}

  <div class="card">
    <h2>Account</h2>
    {#if access.readonly}
      <p>
        You're a guest with view-only access{access.expiresAt
          ? `, which ends in ${timeLeft(access.expiresAt, new Date())}`
          : ''}.
      </p>
    {:else if me?.via === 'session'}
      <p>Signed in on this device.</p>
    {:else if me?.via === 'lan'}
      <p>You're on the home network, so no sign-in is needed.</p>
    {:else}
      <p>Sign-in is turned off.</p>
    {/if}
    {#if me?.client_ip}
      <p class="hint">
        Connected from {me.client_ip}, {me.proxied ? 'through the proxy' : 'directly'}.
      </p>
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
  button:disabled { opacity: 0.5; cursor: default; }
  .indent { padding-left: 12px; color: var(--muted); }
  select {
    min-height: 48px; padding: 0 14px; border: 2px solid var(--surface-2); border-radius: 14px;
    background: var(--bg); color: var(--text); font: inherit;
  }
  .cats { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
  .chip { min-height: 44px; padding: 0 18px; box-shadow: inset 0 0 0 2px var(--surface-2); background: var(--bg); color: var(--muted); }
  .chip.on { color: var(--text); box-shadow: inset 0 0 0 2px var(--accent); }

</style>
