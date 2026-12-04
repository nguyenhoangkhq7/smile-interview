import type { SimliClient } from 'simli-client';
import { SimliPcmResampler } from './simliAudio';

export interface SimliConnection {
  start(): Promise<void>; stop(): Promise<void>;
  sendAudioData(bytes: Uint8Array): void; ClearBuffer(): void;
  on(event: string, callback: (...args: string[]) => void): void;
}
type Factory = (token: string, video: HTMLVideoElement, audio: HTMLAudioElement) => Promise<SimliConnection>;
const factory: Factory = async (token, video, audio) => {
  const { SimliClient, LogLevel } = await import('simli-client');
  const client = new SimliClient(token, video, audio, null, LogLevel.CRITICAL);
  const stop = client.stop.bind(client);
  let disposed = false;
  client.stop = async () => {
    if (disposed) return;
    disposed = true;
    try { await stop(); }
    finally {
      // SDK 3.2.0 allocates this context even for raw PCM and does not close it in stop().
      const context: AudioContext | undefined = Reflect.get(client, 'audioContext');
      if (context && context.state !== 'closed') await context.close().catch(() => {});
    }
  };
  return client as SimliClient;
};

const PCM_BYTES_PER_MS = 32;
const PACKET_BYTES = 3200; // 100 ms of PCM16LE mono at 16 kHz
const INITIAL_PREBUFFER_BYTES = 24000; // 750 ms pre-buffer absorbs streaming TTS jitter
const CACHED_PREBUFFER_BYTES = 3200; // 100 ms when server/local cache already holds full audio
const REBUFFER_BYTES = 12800; // 400 ms re-buffer if the stream stalls mid-utterance
const MAX_QUEUED_AHEAD_MS = 800;

class PcmByteQueue {
  private chunks: Uint8Array[] = [];
  private offset = 0;
  totalBytes = 0;

  push(chunk: Uint8Array) {
    if (!chunk.length) return;
    this.chunks.push(chunk);
    this.totalBytes += chunk.length;
  }

  pop(size: number): Uint8Array {
    const count = Math.min(size, this.totalBytes);
    const out = new Uint8Array(count);
    let written = 0;
    while (written < count && this.chunks.length) {
      const head = this.chunks[0];
      const available = head.length - this.offset;
      const take = Math.min(available, count - written);
      out.set(head.subarray(this.offset, this.offset + take), written);
      written += take;
      this.offset += take;
      this.totalBytes -= take;
      if (this.offset >= head.length) {
        this.chunks.shift();
        this.offset = 0;
      }
    }
    return out;
  }
}

/** PCM playback through the connected Simli avatar. */
export class SimliAvatar {
  private client: SimliConnection | null = null;
  private closed = false;
  private connected = false;
  private epoch = 0;
  private speakingNow = false;
  private speechStarts = 0;
  private lastSilentAt = 0;
  private waiters = new Set<() => void>();
  private mediaEvents = new AbortController();
  constructor(private video: HTMLVideoElement, private audio: HTMLAudioElement,
    private playing: (value: boolean) => void, private disconnected: () => void,
    private create: Factory = factory, private onPlaybackStart?: () => void) {}

  private wakeWaiters() {
    for (const wake of [...this.waiters]) wake();
  }

  private connectionLost = () => {
    if (this.closed || !this.connected) return;
    this.connected = false;
    this.disconnected();
  };

  private watchVideoTrack() {
    const stream = this.video.srcObject;
    if (!stream || !('getVideoTracks' in stream)) return;
    const options = { signal: this.mediaEvents.signal };
    const check = () => {
      if (!stream.getVideoTracks().some(track => track.readyState === 'live')) this.connectionLost();
    };
    const watch = (track: MediaStreamTrack) => {
      if (track.kind === 'video') track.addEventListener('ended', check, options);
    };
    stream.getVideoTracks().forEach(watch);
    stream.addEventListener('addtrack', event => watch(event.track), options);
    stream.addEventListener('removetrack', check, options);
    check();
  }

  async start(token: string, signal: AbortSignal) {
    this.video.muted = true; this.video.playsInline = true; this.audio.muted = true;
    const client = await this.create(token, this.video, this.audio);
    this.client = client;
    if (this.closed || signal.aborted) { await client.stop(); throw new DOMException('Aborted', 'AbortError'); }
    client.on('speaking', () => {
      if (!this.closed && !this.audio.muted) {
        this.speakingNow = true; this.speechStarts++; this.playing(true);
      }
    });
    client.on('silent', () => {
      if (!this.closed) { this.speakingNow = false; this.lastSilentAt = performance.now(); this.playing(false); }
    });
    client.on('stop', this.connectionLost); client.on('error', this.connectionLost);
    client.on('startup_error', this.connectionLost);
    let timeout: ReturnType<typeof setTimeout> | undefined;
    let abort: (() => void) | undefined;
    try {
      await Promise.race([client.start(), new Promise<never>((_, reject) => {
        abort = () => reject(new DOMException('Aborted', 'AbortError'));
        signal.addEventListener('abort', abort, { once: true });
        timeout = setTimeout(() => reject(new Error('Kết nối avatar Simli quá thời gian. Hãy thử lại.')), 35000);
      })]);
      if (this.closed || signal.aborted) throw new DOMException('Aborted', 'AbortError');
      this.connected = true;
      this.watchVideoTrack();
    } catch {
      this.close();
      throw new Error('Không kết nối được avatar Simli. Hãy thử lại hoặc kiểm tra cấu hình máy chủ.');
    } finally {
      if (timeout) clearTimeout(timeout);
      if (abort) signal.removeEventListener('abort', abort);
    }
  }

