<script lang="ts">
  import { getPresence, type Presence } from '../lib/api';
  import { describe } from '../lib/describe';

  const POLL_MS = 10_000;

  let cats: Presence[] = $state([]);
  let now = $state(new Date());
  let failed = $state(false);
  let loaded = $state(false);

  async function refresh() {
    try {
      cats = await getPresence();
      failed = false;
    } catch {
      failed = true; // keep showing the last good data
    } finally {
      loaded = true;
      now = new Date();
    }
  }

  $effect(() => {
    refresh();
    const poll = setInterval(refresh, POLL_MS);
    return () => clearInterval(poll);
  });
</script>

<section class="who" class:single={cats.length === 1}>
  {#each cats as p (p.cat)}
    {@const card = describe(p, now)}
    <article class={`card ${card.tone}`}>
      <div class="avatar" aria-hidden="true">{card.icon}</div>
      <h2>{card.headline}</h2>
      <p>{card.detail}</p>
    </article>
  {/each}

  {#if loaded && cats.length === 0}
    <p class="empty">No cats set up yet.</p>
  {/if}
  {#if failed}
    <p class="offline">Can't reach the server. Showing the last update.</p>
  {/if}
</section>

<style>
  .who {
    position: relative;
    display: grid;
    gap: 16px;
    height: 100%;
    grid-auto-flow: column;
    grid-auto-columns: 1fr;
  }
  /* Phone portrait: stacked. */
  @media (max-width: 720px), (orientation: portrait) {
    .who { grid-auto-flow: row; grid-auto-columns: auto; grid-auto-rows: 1fr; }
  }

  .card {
    --tone: var(--muted);
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: 10px; padding: 24px; text-align: center; min-height: 0;
    border-radius: var(--radius); background: var(--surface);
    border: 2px solid color-mix(in srgb, var(--tone) 55%, transparent);
    box-shadow: 0 0 48px color-mix(in srgb, var(--tone) 14%, transparent);
  }
  .card.home { --tone: var(--home); }
  .card.out { --tone: var(--accent); }

  .avatar {
    position: relative; display: grid; place-content: center;
    width: clamp(6rem, 22vmin, 12rem); aspect-ratio: 1; border-radius: 50%;
    background: var(--surface-2); border: 3px solid var(--tone);
    font-size: clamp(3rem, 11vmin, 6rem); line-height: 1;
  }
  h2 { margin: 8px 0 0; font-size: clamp(1.5rem, 5vmin, 2.6rem); color: var(--tone); }
  p { margin: 0; color: var(--muted); font-size: clamp(1rem, 2.8vmin, 1.4rem); }

  .empty, .offline { grid-column: 1 / -1; align-self: center; text-align: center; }
  .offline {
    position: absolute; left: 0; right: 0; bottom: 0; align-self: auto;
    font-size: 0.9rem; color: var(--accent);
  }
</style>
