/**
 * Live video over go2rtc's MSE WebSocket protocol (relayed by our backend).
 *
 * Handshake: we send {type:'mse', value:<codecs we can play>}; the server
 * answers {type:'mse', value:<mime type>} and then streams fMP4 fragments as
 * binary messages, which we feed to a MediaSource.
 */

export type Status = 'connecting' | 'playing' | 'error' | 'unsupported';

/** Counters the player updates, for the ?debug=1 overlay. */
export interface LiveStats {
  bytes: number;
  reconnects: number;
  mime: string;
}

const CODECS = [
  'avc1.640029', 'avc1.64002A', 'avc1.640033', // H.264 high
  'hvc1.1.6.L153.B0', // H.265, only if the browser can play it
  'mp4a.40.2', 'mp4a.40.5', 'flac', 'opus',
];

const MAX_QUEUE = 60; // chunks; if we fall this far behind, drop and resync
const RESYNC_LAG = 6; // seconds behind live before we give up and jump forward
const KEEP_BEHIND = 8; // seconds of played video to keep buffered
const STALL_MS = 8000;

// iOS Safari only has ManagedMediaSource.
const MSE: typeof MediaSource | undefined =
  (window as any).ManagedMediaSource ?? (window as any).MediaSource;

function supportedCodecs(): string {
  return CODECS.filter((c) => MSE!.isTypeSupported(`video/mp4; codecs="${c}"`)).join(',');
}

export function startLive(
  video: HTMLVideoElement,
  role: string,
  onStatus: (status: Status, detail?: string) => void,
  stats?: LiveStats,
): () => void {
  if (!MSE) {
    onStatus('unsupported', 'This browser cannot play live video.');
    return () => {};
  }

  let stopped = false;
  let socket: WebSocket | null = null;
  let retry = 0;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;
  let lastTime = -1;
  let lastProgress = Date.now();

  const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
  const url = `${scheme}://${location.host}/api/live/${role}/ws`;

  function teardown() {
    if (socket) {
      // Detach first: closing must not trigger fail() again and overwrite the real reason.
      socket.onclose = null;
      socket.onmessage = null;
      socket.close();
      socket = null;
    }
    if (video.src) URL.revokeObjectURL(video.src);
    video.removeAttribute('src');
    video.load();
  }

  // `permanent` errors (e.g. a codec this browser can never play) are not retried.
  function fail(detail: string, permanent = false) {
    if (stopped) return;
    teardown();
    clearTimeout(retryTimer);
    onStatus('error', detail);
    if (permanent) return;
    // Back off 1s, 2s, 4s... up to 15s.
    retryTimer = setTimeout(connect, Math.min(15000, 1000 * 2 ** retry++));
  }

  function connect() {
    if (stopped) return;
    onStatus('connecting');
    if (stats && retry > 0) stats.reconnects++;
    // Each attempt gets the full STALL_MS to show its first frame. Without this, a retry
    // after a long back-off started out already "stalled" and was killed within 2 s.
    lastProgress = Date.now();

    const media = new MSE!();
    const queue: ArrayBuffer[] = [];
    let buffer: SourceBuffer | null = null;

    const pump = () => {
      if (!buffer || buffer.updating || queue.length === 0) return;
      try {
        buffer.appendBuffer(queue.shift()!);
      } catch {
        fail('Video buffer error.');
      }
    };

    const tidy = () => {
      if (!buffer || buffer.updating || buffer.buffered.length === 0) return;
      const start = buffer.buffered.start(0);
      const end = buffer.buffered.end(buffer.buffered.length - 1);
      // Catch up gently by playing slightly fast; seeking makes some browsers stutter.
      const lag = end - video.currentTime;
      if (lag > RESYNC_LAG) video.currentTime = end - 1;
      else video.playbackRate = lag > 3 ? 1.25 : lag > 1.5 ? 1.1 : 1;
      if (video.currentTime - start > KEEP_BEHIND) {
        try {
          buffer.remove(start, video.currentTime - KEEP_BEHIND / 2);
        } catch {
          /* buffer closing */
        }
      }
    };

    (video as any).disableRemotePlayback = true;
    video.src = URL.createObjectURL(media as unknown as MediaSource);

    media.addEventListener(
      'sourceopen',
      () => {
        socket = new WebSocket(url);
        socket.binaryType = 'arraybuffer';
        socket.onopen = () =>
          socket!.send(JSON.stringify({ type: 'mse', value: supportedCodecs() }));
        socket.onclose = () => fail('Connection lost.');
        socket.onmessage = (event) => {
          if (typeof event.data === 'string') {
            const msg = JSON.parse(event.data);
            if (msg.type === 'error') return fail(`Camera unavailable: ${msg.value}.`);
            if (msg.type !== 'mse') return;
            // go2rtc names the codecs it picked; audio-only means our browser lacked the video codec.
            if (!/avc1|hvc1|hev1|av01|vp09/.test(msg.value)) {
              return fail(
                'This camera stream is not in a format this browser can play (try an H.264 stream).',
                true,
              );
            }
            if (stats) stats.mime = msg.value;
            try {
              buffer = media.addSourceBuffer(msg.value);
            } catch {
              return fail('Unsupported video format.', true);
            }
            buffer.mode = 'segments';
            buffer.addEventListener('updateend', () => {
              tidy();
              pump();
            });
          } else {
            if (stats) stats.bytes += event.data.byteLength;
            if (queue.length >= MAX_QUEUE) queue.length = 0; // fell behind: resync at next keyframe
            queue.push(event.data);
            pump();
          }
        };
      },
      { once: true },
    );
  }

  const onPlaying = () => {
    retry = 0;
    onStatus('playing');
  };
  video.addEventListener('playing', onPlaying);

  // Reconnect if the picture freezes while we think we're connected.
  const watchdog = setInterval(() => {
    if (video.currentTime !== lastTime) {
      lastTime = video.currentTime;
      lastProgress = Date.now();
    } else if (socket && Date.now() - lastProgress > STALL_MS) {
      lastProgress = Date.now();
      fail('Video stalled.');
    }
  }, 2000);

  connect();

  return () => {
    stopped = true;
    clearTimeout(retryTimer);
    clearInterval(watchdog);
    video.removeEventListener('playing', onPlaying);
    teardown();
  };
}
