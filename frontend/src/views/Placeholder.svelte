<script lang="ts">
  let { title, note }: { title: string; note: string } = $props();
</script>

<section class="placeholder">
  <h1>{title}</h1>
  <p>{note}</p>
</section>

<style>
  .placeholder { display: grid; place-content: center; height: 100%; text-align: center; gap: 8px; }
  h1 { margin: 0; font-size: 2rem; }
  p { margin: 0; color: var(--muted); }
</style>