  stop() {
    this.epoch++; this.audio.muted = true; this.playing(false);
    this.wakeWaiters();
    if (this.connected) { try { this.client?.ClearBuffer(); } catch { /* Disconnect handler owns reconnection. */ } }
  }
  close() {
    if (this.closed) return;
    this.closed = true; this.mediaEvents.abort(); this.stop(); this.connected = false;
    void this.client?.stop().catch(() => {});
    this.video.pause(); this.audio.pause(); this.video.srcObject = null; this.audio.srcObject = null;
  }

  async play(response: Response, signal: AbortSignal, waitForPlayback = false) {
    if (!this.connected || !this.client) throw new Error('Avatar Simli chưa kết nối.');
    if (response.headers.get('X-Audio-Format') !== 'pcm') throw new Error('Avatar Simli cần giọng đọc định dạng PCM.');
    const resampler = new SimliPcmResampler(Number(response.headers.get('X-Audio-Sample-Rate')));
    const reader = response.body?.getReader();
    if (!reader) throw new Error('Không nhận được âm thanh.');
    const epoch = this.epoch;
    const cancelled = () => this.closed || !this.connected || signal.aborted || epoch !== this.epoch;
    const starts = this.speechStarts;
    let lastSentAt = performance.now();
    let playbackStartedAt: number | null = null;
    let duration = 0;
    const queue = new PcmByteQueue();
    let streamDone = false;
    let streamError: unknown = null;
    let notify: (() => void) | null = null;
    const wake = () => { const fn = notify; notify = null; fn?.(); };
    const wait = (ms?: number) => new Promise<void>(resolve => {
      let timer: ReturnType<typeof setTimeout> | undefined;
      const done = () => {
        if (timer) clearTimeout(timer);
        if (notify === done) notify = null;
        this.waiters.delete(done);
        resolve();
      };
      notify = done;
      this.waiters.add(done);
      if (ms !== undefined) timer = setTimeout(done, ms);
    });
    signal.addEventListener('abort', wake, { once: true });

    const pump = (async () => {
      try {
        while (!cancelled()) {
          const { done, value } = await reader.read();
          if (done || cancelled()) break;
          queue.push(resampler.push(value));
          wake();
        }
        if (!cancelled()) resampler.finish();
      } catch (error) {
        if (!cancelled()) streamError = error;
      } finally {
        streamDone = true;
        wake();
      }
    })();

    try {
      let minRequired = response.headers.get('X-Audio-Cached') === 'hit'
        ? CACHED_PREBUFFER_BYTES : INITIAL_PREBUFFER_BYTES;
      let notifiedStart = false;
      while (!cancelled()) {
        if (streamError) throw streamError;
        const ready = streamDone ? queue.totalBytes > 0 : queue.totalBytes >= minRequired;
        if (!ready) {
          if (streamDone) break;
          await wait();
          continue;
        }
        minRequired = PACKET_BYTES;
        if (playbackStartedAt === null) {
          if (!notifiedStart) {
            notifiedStart = true;
            this.onPlaybackStart?.();
          }
          playbackStartedAt = performance.now() - duration;
        }
        const aheadMs = duration - (performance.now() - playbackStartedAt);
        if (aheadMs > MAX_QUEUED_AHEAD_MS) {
          await wait(20);
          continue;
        }
        const packetSize = streamDone && queue.totalBytes < PACKET_BYTES ? queue.totalBytes : PACKET_BYTES;
        const chunk = queue.pop(packetSize);
        if (!chunk.length) continue;
        this.audio.muted = false;
        try {
          this.client.sendAudioData(chunk);
        } catch (error) {
          this.connectionLost();
          throw error;
        }
        lastSentAt = performance.now();
        duration += chunk.length / PCM_BYTES_PER_MS;
        // Re-buffer briefly only if both our local queue and Simli's lookahead buffer run dry mid-stream.
        if (!streamDone && queue.totalBytes < PACKET_BYTES && duration - (performance.now() - playbackStartedAt) <= 100) {
          minRequired = REBUFFER_BYTES;
          playbackStartedAt = null;
        }
      }
      if (!cancelled() && streamError) throw streamError;
    } finally {
      signal.removeEventListener('abort', wake);
      this.waiters.delete(wake);
      await reader.cancel().catch(() => {});
      reader.releaseLock();
      await pump.catch(() => {});
    }
    if (waitForPlayback && !cancelled()) {
      const sentDoneAt = performance.now();
      const remainingMs = playbackStartedAt !== null
        ? Math.max(0, duration - (sentDoneAt - playbackStartedAt))
        : duration;
      // Trailing TTS silence can trigger Simli's 'silent' event slightly before our final packet is sent.
      const trailingSilentDoneAt = sentDoneAt + remainingMs + 400;
      // If the WebRTC avatar stays healthy but Simli's signaling never emits a final 'silent' event,
      // finish cleanly after the buffered audio drains instead of killing the live avatar connection.
      const drainFallbackAt = sentDoneAt + Math.max(1500, remainingMs + 2500);
      while (!cancelled()) {
        const now = performance.now();
        if (this.speechStarts > starts && !this.speakingNow && this.lastSilentAt >= lastSentAt
            && now - this.lastSilentAt >= 300) return;
        if (this.speechStarts > starts && !this.speakingNow && now >= trailingSilentDoneAt) return;
        if (now >= drainFallbackAt) {
          if (this.speakingNow) {
            this.speakingNow = false;
            this.playing(false);
          }
          return;
        }
        await new Promise(resolve => setTimeout(resolve, 30));
      }
    }
  }
}
