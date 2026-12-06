'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { conversationPhase, isCodeTurn, type PendingTurn } from '@/services/evidenceInterview';
import { useEvidenceVoice } from './useEvidenceVoice';
import { useCandidateCamera } from './useCandidateCamera';
import { useFullscreen } from './useFullscreen';
import { buildVoiceChatMessages } from '@/components/features/interview/voiceChatMessages';
import type { InterviewController } from '@/components/features/interview/EvidenceTextInterview';

const DEFAULT_INTERVIEWER_NAME = 'Minh';
const DEFAULT_INTERVIEWER_ROLE = 'Người phỏng vấn AI';
const DEFAULT_POSITION_TITLE = 'Vị trí ứng tuyển';

export function useVoiceInterviewRoom(interview: InterviewController, suspended: boolean) {
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [typing, setTypingState] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [avatarCloseupZoom, setAvatarCloseupZoom] = useState(false);
  const [dismissedCodeTurnId, setDismissedCodeTurnId] = useState('');
  const [seenAiKey, setSeenAiKey] = useState('');

  const { session, busy } = interview;
  const phase = conversationPhase(session);
  const presenting = phase === 'OPENING' || phase === 'CLOSING';
  const pendingTurn = session?.pending_turn ?? null;
  const pendingTurnId = pendingTurn?.turn_id ?? '';
  const pendingStarterCode = pendingTurn?.coding_spec?.starter_code ?? '';
  const [rememberedPending, setRememberedPending] = useState<{ sessionId: string; turn: PendingTurn } | null>(null);
  if (session && pendingTurn && (rememberedPending?.sessionId !== session.session_id || rememberedPending.turn !== pendingTurn)) {
    setRememberedPending({ sessionId: session.session_id, turn: pendingTurn });
  }
  const fallbackPendingTurn = session && rememberedPending?.sessionId === session.session_id ? rememberedPending.turn : null;

  const [codeDraft, setCodeDraft] = useState<{ turnId: string; code: string }>({
    turnId: pendingTurnId,
    code: pendingStarterCode,
  });
  const code = codeDraft.turnId === pendingTurnId ? codeDraft.code : pendingStarterCode;
  const setCode = (nextCode: string) => setCodeDraft({ turnId: pendingTurnId, code: nextCode });
  const hasCodeEditor = Boolean(phase === 'INTERVIEW' && !session?.awaiting_question && isCodeTurn(pendingTurn));

  const videoRef = useRef<HTMLVideoElement>(null);
  const audioRef = useRef<HTMLAudioElement>(null);
  const chatScrollRef = useRef<HTMLDivElement>(null);

  const camera = useCandidateCamera();
  const fullscreen = useFullscreen();
  const voice = useEvidenceVoice({
    id: session?.session_id || '',
    session,
    busy,
    answer: interview.answer,
    setAnswer: interview.setAnswer,
    submit: interview.submit,
    prefetchCandidateIntent: interview.prefetchCandidateIntent,
    nextConversation: () => interview.converse('NEXT'),
    suspended: suspended || typing,
    videoRef,
    audioRef,
  });

  const turnId = session?.pending_turn?.turn_id || session?.conversation?.message.message_id || '';
  const [typedDraft, setTypedDraft] = useState<{ turnId: string; text: string }>();
  const typedAnswer = typedDraft && typedDraft.turnId === turnId ? typedDraft.text : interview.answer;
  const answer = typing ? typedAnswer : interview.answer;

  const previous = session?.submission?.candidate_response || session?.turns.at(-1)?.answer || session?.conversation?.introduction || '';
  const caption = voice.captions || interview.answer || (!voice.listening && !voice.transcribing && !voice.retryAvailable ? previous : '');

  const chatMessages = useMemo(
    () => buildVoiceChatMessages(session, fallbackPendingTurn),
    [session, fallbackPendingTurn],
  );
  const latestMessage = chatMessages.at(-1);
  const latestAiMessageId = useMemo(() => {
    for (let i = chatMessages.length - 1; i >= 0; i--) {
      if (chatMessages[i].sender === 'AI') return chatMessages[i].id;
    }
    return '';
  }, [chatMessages]);

  const effectiveChatOpen = chatOpen || (hasCodeEditor && dismissedCodeTurnId !== pendingTurnId);
  const hasUnreadChat = !effectiveChatOpen && Boolean(latestAiMessageId) && seenAiKey !== latestAiMessageId;

  const openChat = useCallback(() => {
    setChatOpen(true);
    setDismissedCodeTurnId('');
    if (latestAiMessageId) setSeenAiKey(latestAiMessageId);
  }, [latestAiMessageId]);

  const closeChat = useCallback(() => {
    setChatOpen(false);
    if (hasCodeEditor && pendingTurnId) setDismissedCodeTurnId(pendingTurnId);
    if (latestAiMessageId) setSeenAiKey(latestAiMessageId);
  }, [hasCodeEditor, latestAiMessageId, pendingTurnId]);

  const toggleChat = useCallback(() => {
    if (effectiveChatOpen) closeChat();
    else openChat();
  }, [closeChat, effectiveChatOpen, openChat]);

  const setTyping = useCallback((nextTyping: boolean) => {
    setTypingState(nextTyping);
    if (nextTyping) openChat();
  }, [openChat]);

  const { autoStart: autoStartCamera, stop: stopCamera } = camera;

  const startCall = useCallback(() => {
    void autoStartCamera();
    return voice.enable();
  }, [autoStartCamera, voice]);

  useEffect(() => {
    if (session?.is_finished && phase === 'FINISHED') {
      stopCamera();
    }
  }, [phase, session?.is_finished, stopCamera]);

  useEffect(() => {
    if (!effectiveChatOpen) return;
    const container = chatScrollRef.current;
    if (container) container.scrollTop = container.scrollHeight;
  }, [effectiveChatOpen, chatMessages.length, latestMessage?.id, latestMessage?.statusTag, caption, session?.awaiting_question]);

  const grading = session?.submission?.status === 'QUEUED' && !session.is_finished;
  const status = voice.speaking && session?.awaiting_question ? 'Người phỏng vấn đang nhận xét…'
    : grading ? 'Đang chấm câu trả lời…'
    : session?.awaiting_question ? (session.turns.length ? 'Đang chuẩn bị câu hỏi tiếp theo…' : 'Đang chuẩn bị câu hỏi đầu tiên…')
    : interview.clarifying ? 'Người phỏng vấn đang làm rõ đề bài…'
    : interview.classifying ? 'Người phỏng vấn đang xem nội dung…'
    : typing ? 'Đang dùng chế độ văn bản'
    : voice.starting ? 'Đang kết nối cuộc gọi…'
    : !voice.enabled ? 'Sẵn sàng vào cuộc gọi'
    : busy ? 'Đang chuẩn bị câu hỏi tiếp theo…'
    : voice.listening ? 'Đang nghe bạn…'
    : voice.transcribing ? 'Đang nhận diện lời nói…'
    : voice.retryAvailable ? 'Chưa nhận diện được lời nói'
    : voice.speaking ? 'Người phỏng vấn đang nói'
    : voice.loadingSpeech ? 'Đang chuẩn bị giọng đọc…'
    : voice.paused ? 'Micro đang tắt'
    : presenting ? 'Đang trò chuyện'
    : 'Đến lượt bạn trả lời';

  const interviewerName = session?.conversation?.opening.interviewer_name?.trim() || DEFAULT_INTERVIEWER_NAME;
  const interviewerRole = DEFAULT_INTERVIEWER_ROLE;
  const positionTitle = interview.metadata?.roleTitle?.trim()
    || interview.metadata?.applicationProfileTitle?.trim()
    || DEFAULT_POSITION_TITLE;
  const companyName = interview.metadata?.applicationProfileCompany?.trim()
    || session?.conversation?.opening.company?.trim()
    || '';

  return {
    interview,
    session,
    phase,
    busy,
    presenting,
    voice,
    camera,
    fullscreen,
    avatarCloseupZoom,
    setAvatarCloseupZoom,
    videoRef,
    audioRef,
    chatScrollRef,
    chatMessages,
    chatOpen: effectiveChatOpen,
    hasUnreadChat,
    openChat,
    closeChat,
    toggleChat,
    startCall,
    settingsOpen,
    setSettingsOpen,
    code,
    setCode,
    hasCodeEditor,
    status,
    caption,
    typing,
    setTyping,
    answer,
    setTypedAnswer: (text: string) => setTypedDraft({ turnId, text }),
    interviewerName,
    interviewerRole,
    positionTitle,
    companyName,
    submit: async (text: string, submittedCode?: string) => {
      if (!typing) return voice.listening ? voice.flushAndSubmit(submittedCode) : voice.submit(text, submittedCode);
      const result = await interview.submit(text, submittedCode);
      if (result?.intent === 'CLARIFICATION' || result?.intent === 'OFF_TOPIC') setTypedDraft({ turnId, text: '' });
      return result;
    },
    sent: !voice.captions && !interview.answer && Boolean(caption),
    question: phase === 'INTERVIEW' ? session?.pending_turn?.question || '' : session?.conversation?.message.text || '',
    introduction: phase === 'INTERVIEW' ? session?.pending_turn?.introduction || '' : '',
    cannotSubmit: busy || presenting || Boolean(session?.awaiting_question || session?.submission)
      || (!typing && (voice.transcribing || voice.retryAvailable || Boolean(voice.review))),
    interrupt: () => { voice.interrupt(); if (presenting) void interview.converse('NEXT'); },
    skipIntroduction: () => { setSettingsOpen(false); voice.interrupt(); void interview.converse('SKIP_INTRODUCTION'); },
    continueConversation: () => { voice.interrupt(); void interview.converse('NEXT'); },
  };
}

export type VoiceInterviewRoom = ReturnType<typeof useVoiceInterviewRoom>;
