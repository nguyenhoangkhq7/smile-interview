'use client';

import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { type CandidateInputResult, type InputNotice, EvidenceSession, conversationPhase, isCodeTurn, voiceTurn, interviewError } from '@/services/evidenceInterview';
import { interviewVoice, VoiceTurn, type RecognitionResult, type VoiceAckKind } from '@/services/interviewVoice';
import { encodeWav, VoiceDetector } from '@/lib/voiceAudio';
import { BrowserSpeechPlayer, type SpeechPlayer } from '@/lib/browserSpeechPlayer';
import { SimliAvatar } from '@/lib/simliAvatar';

interface Options {
  id: string; session: EvidenceSession | null; answer: string; busy: boolean; suspended: boolean;
  setAnswer: (text: string) => void;
  videoRef: RefObject<HTMLVideoElement | null>; audioRef: RefObject<HTMLAudioElement | null>;
  submit: (text: string, code?: string, automatic?: boolean) => Promise<CandidateInputResult | null | undefined>;
  prefetchCandidateIntent?: (text: string, signal: AbortSignal) => void;
  nextConversation?: () => Promise<EvidenceSession | null | undefined>;
}
interface VoiceState {
  enabled: boolean; paused: boolean; listening: boolean; speaking: boolean;
  loadingSpeech: boolean; transcribing: boolean; countdown: boolean;
  error: string; recognitionError: string; avatarReady: boolean;
  captions: string; review: Review | null;
}
interface Review { segment: number; audio: string; text: string; alternative?: string; unavailable: boolean }
const initial: VoiceState = { enabled: false, paused: false, listening: false, speaking: false,
  loadingSpeech: false, transcribing: false, countdown: false, error: '', recognitionError: '', avatarReady: false,
  captions: '', review: null };
type Recording = { audio: string; turn: VoiceTurn; generation: number; segment: number; phase: 'preview' | 'final'; retried?: boolean };
type Segment = { preview: string; text: string; resolved: boolean; review: Review | null };
type CachedSpeech = { key: string; bytes: Uint8Array; sampleRate: string; format: string };
const AUTO_SEND_DELAY_MS = 800;

function httpErrorStatus(error: unknown): number | undefined {
  if (typeof error === 'object' && error !== null && 'response' in error) {
    const response = (error as { response?: { status?: unknown } }).response;
    if (typeof response?.status === 'number') return response.status;
  }
  return undefined;
}

function waitAbortable(ms: number, signal: AbortSignal): Promise<void> {
  if (signal.aborted) return Promise.resolve();
  return new Promise(resolve => {
    const done = () => { clearTimeout(timer); signal.removeEventListener('abort', done); resolve(); };
    const timer = setTimeout(done, ms);
    signal.addEventListener('abort', done, { once: true });
  });
}

function cachedSpeechResponse(audio: Omit<CachedSpeech, 'key'>) {
  return new Response(audio.bytes.slice().buffer, { headers: {
    'Content-Type': audio.format === 'mp3' ? 'audio/mpeg' : 'audio/pcm',
    'X-Audio-Format': audio.format,
    'X-Audio-Sample-Rate': audio.sampleRate,
    'X-Audio-Cached': 'hit',
  } });
}

/** One lifecycle for capture, recognition, playback and turn cancellation. No independent LLM state. */
class VoiceConversation {
  private closed = false;
  private paused = false;
  private context: AudioContext | null = null;
  private microphone: MediaStream | null = null;
  private capture: AudioWorkletNode | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private silent: GainNode | null = null;
  private player: SpeechPlayer | null = null;
  private ready = false;
  private startupAbort = new AbortController();
  private detector = new VoiceDetector(4000);
  private speechAbort: AbortController | null = null;
  private fillerAbort: AbortController | null = null;
  private fillerPromise: Promise<void> | null = null;
  private prefetchedSpeech: { key: string; promise: Promise<Response>; abort: AbortController } | null = null;
  private recognitionAbort: AbortController | null = null;
  private activeRecognition: { segment: number; phase: 'preview' | 'final' } | null = null;
  private speechCache: CachedSpeech | null = null;
  private ackCache = new Map<VoiceAckKind, { bytes: Uint8Array; sampleRate: string; format: string }>();
  private ackAbort: AbortController | null = null;
  private ackWarming = false;
  private ackBackoffUntil = 0;
  private ackIndex = 0;
  private ackPlayedForKey = '';
  private spokenFeedbackTurnId = '';
  private pendingSubmit: { code?: string } | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private intentPrefetchAbort: AbortController | null = null;
  private generation = 0;
  private turn: VoiceTurn | null = null;
  private announcedTurn = '';
  private clarificationCount = 0;
  private speakClarification = false;
  private queue: Recording[] = [];
  private failed: Recording | null = null;
  private processing = false;
  private playing = false;
  private auto = true;
  private submitting = false;
  private draft = '';
  private baseDraft = '';
  private segments: Segment[] = [];
  private contextFrames: Float32Array[] = [];
  private contextMs = 0;
  private segment = 0;
  private silence = 1200;

