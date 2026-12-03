<script lang="ts">
  import LiveTile from './LiveTile.svelte';

  const cams = [
    { id: 'outside', label: 'Outside' },
    { id: 'inside', label: 'Inside' },
  ];

  // Tap a tile to fill the screen with it; tap again to go back. The hidden
  // camera's stream is closed, which saves bandwidth and CPU on the Pi.
  let expanded: string | null = $state(null);
  const shown = $derived(expanded ? cams.filter((c) => c.id === expanded) : cams);
</script>

<section class="live" class:single={expanded !== null}>
  {#each shown as cam (cam.id)}
    <LiveTile
      role={cam.id}
      label={cam.label}
      expanded={expanded === cam.id}
      onclick={() => (expanded = expanded === cam.id ? null : cam.id)}
    />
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
  .live.single { grid-template-columns: 1fr; }
  /* Phone portrait: stacked. */
  @media (max-width: 720px), (orientation: portrait) {
    .live { grid-template-columns: 1fr; grid-template-rows: 1fr 1fr; }
    .live.single { grid-template-rows: 1fr; }
  }
</style>
