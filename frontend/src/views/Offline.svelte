<script lang="ts">
  let { onretry }: { onretry: () => void } = $props();
</script>

<main class="offline">
  <div class="paw" aria-hidden="true">🐾</div>
  <h1>Can't reach Kitty Kam</h1>
  <p>Check your connection. We'll keep trying.</p>
  <button onclick={onretry}>Try again now</button>
</main>

<style>
  .offline { height: 100%; display: grid; place-content: center; gap: 16px; padding: 24px; text-align: center; }
  .paw { font-size: 4rem; line-height: 1; }
  h1 { margin: 0; font-size: 1.6rem; }
  p { margin: 0; color: var(--muted); }
  button {
    justify-self: center; min-height: 56px; padding: 0 32px; border: 0; border-radius: 14px; cursor: pointer;
    background: var(--accent); color: #000; font: inherit; font-weight: 700; font-size: 1.1rem;
  }
</style>
