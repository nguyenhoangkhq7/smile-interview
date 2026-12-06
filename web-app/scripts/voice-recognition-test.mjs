// Exercise production capture/queue/review lifecycle without paid API calls or a browser.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import ts from 'typescript';

const asModule = source => {
  const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext } });
  return `data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`;
};
const audioModule = asModule(await fs.readFile(new URL('../src/lib/voiceAudio.ts', import.meta.url), 'utf8'));
const serviceSource = await fs.readFile(new URL('../src/services/evidenceInterview.ts', import.meta.url), 'utf8');
const lifecycleModule = asModule(serviceSource.slice(serviceSource.indexOf('export function conversationPhase'), serviceSource.indexOf('export interface AnswerRequest')));
const source = (await fs.readFile(new URL('../src/hooks/useEvidenceVoice.ts', import.meta.url), 'utf8'))
  .split('export function useEvidenceVoice')[0].replace(/^import .*;\r?\n/gm, '');
globalThis.__recognizer = {};
const { VoiceConversation } = await import(asModule(`
import { encodeWav, VoiceDetector } from '${audioModule}';
import { conversationPhase, isCodeTurn, voiceTurn } from '${lifecycleModule}';
const interviewVoice = globalThis.__recognizer;
const interviewError = error => error.message;
${source}
export { VoiceConversation };
`));
const settled = async () => { for (let i = 0; i < 5; i++) await new Promise(resolve => setImmediate(resolve)); };

const accepted = (phase, text = 'Em dùng PostgreSQL.') => ({ text, phase, review_required: false,
  verification: phase === 'preview' ? 'not_requested' : 'agreed' });
const harness = handler => {
  const calls = [], state = {}, options = { id: 's', answer: '', busy: false, suspended: false,
    setAnswer: text => { options.answer = text; }, submit: async () => { throw new Error('Unexpected grading'); } };
  globalThis.__recognizer.transcribe = async (id, turn, audio, signal, phase) => {
    const request = { id, turn, audio, signal, phase }; calls.push(request); return handler(request);
  };
  const engine = new VoiceConversation(() => options, patch => Object.assign(state, patch));
  engine.context = { sampleRate: 16000, close: async () => {} };
  engine.turn = { turn_id: 't', expected_state_version: 1 };
  engine.setAuto(false);
  const feed = (seconds, level = 0.1) => {
    for (let i = 0; i < seconds * 10; i++) engine.frame(new Float32Array(1600).fill(level));
  };
  return { engine, calls, state, options, feed };
};

