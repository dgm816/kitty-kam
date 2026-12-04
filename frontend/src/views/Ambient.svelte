<script lang="ts">
  import { ambient } from '../lib/ambient.svelte';

  const time = $derived(
    ambient.now.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }),
  );
  const date = $derived(
    ambient.now.toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' }),
  );
</script>

<!-- While dim, the veil covers the screen and takes the waking tap (see ambient.svelte.ts). -->
<div class="veil" class:on={ambient.dim} style:--level={ambient.level} aria-hidden="true">
  <div class="date">{date}</div>
  <div class="clock">{time}</div>
</div>

{#if ambient.toast}
  <div class="toast" role="status">
    <span class="icon">{ambient.toast.icon}</span>
    {ambient.toast.text}
  </div>
{/if}

<style>
  .veil {
    position: fixed; inset: 0; z-index: 50;
    background: #000; opacity: 0; pointer-events: none;
    transition: opacity 1.5s ease;
    display: flex; flex-direction: column; align-items: center; justify-content: space-between;
    padding: 7vh 24px;
  }
  .veil.on { opacity: var(--level); pointer-events: auto; }
  .clock, .date { font-weight: 300; color: #5d6478; letter-spacing: 0.04em; text-align: center; }
  .clock { font-size: clamp(2rem, 8vmin, 4.5rem); }
  .date { font-size: clamp(1.4rem, 5vmin, 3rem); }

  .toast {
    position: fixed; z-index: 60; left: 50%; top: 24px; transform: translateX(-50%);
    display: flex; align-items: center; gap: 14px;
    padding: 16px 28px; border-radius: 999px;
    background: var(--surface-2); border: 2px solid var(--accent);
    font-size: clamp(1.2rem, 4vmin, 2rem); font-weight: 700; white-space: nowrap;
    box-shadow: 0 8px 40px rgb(0 0 0 / 0.5);
    animation: pop 0.35s ease-out;
  }
  .icon { font-size: 1.4em; line-height: 1; }
  @keyframes pop { from { opacity: 0; transform: translateX(-50%) translateY(-20px) scale(0.9); } }
</style>