  constructor(private current: () => Options, private update: (state: Partial<VoiceState>) => void) {}
  get stopped() { return this.closed; }
  private emit(state: Partial<VoiceState>) { if (!this.closed) this.update(state); }
  private playbackChanged = (playing: boolean) => { this.playing = playing; this.emit({ speaking: playing }); };
  private playbackStarted = () => this.emit({ loadingSpeech: false });

  async start() {
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) throw new Error('Micro cần HTTPS hoặc localhost và trình duyệt hỗ trợ ghi âm.');
    // Let the browser resample the microphone with its native audio converter.
    // This avoids relying on the simple WAV fallback downsampler for 48 kHz input.
    this.context = new AudioContext({ sampleRate: 16000 });
    await this.context.resume();
    const cfg = await interviewVoice.config(this.current().id);
    if (this.closed) return;
    if (!cfg.enabled) throw new Error('Máy chủ chưa bật giọng nói. Hãy cấu hình OpenRouter.');
    const microphone = conversationPhase(this.current().session) === 'CLOSING' ? null : await navigator.mediaDevices.getUserMedia({ audio: {
      echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1,
    } });
    if (this.closed) { microphone?.getTracks().forEach(track => track.stop()); return; }
    this.microphone = microphone;
    const context = this.context!;
    const { videoRef, audioRef, session } = this.current();
    const activeTurn = voiceTurn(session);
    if (!activeTurn) throw new Error('Phòng phỏng vấn chưa sẵn sàng. Hãy tải lại trang.');
    const startPhase = conversationPhase(session);
    // Do not replay historical feedback from turns completed before joining/reloading the voice room.
    this.spokenFeedbackTurnId = session?.turns?.at(-1)?.turn_id ?? '';
    if (startPhase !== 'SELF_INTRODUCTION') this.prefetchQuestion(activeTurn);
    if (cfg.avatar?.configured && cfg.format === 'pcm' && videoRef.current && audioRef.current) {
      await this.startAvatar(videoRef.current, audioRef.current, activeTurn);
    } else {
      this.useBrowserPlayback();
    }
    if (this.closed) return;
    if (microphone) await context.audioWorklet.addModule('/audio/voice-capture.worklet.js');
    if (this.closed) return;
    if (microphone) {
      this.source = context.createMediaStreamSource(microphone);
      this.capture = new AudioWorkletNode(context, 'voice-capture');
      this.silent = context.createGain(); this.silent.gain.value = 0;
      this.source.connect(this.capture); this.capture.connect(this.silent); this.silent.connect(context.destination);
      this.capture.port.onmessage = event => this.frame(event.data as Float32Array);
      microphone.getAudioTracks()[0].onended = () => {
        this.pause(true); this.emit({ error: 'Micro đã ngắt. Hãy tắt rồi bật lại giọng nói.' });
      };
      if (microphone.getAudioTracks().some(track => track.readyState === 'ended')) throw new Error('Micro đã ngắt trong lúc kết nối. Hãy thử lại.');
    }
    this.ready = true;
    this.emit({ enabled: true, avatarReady: this.player instanceof SimliAvatar, error: '' });
    this.sync();
    if (startPhase === 'SELF_INTRODUCTION') void this.warmAckCache();
  }

  private async startAvatar(video: HTMLVideoElement, audio: HTMLAudioElement, turn: VoiceTurn) {
    const avatar = new SimliAvatar(video, audio, this.playbackChanged, () => this.useBrowserPlayback(avatar),
      undefined, this.playbackStarted);
    this.player = avatar;
    try {
      const token = await interviewVoice.avatarSession(this.current().id, turn, this.startupAbort.signal);
      if (!this.closed) await avatar.start(token, this.startupAbort.signal);
    } catch {
      this.useBrowserPlayback(avatar);
    }
  }

  private useBrowserPlayback(avatar?: SimliAvatar) {
    if (this.closed || !this.context || (avatar && this.player !== avatar)) return;
    const turn = this.turn;
    const replay = this.playing && !this.speechAbort && !this.fillerPromise && !this.detector.active && turn
      && this.speechCache?.key === `${turn.turn_id}:${turn.expected_state_version}`;
    this.player = new BrowserSpeechPlayer(this.context, this.playbackChanged, this.playbackStarted);
    avatar?.close();
    this.emit({ avatarReady: false });
    if (replay) void this.speak();
  }

  private prefetchQuestion(turn: VoiceTurn) {
    const abort = new AbortController();
    const key = `${turn.turn_id}:${turn.expected_state_version}`;
    const promise = interviewVoice.speech(this.current().id, turn, abort.signal);
    void promise.catch(() => {});
    this.prefetchedSpeech = { key, promise, abort };
  }

  sync() {
    // React may rerender while start() is waiting for config/microphone permission.
    // Do not consume the first turn before the audio player is ready.
    if (this.closed || !this.player || !this.ready) return;
    const options = this.current(), session = options.session;
    this.draft = options.answer;
    const phase = conversationPhase(session);
    const next = voiceTurn(session);
    const clarificationCount = session?.pending_turn?.clarifications?.length ?? 0;
    if (this.prefetchedSpeech && this.prefetchedSpeech.key !== `${next?.turn_id}:${next?.expected_state_version}`) {
      this.prefetchedSpeech.abort.abort();
      this.prefetchedSpeech = null;
    }
    if (!session || session.session_id !== options.id || (!next && !session.awaiting_question && !session.submission)) {
      this.stop(); this.update(initial); return;
    }
    const acceptingSpeech = next !== null && (phase === 'SELF_INTRODUCTION' || phase === 'INTERVIEW');
    this.microphone?.getAudioTracks().forEach(track => { track.enabled = acceptingSpeech && !this.paused; });
    const sameTurnVersionBump = Boolean(
      this.turn && next
      && this.turn.turn_id === next.turn_id
      && this.turn.expected_state_version !== next.expected_state_version,
    );
    if (sameTurnVersionBump && next) {
      // Clarify/Hint bumps state_version on the same turn; preserve in-progress spoken draft and segments.
      this.cancelAutoSubmit();
      this.turn = next;
      for (const item of this.queue) item.turn = next;
      if (this.failed) this.failed.turn = next;
      if (clarificationCount > this.clarificationCount) {
        this.speakClarification = true;
        this.announcedTurn = '';
      }
    } else if (this.turn?.turn_id !== next?.turn_id || this.turn?.expected_state_version !== next?.expected_state_version) {
      const fromWait = this.turn === null && next !== null;
      this.generation++; this.cancelAutoSubmit(); this.cancelSpeech(!fromWait); this.recognitionAbort?.abort();
      this.queue = []; this.failed = null; this.detector.reset(); this.submitting = false; this.pendingSubmit = null;
      this.segments = []; this.contextFrames = []; this.contextMs = 0; this.segment = 0; this.baseDraft = options.answer;
      this.turn = next;
      this.speakClarification = false;
      if (this.announcedTurn !== next?.turn_id) this.announcedTurn = '';
      // Reloading the introduction resumes listening without repeating the greeting.
      if (next && phase === 'SELF_INTRODUCTION') this.announcedTurn = next.turn_id;
      this.emit({ recognitionError: '', error: '', listening: false, captions: '', review: null });
    }
    this.clarificationCount = clarificationCount;
    if (!next) {
      if (options.suspended) this.cancelSpeech(true);
      else if (!this.maybeSpeakTurnFeedback(session)) this.maybePlayFiller(session);
      return;
    }
    if (options.suspended || options.busy) {
      this.cancelAutoSubmit(); this.flushRecording(); this.emit({ listening: false });
      if (options.suspended) this.cancelSpeech(true);
    } else if (this.announcedTurn !== next.turn_id && !this.detector.active) {
      void this.speak();
    }
  }

  setAuto(auto: boolean) { this.auto = auto; if (!auto) this.cancelAutoSubmit(); }
  setSilence(ms: number) { this.silence = ms; }
  pause(value: boolean) {
    this.paused = value; this.pendingSubmit = null; this.cancelAutoSubmit(); this.flushRecording();
    const phase = conversationPhase(this.current().session);
    this.microphone?.getAudioTracks().forEach(track => { track.enabled = !value && Boolean(this.turn) && (phase === 'INTERVIEW' || phase === 'SELF_INTRODUCTION'); });
    this.emit({ paused: value, listening: false });
    if (!value) this.sync();
  }
  cancelAutoSubmit() {
    if (this.timer) clearTimeout(this.timer);
    this.intentPrefetchAbort?.abort();
    this.intentPrefetchAbort = null;
    this.timer = null; this.emit({ countdown: false });
  }
  cancelSpeech(includeFiller = true) {
    this.speechAbort?.abort(); this.speechAbort = null;
    if (includeFiller) {
      this.fillerAbort?.abort(); this.fillerAbort = null; this.fillerPromise = null;
      this.player?.stop();
      this.emit({ speaking: false, loadingSpeech: false });
    } else {
      this.emit({ loadingSpeech: false });
    }
  }
  private beforeSubmit() {
    this.pendingSubmit = null;
    this.cancelAutoSubmit(); this.cancelSpeech(true); this.detector.reset();
    // Manual send is only available once all transcription is complete.
    this.submitting = true;
  }

  async send(response: string, code?: string, automatic = false) {
    if (this.submitting || !this.canSubmit()) return;
    // A real submission can reuse this request while busy-state sync cancels speculative work.
    const prefetch = this.intentPrefetchAbort;
    this.intentPrefetchAbort = null;
    this.beforeSubmit();
    try {
      const result = await this.current().submit(response, code, automatic);
      const intent = result?.intent;
      if (intent === 'CLARIFICATION' || intent === 'OFF_TOPIC') this.clearDraft();
      if (intent === 'OFF_TOPIC' || intent === 'UNCERTAIN') void this.speakInputNotice(intent);
      return result;
    } finally { prefetch?.abort(); this.submitting = false; }
  }

  private async speakInputNotice(kind: InputNotice) {
    if (this.closed || !this.ready || !this.player || this.current().suspended) return;
    const abort = new AbortController();
    this.speechAbort = abort;
    this.emit({ loadingSpeech: true, error: '' });
    try {
      const response = await interviewVoice.ack(this.current().id, kind, abort.signal);
      await this.context?.resume();
      if (!abort.signal.aborted && !this.closed) await this.player?.play(response, abort.signal, true);
    } catch {
      if (!abort.signal.aborted) this.emit({ error: 'Không phát được lời nhắc của người phỏng vấn.' });
    } finally {
      if (this.speechAbort === abort) { this.speechAbort = null; this.emit({ loadingSpeech: false }); }
    }
  }

  private cancelAckWarmup() {
    this.ackAbort?.abort();
    this.ackAbort = null;
    this.ackWarming = false;
  }

  private async warmAckCache() {
    // Canned ack phrases ("Được rồi, để mình xem nhanh...") are no longer warmed in production;
    // the avatar speaks the real contextual AI feedback as soon as grading completes instead.
  }

  private maybeSpeakTurnFeedback(session: EvidenceSession): boolean {
    if (this.closed || !this.player || !this.ready || this.playing || this.speechAbort || this.fillerPromise
      || typeof interviewVoice.feedbackSpeech !== 'function') return false;
    if (!session.awaiting_question || session.is_finished || session.submission) return false;
    const lastTurn = session.turns?.at(-1);
    const feedback = lastTurn?.feedback?.trim() || '';
    if (!lastTurn || !feedback || this.spokenFeedbackTurnId === lastTurn.turn_id) return false;
    const turnId = lastTurn.turn_id;
    this.spokenFeedbackTurnId = turnId;
    const abort = new AbortController();
    this.fillerAbort = abort;
    const run = (async () => {
      try {
        await this.context?.resume();
        if (abort.signal.aborted || this.closed || !this.player) return;
        const response = await interviewVoice.feedbackSpeech(this.current().id, turnId, abort.signal);
        if (abort.signal.aborted || this.closed || !this.player) return;
        await this.player.play(response, abort.signal, false);
      } catch {
        if (!abort.signal.aborted && this.spokenFeedbackTurnId === turnId) {
          this.spokenFeedbackTurnId = '';
        }
      } finally {
        if (this.fillerAbort === abort) {
          this.fillerAbort = null;
          this.fillerPromise = null;
        }
      }
    })();
    this.fillerPromise = run;
    return true;
  }

  private maybePlayFiller(session: EvidenceSession) {
    if (this.closed || !this.player || !this.ready || this.playing || this.speechAbort || this.fillerPromise) return;
    const gradingWait = session.submission?.status === 'QUEUED' && !session.is_finished;
    const introWait = Boolean(session.awaiting_question && !session.is_finished && !session.turns.length && session.conversation?.introduction);
    if (!gradingWait && !introWait) return;
    const waitKey = gradingWait ? `q:${session.submission!.turn_id}` : `intro:${session.state_version}`;
    if (this.ackPlayedForKey === waitKey) return;
    const answerKinds: VoiceAckKind[] = ['ANSWER_ACK_1', 'ANSWER_ACK_2', 'ANSWER_ACK_3'];
    let kind: VoiceAckKind | null = null;
    if (introWait && this.ackCache.has('INTRO_ACK')) {
      kind = 'INTRO_ACK';
    } else if (gradingWait) {
      for (let i = 0; i < answerKinds.length; i++) {
        const candidate = answerKinds[(this.ackIndex + i) % answerKinds.length];
        if (this.ackCache.has(candidate)) {
          kind = candidate;
          this.ackIndex = (this.ackIndex + i + 1) % answerKinds.length;
          break;
        }
      }
    }
    if (!kind) return;
    const cached = this.ackCache.get(kind);
    if (!cached) return;
    this.ackPlayedForKey = waitKey;
    const abort = new AbortController();
    this.fillerAbort = abort;
    const response = cachedSpeechResponse(cached);
    const run = (async () => {
      try {
        await this.context?.resume();
        if (abort.signal.aborted || this.closed || !this.player) return;
        await this.player.play(response, abort.signal, false);
      } catch {
        // Silent best-effort filler; never surface errors to the candidate.
      } finally {
        if (this.fillerAbort === abort) {
          this.fillerAbort = null;
          this.fillerPromise = null;
        }
      }
    })();
    this.fillerPromise = run;
  }

  private async bufferSpeech(response: Response, key: string, signal: AbortSignal) {
    try {
      const bytes = await response.clone().arrayBuffer();
      if (signal.aborted || this.closed || !bytes.byteLength) return;
      const audio = { key, bytes: new Uint8Array(bytes), sampleRate: response.headers.get('X-Audio-Sample-Rate') || '24000',
        format: response.headers.get('X-Audio-Format') || 'pcm' };
      if (this.turn && key === `${this.turn.turn_id}:${this.turn.expected_state_version}`) this.speechCache = audio;
      return audio;
    } catch {
      // A canceled or incomplete stream is never cached for replay.
    }
  }

  async speak() {
    if (!this.player || !this.ready || !this.turn || this.closed || this.current().suspended || this.current().busy) return;
    const activeTurn = this.turn;
    const speechTurn = this.speakClarification ? { ...activeTurn, clarification: true } : activeTurn;
    const phase = conversationPhase(this.current().session);
    const lastTurnId = phase === 'INTERVIEW' ? (this.current().session?.turns?.at(-1)?.turn_id || '') : '';
    const skipFeedback = Boolean(lastTurnId && this.spokenFeedbackTurnId === lastTurnId);
    const cacheKey = `${activeTurn.turn_id}:${activeTurn.expected_state_version}`;
    this.announcedTurn = activeTurn.turn_id;
    this.cancelAutoSubmit();
    this.cancelAckWarmup();
    // Preserve an in-flight feedback/filler utterance so the next question chains seamlessly after it without cutting off mid-word.
    const chainingFiller = this.fillerPromise;
    this.cancelSpeech(!chainingFiller);
    this.flushRecording();
    const abort = new AbortController(); this.speechAbort = abort;
    this.emit({ loadingSpeech: !chainingFiller, error: '' });
    let prefetched: typeof this.prefetchedSpeech = null;
    const abortPrefetch = () => prefetched?.abort.abort();
    try {
      await this.context!.resume();
      let response: Response;
      const cached = this.speechCache?.key === cacheKey ? this.speechCache : null;
      if (cached) {
        response = cachedSpeechResponse(cached);
      } else if (this.prefetchedSpeech && this.prefetchedSpeech.key === cacheKey) {
        prefetched = this.prefetchedSpeech;
        this.prefetchedSpeech = null;
        abort.signal.addEventListener('abort', abortPrefetch, { once: true });
        if (abort.signal.aborted) abortPrefetch();
        response = await prefetched.promise;
      } else {
        response = await interviewVoice.speech(this.current().id, speechTurn, abort.signal, skipFeedback);
      }
      if (abort.signal.aborted || this.closed) return;
      if (chainingFiller) {
        await chainingFiller.catch(() => {});
        if (abort.signal.aborted || this.closed) return;
        if (skipFeedback && lastTurnId && this.spokenFeedbackTurnId !== lastTurnId) {
          response = await interviewVoice.speech(this.current().id, speechTurn, abort.signal, false);
          if (abort.signal.aborted || this.closed) return;
        }
      }
      const buffered = cached ? Promise.resolve(cached) : this.bufferSpeech(response, cacheKey, abort.signal);
      const player = this.player;
      const waitForPlayback = phase === 'OPENING' || phase === 'CLOSING';
      try {
        await player.play(response, abort.signal, waitForPlayback);
      } catch (error) {
        if (this.player === player) throw error;
      }
      if (this.player !== player && !abort.signal.aborted && !this.closed) {
        const audio = await buffered;
        if (abort.signal.aborted || this.closed) return;
        if (!audio) throw new Error('Không khôi phục được giọng đọc. Hãy bấm nghe lại.');
        await this.player.play(cachedSpeechResponse(audio), abort.signal, waitForPlayback);
      }
      this.emit({ loadingSpeech: false });
      void this.warmAckCache();
      if (!abort.signal.aborted && !this.closed && (phase === 'OPENING' || phase === 'CLOSING')) {
        await this.current().nextConversation?.();
      }
    } catch (error) {
      if (!abort.signal.aborted) {
        this.ackBackoffUntil = Date.now() + 60_000;
        this.emit({ error: error instanceof Error ? error.message : 'Không thể đọc câu hỏi.' });
      }
    } finally {
      abort.signal.removeEventListener('abort', abortPrefetch);
      if (this.speechAbort === abort) { this.speechAbort = null; this.emit({ loadingSpeech: false }); }
    }
  }

  private frame(samples: Float32Array) {
    const options = this.current();
    const phase = conversationPhase(options.session);
    if (phase !== 'INTERVIEW' && phase !== 'SELF_INTRODUCTION') return;
    if (this.closed || this.paused || this.submitting || options.busy || options.suspended || !this.turn) return;
    const result = this.detector.feed(samples, this.context!.sampleRate, this.playing ? 0.04 : 0.015, this.silence);
    if (result.started) {
      this.cancelAutoSubmit(); this.cancelAckWarmup(); this.cancelSpeech(); this.emit({ listening: true });
    }
    if (result.ended) this.emit({ listening: false });
    if (result.frames) this.collect(result.frames, result.ended);
    else if (result.ended) { this.finishContext(); void this.drain(); }
    if (!this.paused && (this.failed || this.queue.filter(item => item.phase === 'final').length >= 4)) {
      this.pause(true);
      if (!this.failed) this.emit({ error: 'Nhận diện chưa theo kịp. Bản ghi đã được giữ; hãy chờ xử lý rồi tiếp tục nghe.' });
    }
  }

  private collect(frames: Float32Array[], ended: boolean) {
    if (!this.turn || !this.context) return;
    if (!this.segments[this.segment]) this.segments[this.segment] = { preview: '', text: '', resolved: false, review: null };
    this.contextFrames.push(...frames);
    this.contextMs += frames.reduce((sum, frame) => sum + frame.length, 0) / this.context.sampleRate * 1000;
    if (ended || this.contextMs >= 24000) this.finishContext();
    else {
      const audio = encodeWav(frames, this.context.sampleRate);
      // Final recognition later replaces these isolated caption chunks.
      this.queue.push({ audio, segment: this.segment, phase: 'preview', turn: this.turn, generation: this.generation });
    }
    void this.drain();
  }

  private finishContext() {
    if (!this.contextFrames.length || !this.context || !this.turn) return;
    const segment = this.segment;
    // Full contextual audio supersedes all previews that have not started,
    // and aborts any in-flight preview of the same segment so final STT runs immediately.
    this.queue = this.queue.filter(item => item.segment !== segment || item.phase !== 'preview');
    if (this.activeRecognition?.segment === segment && this.activeRecognition.phase === 'preview') {
      this.recognitionAbort?.abort();
    }
    this.queue.push({ audio: encodeWav(this.contextFrames, this.context.sampleRate), segment,
      phase: 'final', turn: this.turn, generation: this.generation });
    this.contextFrames = []; this.contextMs = 0; this.segment++;
  }

  private flushRecording() {
    const frames = this.detector.flush();
    if (frames) this.collect(frames, true);
    else this.finishContext();
    if (this.queue.length) void this.drain();
  }

  private publishRecognition() {
    this.draft = [this.baseDraft, ...this.segments.map(segment => segment.text)].filter(Boolean).join(' ').trim();
    this.current().setAnswer(this.draft);
    this.emit({ captions: [this.baseDraft, ...this.segments.map(segment => segment.text || segment.preview)].filter(Boolean).join(' ').trim(),
      review: this.segments.find(segment => segment.review)?.review ?? null });
  }

  confirmReview(segment: number, alternative: boolean) {
    const item = this.segments[segment], review = item?.review;
    if (!review || (alternative && !review.alternative)) return;
    item.text = alternative ? review.alternative! : review.text;
    item.review = null;
    this.publishRecognition(); this.scheduleSubmit();
  }

  rejectReview(segment: number) {
    if (!this.segments[segment]?.review) return;
    this.segments[segment] = { preview: '', text: '', resolved: true, review: null };
    this.cancelAutoSubmit(); this.publishRecognition();
    // Repeating the audio is explicit; do not auto-submit the remaining draft.
    this.setAuto(false);
  }

  private get unsettled() {
    return Boolean(this.contextFrames.length || this.segments.some(segment => !segment.resolved || segment.review));
  }

  canSubmit() { return !this.detector.active && !this.processing && !this.queue.length && !this.failed && !this.unsettled; }

  private async drain() {
    if (this.processing || this.closed || this.failed) return;
    this.cancelAckWarmup();
    this.processing = true; this.emit({ transcribing: true });
    try {
      while (this.queue.length && !this.closed && !this.failed) {
        const recording = this.queue.shift()!;
        if (recording.generation !== this.generation) continue;
        const abort = new AbortController();
        this.recognitionAbort = abort;
        this.activeRecognition = { segment: recording.segment, phase: recording.phase };
        try {
          const result: RecognitionResult = await interviewVoice.transcribe(this.current().id, recording.turn, recording.audio, abort.signal, recording.phase);
          if (this.closed || abort.signal.aborted || recording.generation !== this.generation) continue;
          const segment = this.segments[recording.segment];
          if (recording.phase === 'preview') {
            if (!segment.text) segment.preview = [segment.preview, result.text].filter(Boolean).join(' ');
          } else {
            segment.text = result.text;
            segment.resolved = true;
            segment.review = result.review_required ? { segment: recording.segment, audio: recording.audio,
              text: result.text, alternative: result.alternative_text, unavailable: result.verification === 'unavailable' } : null;
          }
          this.publishRecognition();
        } catch (error) {
          if (recording.phase === 'final' && !abort.signal.aborted && recording.generation === this.generation) {
            const status = httpErrorStatus(error);
            if ((status === 429 || status === 503) && !recording.retried) {
              await waitAbortable(800, abort.signal);
              if (!this.closed && !abort.signal.aborted && recording.generation === this.generation) {
                this.queue.unshift({ ...recording, retried: true });
                continue;
              }
            }
            if (status === 422) {
              // Unretryable silent/too-short noise burst: drop the empty segment without pausing the microphone.
              this.segments[recording.segment] = { preview: '', text: '', resolved: true, review: null };
              this.publishRecognition();
              continue;
            }
            this.failed = recording; this.cancelAutoSubmit();
            this.emit({ recognitionError: interviewError(error) || 'Chưa nhận diện được lời nói. Hãy thử lại.' });
          }
          // Preview failures do not discard audio: the contextual final request still owns it.
        } finally {
          if (this.recognitionAbort === abort) {
            this.recognitionAbort = null;
            this.activeRecognition = null;
          }
        }
      }
    } finally {
      this.processing = false; this.emit({ transcribing: false });
      if (!this.closed && !this.failed && !this.queue.length) {
        if (this.pendingSubmit && this.canSubmit()) {
          const requested = this.pendingSubmit;
          this.pendingSubmit = null;
          void this.submitResolvedDraft(requested.code);
        } else {
          this.scheduleSubmit();
        }
      }
    }
  }

  private async submitResolvedDraft(code?: string) {
    const latest = this.current();
    if (this.closed || this.paused || latest.suspended || latest.busy || this.submitting || !this.canSubmit()) return;
    if (!this.draft.trim() && !code?.trim()) return;
    const next = await this.send(this.draft, code);
    if (!next) this.emit({ error: 'Chưa gửi được câu trả lời. Nội dung vẫn được giữ; hãy bấm Gửi để thử lại.' });
  }

  flushAndSubmit(code?: string) {
    if (this.closed || this.paused || this.submitting || this.failed || this.current().busy || this.current().suspended) return;
    if (this.canSubmit()) {
      void this.submitResolvedDraft(code);
      return;
    }
    this.cancelAutoSubmit();
    this.cancelSpeech(true);
    this.pendingSubmit = { code };
    this.emit({ listening: false });
    this.flushRecording();
  }

  retry() {
    if (!this.failed || this.failed.generation !== this.generation) return;
    this.queue.unshift(this.failed); this.failed = null;
    this.emit({ recognitionError: '', error: '' }); void this.drain();
  }
  discard() {
    if (this.failed) {
      // An explicit discard removes the failed segment; a preview can never stand in for it.
      this.segments[this.failed.segment] = { preview: '', text: '', resolved: true, review: null };
    }
    this.failed = null; this.publishRecognition(); this.emit({ recognitionError: '', error: '' }); void this.drain();
  }
  clearDraft() {
    this.generation++;
    this.pendingSubmit = null;
    this.cancelAutoSubmit();
    this.recognitionAbort?.abort();
    this.queue = []; this.failed = null; this.detector.reset();
    this.segments = []; this.contextFrames = []; this.contextMs = 0; this.segment = 0;
    this.baseDraft = ''; this.draft = '';
    this.current().setAnswer('');
    this.emit({ captions: '', recognitionError: '', review: null, error: '', listening: false });
  }

  private scheduleSubmit() {
    this.cancelAutoSubmit();
    const options = this.current();
    if (!this.auto || this.paused || options.suspended || options.busy || this.submitting || this.detector.active
      || !this.canSubmit() || this.playing || this.speechAbort || !this.draft.trim()) return;
    const generation = this.generation;
    if (!isCodeTurn(options.session?.pending_turn)) this.emit({ countdown: true });
    this.timer = setTimeout(async () => {
      this.timer = null; this.emit({ countdown: false });
      const latest = this.current();
      if (this.closed || this.paused || latest.suspended || latest.busy || this.detector.active
        || !this.canSubmit() || generation !== this.generation) {
        this.cancelAutoSubmit();
        return;
      }
      const next = await this.send(this.draft, undefined, true);
      // No automatic retry of paid grading; leave the exact draft/request ID for a manual retry.
      if (!next) this.emit({ error: 'Chưa gửi được câu trả lời. Nội dung vẫn được giữ; hãy bấm Gửi để thử lại.' });
    }, AUTO_SEND_DELAY_MS);
    if (options.prefetchCandidateIntent && conversationPhase(options.session) === 'INTERVIEW') {
      const abort = new AbortController();
      this.intentPrefetchAbort = abort;
      options.prefetchCandidateIntent(this.draft, abort.signal);
    }
  }

  stop() {
    this.ready = false;
    this.pendingSubmit = null;
    this.prefetchedSpeech?.abort.abort();
    this.prefetchedSpeech = null;
    this.startupAbort.abort();
    this.cancelAckWarmup();
    this.cancelAutoSubmit(); this.cancelSpeech(true); this.recognitionAbort?.abort();
    this.activeRecognition = null; this.speechCache = null; this.ackCache.clear();
    this.closed = true; this.generation++; this.queue = []; this.failed = null;
    this.contextFrames = []; this.segments = [];
    this.player?.close();
    if (this.capture) { this.capture.port.onmessage = null; this.capture.disconnect(); }
    this.source?.disconnect(); this.silent?.disconnect();
    this.microphone?.getTracks().forEach(track => { track.onended = null; track.stop(); });
    void this.context?.close().catch(() => {});
  }
}

