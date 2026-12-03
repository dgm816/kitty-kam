<script lang="ts">
  import { startLive, type LiveStats, type Status } from '../lib/mse';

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
  let stillOk = $state(true);

  // Add ?debug=1 to the URL for a live stats overlay (fps, lag, resolution).
  const debug = new URLSearchParams(location.search).has('debug');
  const stats: LiveStats = { bytes: 0, reconnects: 0, mime: '' };
  let readout = $state('');

  $effect(() => startLive(video, role, (s, d) => {
    status = s;
    detail = d ?? '';
  }, stats));

  $effect(() => {
    if (!debug) return;
    let frames = 0;
    let bytes = 0;
    const timer = setInterval(() => {
      const q = video.getVideoPlaybackQuality?.();
      const b = video.buffered;
      const lag = b.length ? b.end(b.length - 1) - video.currentTime : NaN;
      const fps = q ? q.totalVideoFrames - frames : NaN;
      frames = q?.totalVideoFrames ?? 0;
      const kbps = ((stats.bytes - bytes) * 8) / 1000;
      bytes = stats.bytes;
      readout = `${video.videoWidth}x${video.videoHeight}  ${fps} fps  lag ${lag.toFixed(1)}s  ` +
        `dropped ${q?.droppedVideoFrames ?? '?'}  ${kbps.toFixed(0)} kbps  x${video.playbackRate}  ` +
        `reconnects ${stats.reconnects}  ${stats.mime.replace('video/mp4; codecs=', '')}`;
    }, 1000);
    return () => clearInterval(timer);
  });

  // While there's no live picture, keep a fresh still image up instead.
  $effect(() => {
    if (status === 'playing') return;
    const timer = setInterval(() => (snap = Date.now()), 5000);
    return () => clearInterval(timer);
  });
</script>

<button class="tile" class:expanded aria-label={`${label} camera${expanded ? ', tap to shrink' : ', tap to enlarge'}`} {onclick}>
  <img
    class="still"
    class:hidden={!stillOk}
    src={`/api/live/${role}/snapshot?t=${snap}`}
    alt=""
    onload={() => (stillOk = true)}
    onerror={() => (stillOk = false)}
  />
  <video bind:this={video} muted playsinline autoplay class:shown={status === 'playing'}></video>
  <span class="label">{label}</span>
  {#if debug}<span class="debug">{readout}</span>{/if}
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
  .still.hidden { visibility: hidden; }
  video { opacity: 0; transition: opacity 0.3s; background: #000; }
  video.shown { opacity: 1; }
  .label {
    position: absolute; left: 16px; bottom: 16px;
    padding: 8px 16px; border-radius: 999px;
    background: rgb(0 0 0 / 0.55); font-size: 1.1rem; font-weight: 600;
  }
  .debug {
    position: absolute; left: 8px; right: 8px; bottom: 64px;
    padding: 4px 8px; border-radius: 8px; width: fit-content; max-width: calc(100% - 16px);
    background: rgb(0 0 0 / 0.7); color: #9ef; font: 0.7rem/1.3 ui-monospace, monospace; text-align: left;
  }
  .status {
    position: absolute; left: 16px; right: 16px; top: 16px;
    padding: 6px 12px; border-radius: 12px; width: fit-content; max-width: calc(100% - 32px);
    background: rgb(0 0 0 / 0.6); color: var(--accent); font-size: 0.9rem; text-align: left;
  }
</style>