{
  const h = harness(({ phase }) => accepted(phase, phase === 'preview' ? 'từ tạm sai' : 'Em dùng PostgreSQL.'));
  h.feed(4.5); await settled();
  assert.equal(h.options.answer, '', 'Preview text never becomes the gradeable answer');
  assert.match(h.state.captions, /từ tạm sai/);
  h.feed(4.2); await settled(); h.feed(1.2, 0); await settled();
  assert.equal(h.options.answer, 'Em dùng PostgreSQL.', 'Final context replaces every preview in its range');
  assert.equal(h.state.captions, h.options.answer);
  assert.equal(h.engine.canSubmit(), true);
  const final = h.calls.find(call => call.phase === 'final');
  assert.equal(Buffer.from(final.audio, 'base64').readUInt32LE(40), 9.9 * 32000);
  h.engine.stop();
}
{
  const h = harness(({ phase }) => ({ ...accepted(phase, 'Em commit.'), review_required: true,
    verification: 'disagreed', alternative_text: 'Em rollback.' }));
  h.feed(0.5); h.engine.pause(true); await settled();
  assert.equal(h.calls[0].phase, 'final');
  assert.equal(Buffer.from(h.calls[0].audio, 'base64').readUInt32LE(40), 0.5 * 32000,
    'Pausing finalizes audio that has not reached a preview boundary');
  assert.equal(h.engine.canSubmit(), false, 'Model disagreement blocks manual and automatic submit');
  h.engine.confirmReview(h.state.review.segment, true);
  assert.equal(h.options.answer, 'Em rollback.');
  assert.equal(h.engine.canSubmit(), true);
  h.engine.stop();
}
{
  const h = harness(({ phase }) => accepted(phase, h.options.answer ? 'Sau đó em đo lại.' : 'Em xem kế hoạch truy vấn.'));
  h.options.session = { session_id: 's', state_version: 1, pending_turn: { turn_id: 't', mode: 'DEBUGGING' } };
  const requests = [];
  h.options.prefetchCandidateIntent = (text, signal) => { requests.push({ text, signal }); };
  h.engine.setAuto(true);
  h.feed(0.5); await settled();
  assert.equal(requests.length, 0, 'Speech in progress does not start classification');
  h.feed(1.2, 0); await settled();
  assert.equal(h.state.countdown, true);
  assert.deepEqual(requests.map(item => item.text), ['Em xem kế hoạch truy vấn.']);
  assert.equal(requests[0].signal.aborted, false, 'The final transcript is classified during the countdown');

  h.feed(0.5);
  assert.equal(requests[0].signal.aborted, true, 'Resuming speech discards the previous classification');
  h.feed(1.2, 0); await settled();
  assert.deepEqual(requests.map(item => item.text), ['Em xem kế hoạch truy vấn.', 'Em xem kế hoạch truy vấn. Sau đó em đo lại.']);
  h.options.submit = async (text) => {
    assert.equal(text, requests[1].text);
    assert.equal(requests[1].signal.aborted, false, 'Submitting can await the matching classification');
    return { session: h.options.session, intent: 'ANSWER' };
  };
  await h.engine.send(h.options.answer);
  assert.equal(requests[1].signal.aborted, true, 'The classification request is released after use');
  h.engine.stop();
}
{
  const h = harness(({ phase }) => ({ ...accepted(phase, 'Đầu vào có thể rỗng không?'), review_required: true,
    verification: 'disagreed', alternative_text: 'Đầu ra có thể rỗng không?' }));
  h.options.session = { session_id: 's', state_version: 1, pending_turn: { turn_id: 't', mode: 'DEBUGGING' } };
  const requests = [];
  h.options.prefetchCandidateIntent = (text, signal) => { requests.push({ text, signal }); };
  h.engine.setAuto(true);
  h.feed(0.5); h.feed(1.2, 0); await settled();
  assert.equal(requests.length, 0, 'An unresolved review blocks speculative classification');
  h.engine.confirmReview(h.state.review.segment, true);
  assert.equal(requests[0].text, 'Đầu ra có thể rỗng không?');
  h.engine.cancelAutoSubmit();
  assert.equal(requests[0].signal.aborted, true, 'Choosing to wait cancels speculative classification');
  h.engine.stop();
}
{
  let fail = true;
  const h = harness(({ phase }) => { if (fail) { fail = false; throw new Error('Provider offline'); } return accepted(phase); });
  h.feed(0.5); h.feed(1.2, 0); await settled();
  assert.equal(h.state.recognitionError, 'Provider offline');
  assert.equal(h.engine.canSubmit(), false);
  h.feed(0.1, 0);
  assert.equal(h.state.paused, true, 'The microphone pauses with an unresolved recording');
  assert.equal(h.state.recognitionError, 'Provider offline');
  h.engine.retry(); await settled();
  assert.equal(h.calls[0].audio, h.calls[1].audio, 'Retry sends the exact retained final recording');
  assert.equal(h.state.recognitionError, '');
  assert.equal(h.options.answer, 'Em dùng PostgreSQL.'); h.engine.stop();
}
{
  const h = harness(({ phase }) => accepted(phase));
  h.options.session = { pending_turn: { requires_code: true } };
  h.engine.setAuto(true);
  h.feed(0.5); h.feed(1.2, 0); await settled();
  assert.equal(h.state.countdown, false, 'A written-code turn waits for the explicit submit button');
  h.engine.stop();
}
{
  const h = harness(({ phase }) => accepted(phase));
  h.options.session = { pending_turn: { mode: 'CODING', requires_code: false } };
  h.engine.setAuto(true);
  h.feed(0.5); h.feed(1.2, 0); await settled();
  assert.equal(h.state.countdown, false, 'A CODING turn without requires_code still suppresses auto-submit while coding');
  h.engine.stop();
}
{
  const question = 'Đầu vào có thể rỗng không ạ.';
  let spokenText = question;
  const h = harness(({ phase }) => accepted(phase, spokenText));
  const pending = { turn_id: 't', mode: 'CODING', requires_code: true };
  h.options.session = { session_id: 's', state_version: 1, pending_turn: pending };
  h.engine.setAuto(true);
  h.engine.announcedTurn = 't';
  h.engine.context.resume = async () => {};
  h.engine.player = { stop() {}, close() {}, async play() {} };
  h.engine.ready = true;
  const submitted = [], spoken = [];
  h.options.submit = async (text, code, automatic) => {
    submitted.push({ text, code, automatic });
    return { intent: 'CLARIFICATION', session: {
      ...h.options.session, state_version: 2,
      pending_turn: { ...pending, clarifications: [{ kind: 'CLARIFY_PROMPT', question, answer: 'Đầu vào có thể rỗng.' }] },
    } };
  };
  globalThis.__recognizer.speech = async (_id, turn) => {
    spoken.push(turn);
    return new Response(new Uint8Array(2));
  };
  h.feed(0.5); h.feed(1.2, 0); await settled();
  assert.ok(h.engine.timer, 'A coding question schedules intent classification without auto-grading');
  await new Promise(resolve => setTimeout(resolve, 840));
  h.options.session = { ...h.options.session, state_version: 2,
    pending_turn: { ...pending, clarifications: [{ kind: 'CLARIFY_PROMPT', question, answer: 'Đầu vào có thể rỗng.' }] } };
  h.engine.sync(); await settled();
  assert.deepEqual(submitted, [{ text: question, code: undefined, automatic: true }]);
  assert.deepEqual(spoken, [{ turn_id: 't', expected_state_version: 2, clarification: true }]);
  assert.equal(h.options.answer, '', 'The submitted clarification is removed from the draft');
  spokenText = 'Em sẽ kiểm tra độ dài của mảng.';
  h.feed(0.5); h.feed(1.2, 0); await settled();
  assert.equal(h.options.answer, spokenText, 'The next voice answer only contains the new recording');
  assert.equal(h.state.countdown, false, 'A spoken explanation for the same coding turn still waits for source code');
  h.engine.stop();
}
{
  let release;
  const h = harness(() => new Promise(resolve => { release = resolve; }));
  h.feed(4.5); await settled();
  h.engine.stop(); release(accepted('preview', 'stale result')); await settled();
  assert.equal(h.options.answer, '', 'A late result after disposal cannot mutate the answer');
  assert.notEqual(h.state.captions, 'stale result');
}
{
  const h = harness(({ phase }) => { if (phase === 'preview') throw new Error('Preview offline'); return accepted(phase); });
  h.feed(4.5); await settled(); h.feed(1.2, 0); await settled();
  assert.equal(h.options.answer, 'Em dùng PostgreSQL.', 'Preview failure cannot lose the contextual audio');
  assert.ok(!h.state.recognitionError, 'Preview failure does not require retry'); h.engine.stop();
}
{
  const h = harness(({ phase }) => accepted(phase));
  h.feed(52); h.feed(1.2, 0); await settled();
  const finals = h.calls.filter(call => call.phase === 'final');
  assert.equal(finals.length, 3, 'Long speech has bounded contextual windows');
  assert.equal(finals.reduce((sum, call) => sum + Buffer.from(call.audio, 'base64').readUInt32LE(40), 0), 52 * 32000,
    'No speech frame is dropped or duplicated; the silence-only tail is not submitted');
  h.engine.stop();
}
{
  let previewSignal = null;
  const h = harness(({ phase, signal }) => {
    if (phase === 'preview') {
      previewSignal = signal;
      return new Promise((_, reject) => {
        signal.addEventListener('abort', () => reject(new Error('Preview aborted for final')), { once: true });
      });
    }
    return accepted(phase, 'Câu trả lời cuối cùng nhanh.');
  });
  h.feed(4.5); await settled();
  assert.equal(previewSignal?.aborted, false, 'Preview request is initially in-flight');
  h.feed(1.2, 0); await settled();
  assert.equal(previewSignal?.aborted, true, 'Stopping speech aborts in-flight preview immediately');
  assert.equal(h.options.answer, 'Câu trả lời cuối cùng nhanh.');
  assert.equal(h.engine.canSubmit(), true);
  h.engine.stop();
}
{
  const h = harness(({ phase }) => accepted(phase, 'Em dùng B-Tree index.'));
  h.options.session = { session_id: 's', state_version: 1, pending_turn: { turn_id: 't', mode: 'TECHNICAL_EXPLANATION' } };
  h.engine.player = { stop() {}, close() {} };
  h.engine.ready = true;
  h.engine.announcedTurn = 't';
  h.feed(0.5); h.feed(1.2, 0); await settled();
  assert.equal(h.options.answer, 'Em dùng B-Tree index.');
  // Clarify/Hint bumps state_version on the same turn_id -> spoken draft must stay intact.
  h.options.session = { session_id: 's', state_version: 2, pending_turn: { turn_id: 't', mode: 'TECHNICAL_EXPLANATION' } };
  h.engine.sync();
  assert.equal(h.options.answer, 'Em dùng B-Tree index.', 'Clarify version bump on same turn must not wipe spoken draft');
  assert.equal(h.engine.turn.expected_state_version, 2);
  // Explicit clearDraft resets the spoken answer cleanly.
  h.engine.clearDraft();
  assert.equal(h.options.answer, '');
  assert.equal(h.state.captions, '');
  h.engine.stop();
}
{
  const submitted = [];
  const h = harness(({ phase }) => accepted(phase, 'Em dùng connection pool.'));
  h.options.submit = async (text) => { submitted.push(text); return { session: { session_id: 's' }, intent: 'ANSWER' }; };
  h.feed(0.6); // Still actively speaking; no 1.2s silence yet.
  h.engine.flushAndSubmit();
  await settled();
  assert.equal(submitted.length, 1, 'flushAndSubmit immediately finalizes speech and submits without waiting for silence/countdown');
  assert.equal(submitted[0], 'Em dùng connection pool.');
  h.engine.stop();
}
{
  // Backchanneling filler plays on QUEUED and chains seamlessly into the next question without calling player.stop().
  let releaseFiller;
  const played = [];
  let stops = 0;
  const h = harness(({ phase }) => accepted(phase));
  globalThis.__recognizer.speech = async () => new Response(new Uint8Array(3200), {
    headers: { 'Content-Type': 'audio/pcm', 'X-Audio-Format': 'pcm', 'X-Audio-Sample-Rate': '16000', 'X-Audio-Cached': 'hit' },
  });
  h.engine.context = { sampleRate: 16000, resume: async () => {}, close: async () => {} };
  h.engine.player = {
    async play(resp) {
      const marker = resp.headers.get('X-Audio-Sample-Rate');
      played.push(marker);
      if (marker === '24000') await new Promise(resolve => { releaseFiller = resolve; });
    },
    stop() { stops++; },
    close() {},
  };
  h.engine.ready = true;
  h.engine.ackWarmed = true;
  h.engine.ackCache.set('ANSWER_ACK_1', { bytes: new Uint8Array(3200), sampleRate: '24000', format: 'pcm' });
  h.options.session = { session_id: 's', state_version: 2, is_finished: false, pending_turn: null,
    submission: { status: 'QUEUED', turn_id: 't1', candidate_response: 'Em dùng index.', received_at: new Date().toISOString() } };
  h.engine.sync();
  await settled();
  assert.deepEqual(played, ['24000'], 'Cached filler plays immediately while grading is QUEUED');
  const stopsBeforeChain = stops;
  // Next question arrives while filler is still finishing -> must chain without calling player.stop()!
  h.options.session = { session_id: 's', state_version: 3, is_finished: false,
    pending_turn: { turn_id: 't2', mode: 'TECHNICAL_EXPLANATION', question: 'Câu 2?' } };
  h.engine.sync();
  await settled();
  assert.equal(stops, stopsBeforeChain, 'Chaining next question after filler must not abruptly clear buffer mid-filler');
  releaseFiller();
  await settled();
  assert.deepEqual(played, ['24000', '16000'], 'Real next question plays immediately after filler finishes');
  h.engine.stop();
}
{
  // Transient 429/503 on final STT retries once automatically before pausing the microphone.
  let attempts = 0;
  const h = harness(({ phase }) => {
    attempts++;
    if (attempts === 1) {
      const error = new Error('Rate limited');
      error.response = { status: 429 };
      throw error;
    }
    return accepted(phase, 'Em dùng B-Tree index.');
  });
  h.feed(0.5); h.feed(1.2, 0);
  await new Promise(resolve => setTimeout(resolve, 900));
  await settled();
  assert.equal(attempts, 2, 'Transient 429 final STT retries once automatically');
  assert.equal(h.options.answer, 'Em dùng B-Tree index.');
  assert.ok(!h.state.recognitionError);
  assert.equal(h.engine.canSubmit(), true);
  h.engine.stop();
}
{
  // Silent/noise 422 on final STT drops the empty segment without locking/pausing the microphone.
  const h = harness(() => {
    const error = new Error('Âm thanh quá nhỏ');
    error.response = { status: 422 };
    throw error;
  });
  h.feed(0.5); h.feed(1.2, 0); await settled();
  assert.equal(h.options.answer, '');
  assert.ok(!h.state.recognitionError, 'Quiet 422 noise burst does not raise a blocking recognition error');
  assert.equal(h.engine.canSubmit(), true);
  h.engine.stop();
}
{
  // Real turn feedback plays immediately during awaiting_question and chains seamlessly into the next question with skipFeedback=true.
  let releaseFeedback;
  const played = [];
  const speechCalls = [];
  const feedbackCalls = [];
  let stops = 0;
  const h = harness(({ phase }) => accepted(phase));
  globalThis.__recognizer.feedbackSpeech = async (id, turnId) => {
    feedbackCalls.push({ id, turnId });
    return new Response(new Uint8Array(3200), {
      headers: { 'Content-Type': 'audio/pcm', 'X-Audio-Format': 'pcm', 'X-Audio-Sample-Rate': '44100', 'X-Audio-Cached': 'hit' },
    });
  };
  globalThis.__recognizer.speech = async (id, turn, _signal, skipFeedback) => {
    speechCalls.push({ id, turnId: turn.turn_id, skipFeedback });
    return new Response(new Uint8Array(3200), {
      headers: { 'Content-Type': 'audio/pcm', 'X-Audio-Format': 'pcm', 'X-Audio-Sample-Rate': '16000', 'X-Audio-Cached': 'hit' },
    });
  };
  h.engine.context = { sampleRate: 16000, resume: async () => {}, close: async () => {} };
  h.engine.player = {
    async play(resp) {
      const marker = resp.headers.get('X-Audio-Sample-Rate');
      played.push(marker);
      if (marker === '44100') await new Promise(resolve => { releaseFeedback = resolve; });
    },
    stop() { stops++; },
    close() {},
  };
  h.engine.ready = true;
  h.engine.turn = null;
  h.options.session = {
    session_id: 's', state_version: 2, is_finished: false, awaiting_question: true, pending_turn: null,
    turns: [{ turn_id: 't1', feedback: 'Cách bạn phân tích transaction rất rõ ràng.' }],
  };
  h.engine.sync();
  await settled();
  assert.deepEqual(feedbackCalls, [{ id: 's', turnId: 't1' }], 'Turn feedback speech starts immediately while awaiting next question');
  assert.deepEqual(played, ['44100']);
  const stopsBeforeQuestion = stops;
  h.options.session = {
    session_id: 's', state_version: 3, is_finished: false, awaiting_question: false,
    turns: [{ turn_id: 't1', feedback: 'Cách bạn phân tích transaction rất rõ ràng.' }],
    pending_turn: { turn_id: 't2', mode: 'TECHNICAL_EXPLANATION', question: 'Câu 2?' },
  };
  h.engine.sync();
  await settled();
  assert.equal(stops, stopsBeforeQuestion, 'Next question arrival must not interrupt in-flight turn feedback');
  assert.deepEqual(speechCalls, [{ id: 's', turnId: 't2', skipFeedback: true }], 'Next question TTS requests skipFeedback=true to avoid repeating spoken feedback');
  releaseFeedback();
  await settled();
  assert.deepEqual(played, ['44100', '16000'], 'Next question plays immediately after turn feedback finishes');
  delete globalThis.__recognizer.feedbackSpeech;
  h.engine.stop();
}
console.log('PASS: provisional/final isolation, contextual audio, review gate, pause flush, retry, cancellation and long speech.');