export function useEvidenceVoice(options: Options) {
  const [state, setState] = useState<VoiceState>(initial);
  const [starting, setStarting] = useState(false);
  const [automatic, setAutomatic] = useState(true);
  const [silenceMs, setSilenceMs] = useState(1200);
  const latest = useRef(options);
  const engine = useRef<VoiceConversation | null>(null);
  useEffect(() => { latest.current = options; engine.current?.sync(); }, [options]);
  useEffect(() => () => engine.current?.stop(), []);
  const disable = useCallback(() => { engine.current?.stop(); engine.current = null; setState(initial); setStarting(false); }, []);
  const enable = async () => {
    if (engine.current && !engine.current.stopped) return;
    setStarting(true);
    const conversation = new VoiceConversation(() => latest.current, patch => setState(previous =>
      Object.entries(patch).every(([key, value]) => previous[key as keyof VoiceState] === value)
        ? previous : { ...previous, ...patch }));
    engine.current = conversation; conversation.setAuto(automatic); conversation.setSilence(silenceMs);
    try { await conversation.start(); }
    catch (error) {
      conversation.stop(); engine.current = null;
      setState({ ...initial, error: interviewError(error) });
    } finally { setStarting(false); }
  };
  const submit = (response?: string, code?: string) => {
    const text = response ?? latest.current.answer;
    return engine.current ? engine.current.send(text, code) : latest.current.submit(text, code);
  };
  return { ...state, retryAvailable: Boolean(state.recognitionError), starting, automatic, silenceMs, enable, disable, submit,
    flushAndSubmit: (code?: string) => engine.current?.flushAndSubmit(code),
    pause: () => engine.current?.pause(!state.paused),
    replay: () => engine.current?.speak(), interrupt: () => engine.current?.cancelSpeech(),
    retry: () => engine.current?.retry(), discard: () => engine.current?.discard(),
    clearDraft: () => engine.current?.clearDraft(),
    confirmReview: (segment: number, alternative: boolean) => engine.current?.confirmReview(segment, alternative),
    rejectReview: (segment: number) => { setAutomatic(false); engine.current?.rejectReview(segment); },
    cancelAuto: () => engine.current?.cancelAutoSubmit(),
    setAutomatic: (value: boolean) => { setAutomatic(value); engine.current?.setAuto(value); },
    setSilenceMs: (value: number) => { setSilenceMs(value); engine.current?.setSilence(value); },
  };
}
