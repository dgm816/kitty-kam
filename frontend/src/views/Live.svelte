<script lang="ts">
  const cams = [
    { id: 'outside', label: 'Outside' },
    { id: 'inside', label: 'Inside' },
  ];
</script>

<section class="live">
  {#each cams as cam (cam.id)}
    <button class="tile" aria-label={`${cam.label} camera`}>
      <span class="feed">Live video coming soon</span>
      <span class="label">{cam.label}</span>
    </button>
  {/each}
</section>

<style>
  .live {
    display: grid;
    gap: 16px;
    height: 100%;
    /* Kiosk and landscape: side by side. */
    grid-template-columns: 1fr 1fr;
  }
  /* Phone portrait: stacked. */
  @media (max-width: 720px), (orientation: portrait) {
    .live { grid-template-columns: 1fr; grid-template-rows: 1fr 1fr; }
  }
  .tile {
    position: relative;
    border: 0;
    border-radius: var(--radius);
    background: var(--surface);
    overflow: hidden;
    min-height: 0;
    cursor: pointer;
  }
  .feed { position: absolute; inset: 0; display: grid; place-content: center; color: var(--muted); }
  .label {
    position: absolute; left: 16px; bottom: 16px;
    padding: 8px 16px; border-radius: 999px;
    background: rgb(0 0 0 / 0.55); font-size: 1.1rem; font-weight: 600;
  }
</style>
