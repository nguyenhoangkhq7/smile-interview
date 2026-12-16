'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { toast } from 'sonner';
import { historyService, SessionHistoryItem } from '@/services/historyService';
import { AnswerRequest, CandidateInputResult, CandidateIntent, CandidateIntentRequest, ClarifyKind, ClarifyRequest, CodingLanguage, ConversationAction, ConversationRequest, EvidenceSession, InterviewStartConfig, NextQuestionRequest, conversationPhase, evidenceInterview, inputNotices, interviewError, isCodeTurn } from '@/services/evidenceInterview';

const EXPIRY_RETRY_DELAY_MS = 5000;

function intentRequest(session: EvidenceSession | null, response: string, code?: string): CandidateIntentRequest | null {
  const pending = session?.pending_turn;
  if (!session || !pending || session.is_finished || session.submission || !response.trim()) return null;
  return {
    turn_id: pending.turn_id,
    expected_state_version: session.state_version,
    candidate_response: response,
    has_submitted_code: Boolean(code?.trim() && code.trim() !== pending.coding_spec?.starter_code?.trim()),
  };
}

function intentRequestKey(id: string, request: CandidateIntentRequest) {
  return JSON.stringify([id, request]);
}

export function useEvidenceInterview(id: string, readOnly = false) {
  const [session, setSession] = useState<EvidenceSession | null>(null);
  const [metadata, setMetadata] = useState<SessionHistoryItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [legacy, setLegacy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [clarifying, setClarifying] = useState(false);
  const [classifying, setClassifying] = useState(false);
  const [error, setError] = useState('');
  const [unavailableRound, setUnavailableRound] = useState<InterviewStartConfig>();
  const [answer, setAnswer] = useState('');
  const [secondsLeft, setSecondsLeft] = useState(0);
  const retry = useRef<AnswerRequest | null>(null);
  const clarificationRetry = useRef<ClarifyRequest | null>(null);
  const prefetchedIntent = useRef<{ key: string; result: Promise<CandidateIntent>; signal: AbortSignal } | null>(null);
  const stopRequest = useRef<{ id: string; version: number } | null>(null);
  const inFlight = useRef(false);
  const conversationRetry = useRef<ConversationRequest | null>(null);
  const questionRetry = useRef<NextQuestionRequest | null>(null);
  const automaticQuestion = useRef('');

  const reload = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const current = await evidenceInterview.get(id);
      setSession(current);
      const previous = await historyService.getSessionById(id).catch(cause => {
        if (!current) throw cause;
        return null;
      });
      setMetadata(previous);
      setLegacy(false);
      if (!current) {
        if (!previous) throw new Error('Không tìm thấy phiên phỏng vấn.');
        setLegacy(readOnly || Boolean(previous.questions.length));
      }
      if (current?.pending_turn?.turn_id !== retry.current?.turn_id) retry.current = null;
    } catch (cause) { setError(interviewError(cause)); }
    finally { setLoading(false); }
  }, [id, readOnly]);

  useEffect(() => { void reload(); }, [reload]);

  const recovering = Boolean(session?.is_finished && session.pending_evaluations);
  const gradingVersion = session?.submission?.status === 'QUEUED' || recovering ? session?.state_version ?? null : null;
  useEffect(() => {
    if (gradingVersion === null) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const delays = recovering ? [5000, 10000, 15000, 30000, 60000] : [300, 400, 500, 500, 750, 1000, 1500];
    let attempt = 0;
    async function poll() {
      try {
        const current = await evidenceInterview.get(id);
        if (cancelled) return;
        if (current && current.state_version >= gradingVersion!) {
          setError('');
          setSession(previous => previous && previous.state_version > current.state_version ? previous : current);
          if (current.submission?.status !== 'QUEUED' && !(current.is_finished && current.pending_evaluations)) return;
        }
      } catch (cause) {
        if (!cancelled && !recovering) setError(interviewError(cause));
      }
      if (!cancelled) {
        attempt++;
        timer = setTimeout(poll, delays[Math.min(attempt, delays.length - 1)]);
      }
    }
    timer = setTimeout(poll, delays[0]);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [id, gradingVersion, recovering]);

  const run = useCallback(async (operation: () => Promise<EvidenceSession>, starting?: InterviewStartConfig) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true); setError('');
    try { const next = await operation(); setSession(next); return next; }
    catch (cause) {
      const message = interviewError(cause);
      // A new profile may only finish building its blueprint during the first start.
      if (starting?.focused_question_mode && starting.focused_question_mode !== 'BEHAVIORAL'
        && axios.isAxiosError(cause) && cause.response?.status === 422
        && message.startsWith('Không có mục tiêu phù hợp dạng phỏng vấn đã chọn')) {
        setUnavailableRound(starting);
        return null;
      }
      setError(message);
      toast.error(message);
      return null;
    }
    finally { inFlight.current = false; setBusy(false); }
  }, []);

  const start = (config: InterviewStartConfig) => run(() => evidenceInterview.start(id, config), config);
  const converse = useCallback((action: ConversationAction, introduction = '') => run(async () => {
    if (!session?.conversation) throw new Error('Chưa có lượt hội thoại.');
    const previous = conversationRetry.current;
    const messageId = session.conversation.message.message_id;
    if (!previous || previous.action !== action || previous.introduction !== introduction
        || previous.expected_state_version !== session.state_version || previous.message_id !== messageId) {
      conversationRetry.current = { request_id: crypto.randomUUID(), message_id: messageId,
        expected_state_version: session.state_version, action, introduction };
    }
    const next = await evidenceInterview.converse(id, conversationRetry.current!);
    conversationRetry.current = null; setAnswer('');
    return next;
  }), [id, run, session]);
  const requestClarification = useCallback(async (kind: ClarifyKind, candidateQuestion = '') => {
    if (!session?.pending_turn) throw new Error('Không có câu hỏi đang mở để làm rõ.');
    const { turn_id } = session.pending_turn;
    const candidate_question = candidateQuestion.trim();
    const expected_state_version = session.state_version;
    const previous = clarificationRetry.current;
    if (previous?.turn_id !== turn_id || previous.expected_state_version !== expected_state_version
        || previous.kind !== kind || previous.candidate_question !== candidate_question) {
      clarificationRetry.current = { request_id: crypto.randomUUID(), turn_id, expected_state_version, kind, candidate_question };
    }
    setClarifying(true);
    try {
      const next = await evidenceInterview.clarify(id, clarificationRetry.current!);
      clarificationRetry.current = null;
      return next;
    } finally { setClarifying(false); }
  }, [id, session]);
  const clarify = (kind: ClarifyKind, question = '') => run(() => requestClarification(kind, question));

  const submitAnswer = async (response: string, code?: string) => {
    const turnId = session?.pending_turn?.turn_id || (session?.submission?.status === 'FAILED' && session.submission.turn_id);
    if (!session || !turnId || (!response.trim() && !code?.trim())) throw new Error('Hãy nhập câu trả lời.');
    const previous = retry.current;
    if (
      !previous
      || previous.candidate_response !== response
      || previous.submitted_code !== code
      || previous.turn_id !== turnId
      || previous.expected_state_version !== session.state_version
    ) {
      retry.current = { request_id: crypto.randomUUID(), turn_id: turnId,
        expected_state_version: session.state_version, candidate_response: response, submitted_code: code };
    }
    let next: EvidenceSession;
    try { next = await evidenceInterview.answer(id, retry.current!); }
    catch (cause) {
      const current = await evidenceInterview.get(id).catch(() => null);
      if (!current) throw cause;
      const saved = current.submission;
      const accepted = saved?.turn_id === turnId && saved.candidate_response === response && saved.submitted_code === code;
      const graded = current.turns.some(turn => turn.turn_id === turnId && (turn.submitted_code ?? undefined) === code
        && (code === undefined ? turn.answer : turn.transcript) === response);
      if (!accepted && !graded) throw cause;
      next = current;
    }
    retry.current = null; setAnswer('');
    return next;
  };

  const prefetchCandidateIntent = (response: string, signal: AbortSignal) => {
    if (inFlight.current || signal.aborted || conversationPhase(session) !== 'INTERVIEW') return;
    const request = intentRequest(session, response);
    if (!request) return;
    const result = evidenceInterview.candidateIntent(id, request, signal);
    prefetchedIntent.current = { key: intentRequestKey(id, request), result, signal };
    // Surface failures through the normal submit handler if the candidate sends this draft.
    void result.catch(() => {});
    signal.addEventListener('abort', () => {
      if (prefetchedIntent.current?.signal === signal) prefetchedIntent.current = null;
    }, { once: true });
  };

  const classify = async (request: CandidateIntentRequest, code?: string) => {
    const { turn_id, expected_state_version, candidate_response } = request;
    const previousClarification = clarificationRetry.current;
    if (previousClarification?.turn_id === turn_id && previousClarification.expected_state_version === expected_state_version
        && previousClarification.kind === 'CLARIFY_PROMPT' && previousClarification.candidate_question === candidate_response.trim()) {
      return 'CLARIFICATION';
    }
    const previousAnswer = retry.current;
    if (previousAnswer?.turn_id === turn_id && previousAnswer.expected_state_version === expected_state_version
        && previousAnswer.candidate_response === candidate_response && previousAnswer.submitted_code === code) {
      return 'ANSWER';
    }
    setClassifying(true);
    try {
      const prefetched = prefetchedIntent.current;
      prefetchedIntent.current = null;
      return await (prefetched && !prefetched.signal.aborted && prefetched.key === intentRequestKey(id, request)
        ? prefetched.result : evidenceInterview.candidateIntent(id, request));
    } finally { setClassifying(false); }
  };

  const submit = async (response = answer, code?: string, automatic = false): Promise<CandidateInputResult | null | undefined> => {
    if (conversationPhase(session) === 'SELF_INTRODUCTION') {
      const opening = await converse('SUBMIT_INTRODUCTION', response);
      return opening ? { session: opening } : opening;
    }
    let intent: CandidateIntent | undefined;
    const next = await run(async () => {
      const request = intentRequest(session, response, code);
      if (!session || !request) return submitAnswer(response, code);
      intent = await classify(request, code);
      if (intent === 'ANSWER') {
        return automatic && isCodeTurn(session.pending_turn) ? session : submitAnswer(response, code);
      }
      const updated = intent === 'CLARIFICATION' ? await requestClarification('CLARIFY_PROMPT', response) : session;
      if (intent === 'OFF_TOPIC' || intent === 'UNCERTAIN') toast.info(inputNotices[intent], { duration: 8000 });
      if (intent === 'CLARIFICATION') setAnswer(draft => draft.trim() === response.trim() ? '' : draft);
      return updated;
    });
    return next ? { session: next, intent } : next;
  };

  const loadNextQuestion = useCallback((codingLanguage?: CodingLanguage) => run(async () => {
    if (!session?.awaiting_question) throw new Error('Phiên không có câu hỏi đang chờ.');
    const version = session.state_version;
    if (questionRetry.current?.expected_state_version !== version || questionRetry.current.coding_language !== codingLanguage) {
      questionRetry.current = {
        request_id: crypto.randomUUID(), expected_state_version: version,
        ...(codingLanguage ? { coding_language: codingLanguage } : {}),
      };
    }
    try {
      const next = await evidenceInterview.nextQuestion(id, questionRetry.current);
      questionRetry.current = null;
      return next;
    } catch (cause) {
      if (!axios.isAxiosError(cause) || cause.response?.status !== 409) throw cause;
      const current = await evidenceInterview.get(id);
      if (!current || current.state_version <= version) throw cause;
      questionRetry.current = null;
      return current;
    }
  }), [id, run, session]);

  useEffect(() => {
    if (!session?.awaiting_question || session.coding_language_options?.length || loading || busy || readOnly || inFlight.current) return;
    const key = `${id}:${session.state_version}`;
    if (automaticQuestion.current === key || (session.paused_remaining_seconds == null && Date.parse(session.deadline_at) <= Date.now())) return;
    automaticQuestion.current = key;
    void loadNextQuestion();
  }, [id, session, loading, busy, readOnly, loadNextQuestion]);

  const stop = useCallback(() => run(async () => {
    if (!session) throw new Error('Phiên chưa bắt đầu.');
    if (stopRequest.current?.version !== session.state_version) {
      stopRequest.current = { id: crypto.randomUUID(), version: session.state_version };
    }
    let next: EvidenceSession;
    try { next = await evidenceInterview.stop(session, stopRequest.current.id); }
    catch (cause) {
      if (!axios.isAxiosError(cause) || cause.response?.status !== 409) throw cause;
      // Another tab or an answer may have committed first. Retry expiry with its version.
      const current = await evidenceInterview.get(id);
      if (!current) throw cause;
      next = current;
    }
    stopRequest.current = null;
    return next;
  }), [id, session, run]);

  useEffect(() => {
    if (!session || session.is_finished || readOnly) return;
    let nextAttemptAt = 0;
    const tick = () => {
      if (session.paused_remaining_seconds != null) {
        setSecondsLeft(Math.ceil(session.paused_remaining_seconds));
        return;
      }
      const now = Date.now();
      const phase = conversationPhase(session);
      const prelude = phase === 'OPENING' || phase === 'SELF_INTRODUCTION';
      const deadline = prelude ? session.conversation!.expires_at : session.deadline_at;
      const remaining = Math.max(0, Math.ceil((Date.parse(deadline) - now) / 1000));
      // Freeze visible countdown while waiting on AI so server-side latency compensation stays seamless.
      if (!inFlight.current) {
        setSecondsLeft(remaining);
      }
      // Earlier grading errors must never prevent expiry. Serialize with answer submission
      // and retry transient stop failures using the same idempotent request ID.
      if (!remaining && !inFlight.current && now >= nextAttemptAt) {
        nextAttemptAt = now + EXPIRY_RETRY_DELAY_MS;
        if (prelude) void converse('SKIP_INTRODUCTION');
        else void stop();
      }
    };
    tick();
    const interval = setInterval(tick, 1000);
    window.addEventListener('focus', tick);
    document.addEventListener('visibilitychange', tick);
    return () => {
      clearInterval(interval);
      window.removeEventListener('focus', tick);
      document.removeEventListener('visibilitychange', tick);
    };
  }, [session, stop, converse, readOnly]);

  const submitInability = () => run(() => submitAnswer('Em chưa làm được.'));
  return { session, metadata, loading, legacy, busy, clarifying, classifying, error, unavailableRound, answer, setAnswer, secondsLeft, reload, start, submit, submitInability, stop, converse, clarify, loadNextQuestion, prefetchCandidateIntent };
}
