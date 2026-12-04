<script lang="ts">
  import { describe } from '../lib/describe';
  import { presence } from '../lib/presence.svelte';

  // Photos come from Frigate and change rarely, so ask again at most every couple of minutes.
  const bucket = $derived(Math.floor(presence.now.getTime() / 120_000));
  // A photo that won't load (none saved yet, or Frigate unreachable) falls back to the status icon.
  let missing = $state(new Set<string>());
  $effect(() => {
    void bucket;
    missing = new Set(); // try again each time the bucket rolls over
  });
</script>

<section class="who">
  {#each presence.cats as p (p.cat)}
    {@const card = describe(p, presence.now)}
    <article class={`card ${card.tone}`}>
      {#if p.last_seen && !missing.has(p.cat)}
        <div class="avatar photo">
          <img
            src={`/api/cats/${encodeURIComponent(p.cat)}/photo?v=${bucket}`} alt=""
            onerror={() => (missing = new Set(missing).add(p.cat))}
          />
          <span class="badge" aria-hidden="true">{card.icon}</span>
        </div>
      {:else}
        <div class="avatar" aria-hidden="true">{card.icon}</div>
      {/if}
      <h2>{card.headline}</h2>
      <p>{card.detail}</p>
    </article>
  {/each}

  {#if presence.loaded && presence.cats.length === 0}
    <p class="empty">No cats set up yet.</p>
  {/if}
  {#if presence.failed}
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
  .card.away { --tone: #8e99c4; }

  .avatar {
    position: relative; display: grid; place-content: center;
    width: clamp(6rem, 22vmin, 12rem); aspect-ratio: 1; border-radius: 50%;
    background: var(--surface-2); border: 3px solid var(--tone);
    font-size: clamp(3rem, 11vmin, 6rem); line-height: 1;
  }
  .avatar.photo { font-size: 0; }
  .avatar img { width: 100%; height: 100%; border-radius: 50%; object-fit: cover; }
  .badge {
    position: absolute; right: -0.15rem; bottom: -0.15rem; display: grid; place-content: center;
    width: clamp(2.4rem, 7.5vmin, 3.6rem); aspect-ratio: 1; border-radius: 50%;
    background: var(--bg); border: 3px solid var(--tone);
    font-size: clamp(1.3rem, 4vmin, 2rem); line-height: 1;
  }
  h2 { margin: 8px 0 0; font-size: clamp(1.5rem, 5vmin, 2.6rem); color: var(--tone); }
  p { margin: 0; color: var(--muted); font-size: clamp(1rem, 2.8vmin, 1.4rem); }

  .empty, .offline { grid-column: 1 / -1; align-self: center; text-align: center; }
  .offline {
    position: absolute; left: 0; right: 0; bottom: 0; align-self: auto;
    font-size: 0.9rem; color: var(--accent);
  }
</style>
