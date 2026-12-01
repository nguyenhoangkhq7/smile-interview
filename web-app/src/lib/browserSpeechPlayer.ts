export interface SpeechPlayer {
  play(response: Response, signal: AbortSignal, waitForPlayback?: boolean): Promise<void>;
  stop(): void;
  close(): void;
}

const PCM_BUFFER_SECONDS = 0.12;
const LOOKAHEAD_SECONDS = 0.5;

/** Play the server's TTS stream on the audio context unlocked by the user's microphone gesture. */
export class BrowserSpeechPlayer implements SpeechPlayer {
  private active: AbortController | null = null;
  private closed = false;

  constructor(private context: AudioContext, private playing: (value: boolean) => void,
    private onPlaybackStart: () => void) {}

  stop() {
    this.active?.abort();
    this.active = null;
  }

  close() {
    this.closed = true;
    this.stop();
  }

  async play(response: Response, signal: AbortSignal) {
    if (this.closed || signal.aborted) return;
    this.stop();
    const playback = new AbortController();
    this.active = playback;
    const abort = () => playback.abort();
    signal.addEventListener('abort', abort, { once: true });

    const sources = new Set<AudioBufferSourceNode>();
    let nextStart = 0;
    let lastEnded: Promise<void> | undefined;
    const aborted = new Promise<void>(resolve => {
      playback.signal.addEventListener('abort', () => {
        for (const source of sources) {
          source.stop();
          source.disconnect();
        }
        sources.clear();
        if (this.active === playback) this.playing(false);
        resolve();
      }, { once: true });
    });

    const schedule = (audio: AudioBuffer) => {
      if (playback.signal.aborted) return;
      const source = this.context.createBufferSource();
      source.buffer = audio;
      source.connect(this.context.destination);
      const start = nextStart > this.context.currentTime ? nextStart : this.context.currentTime + 0.03;
      source.start(start);
      sources.add(source);
      if (!lastEnded) {
        this.playing(true);
        this.onPlaybackStart();
      }
      nextStart = start + audio.duration;
      lastEnded = new Promise<void>(resolve => {
        source.onended = () => {
          sources.delete(source);
          source.disconnect();
          resolve();
        };
      });
    };

    try {
      const format = response.headers.get('X-Audio-Format');
      if (format === 'pcm') {
        await this.streamPcm(response, playback.signal, schedule, () => nextStart - this.context.currentTime);
      } else if (format === 'mp3') {
        const bytes = await response.arrayBuffer();
        if (!playback.signal.aborted) schedule(await this.context.decodeAudioData(bytes));
      } else {
        throw new Error('Định dạng giọng đọc không được hỗ trợ.');
      }
      if (!lastEnded && !playback.signal.aborted) throw new Error('Không nhận được âm thanh.');
      await Promise.race([lastEnded, aborted]);
    } catch (error) {
      if (playback.signal.aborted) return;
      playback.abort();
      throw error;
    } finally {
      signal.removeEventListener('abort', abort);
      if (this.active === playback) {
        this.active = null;
        this.playing(false);
      }
    }
  }

  private async streamPcm(response: Response, signal: AbortSignal, schedule: (audio: AudioBuffer) => void,
    queuedSeconds: () => number) {
    const sampleRate = Number(response.headers.get('X-Audio-Sample-Rate'));
    if (!Number.isInteger(sampleRate) || sampleRate < 8000 || sampleRate > 96000) {
      throw new Error('Tần số lấy mẫu của giọng đọc không hợp lệ.');
    }
    const reader = response.body?.getReader();
    if (!reader) throw new Error('Không nhận được âm thanh.');
    const cancel = () => { void reader.cancel().catch(() => {}); };
    signal.addEventListener('abort', cancel, { once: true });
    let pending = new Uint8Array(0);
    try {
      while (!signal.aborted) {
        const { value, done } = await reader.read();
        if (signal.aborted) break;
        if (value?.length) {
          const combined = new Uint8Array(pending.length + value.length);
          combined.set(pending);
          combined.set(value, pending.length);
          pending = combined;
        }
        if (done && pending.length % 2) throw new Error('Luồng PCM bị thiếu mẫu âm thanh.');
        if (pending.length >= sampleRate * 2 * PCM_BUFFER_SECONDS || (done && pending.length)) {
          const samples = Math.floor(pending.length / 2);
          const audio = this.context.createBuffer(1, samples, sampleRate);
          const output = audio.getChannelData(0);
          const data = new DataView(pending.buffer, pending.byteOffset, samples * 2);
          for (let i = 0; i < samples; i++) output[i] = data.getInt16(i * 2, true) / 32768;
          pending = pending.slice(samples * 2);
          schedule(audio);
        }
        if (done) break;
        while (!signal.aborted && queuedSeconds() > LOOKAHEAD_SECONDS) {
          await new Promise(resolve => setTimeout(resolve, 50));
        }
      }
    } finally {
      signal.removeEventListener('abort', cancel);
      cancel();
      reader.releaseLock();
    }
  }
}
