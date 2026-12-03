<script lang="ts">
  import { startLive, type Status } from '../lib/mse';

  let {
    role,
    label,
    expanded = false,
    onclick,
  }: { role: string; label: string; expanded?: boolean; onclick: () => void } = $props();

  let video: HTMLVideoElement;
  let status: Status = $state('connecting');
  let detail = $state('');
  let snap = $state(Date.now());

  $effect(() => startLive(video, role, (s, d) => {
    status = s;
    detail = d ?? '';
  }));

  // While there's no live picture, keep a fresh still image up instead.
  $effect(() => {
    if (status === 'playing') return;
    const timer = setInterval(() => (snap = Date.now()), 5000);
    return () => clearInterval(timer);
  });
</script>

<button class="tile" class:expanded aria-label={`${label} camera${expanded ? ', tap to shrink' : ', tap to enlarge'}`} {onclick}>
  <img class="still" src={`/api/live/${role}/snapshot?t=${snap}`} alt="" />
  <video bind:this={video} muted playsinline autoplay class:shown={status === 'playing'}></video>
  <span class="label">{label}</span>
  {#if status !== 'playing'}
    <span class="status">{status === 'connecting' ? 'Connecting…' : detail || 'Offline'}</span>
  {/if}
</button>

<style>
  .tile {
    position: relative; min-height: 0; padding: 0;
    border: 0; border-radius: var(--radius); overflow: hidden;
    background: var(--surface); cursor: pointer;
  }
  .still, video {
    position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover;
  }
  video { opacity: 0; transition: opacity 0.3s; background: #000; }
  video.shown { opacity: 1; }
  .label {
    position: absolute; left: 16px; bottom: 16px;
    padding: 8px 16px; border-radius: 999px;
    background: rgb(0 0 0 / 0.55); font-size: 1.1rem; font-weight: 600;
  }
  .status {
    position: absolute; left: 16px; right: 16px; top: 16px;
    padding: 6px 12px; border-radius: 12px; width: fit-content; max-width: calc(100% - 32px);
    background: rgb(0 0 0 / 0.6); color: var(--accent); font-size: 0.9rem; text-align: left;
  }
</style>
