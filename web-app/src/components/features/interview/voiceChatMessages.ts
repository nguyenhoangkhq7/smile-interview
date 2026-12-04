import { skillLabel } from '@/components/features/applications/applicationUi';
import {
  conversationPhase,
  turnSkillId,
  type EvidenceSession,
  type EvidenceTurn,
  type PendingTurn,
  type SubmissionTurn,
  type TurnClarification,
} from '@/services/evidenceInterview';
import { modeLabels } from './EvidenceSetup';

export type VoiceChatSender = 'AI' | 'CANDIDATE';

export interface VoiceChatMessage {
  id: string;
  sender: VoiceChatSender;
  label: string;
  body: string;
  intro?: string;
  code?: string;
  statusTag?: string;
  isCurrentQuestion?: boolean;
}

function turnHeaderLabel(
  session: EvidenceSession,
  turn: { objective_id?: string; mode?: EvidenceTurn['mode'] },
  index: number,
): string {
  const skill = turn.objective_id ? skillLabel(turnSkillId(session, { objective_id: turn.objective_id })) : '';
  const mode = turn.mode ? modeLabels[turn.mode] : '';
  const parts = [`Câu ${index}`];
  if (skill) parts.push(skill);
  if (mode) parts.push(mode);
  return parts.join(' · ');
}

function stripDuplicateFeedback(intro: string, feedback: string): string {
  const cleanIntro = intro.trim();
  const cleanFeedback = feedback.trim();
  if (!cleanIntro || !cleanFeedback) return cleanIntro;
  if (cleanIntro === cleanFeedback) return '';
  if (cleanIntro.startsWith(cleanFeedback)) {
    return cleanIntro.slice(cleanFeedback.length).trimStart();
  }
  return cleanIntro;
}

function shouldShowTurnFeedback(
  session: EvidenceSession,
  turn: EvidenceTurn,
  isLastTurn: boolean,
  phase: ReturnType<typeof conversationPhase>,
): boolean {
  const feedback = turn.feedback?.trim() || '';
  if (!feedback) return false;
  if (!isLastTurn) return true;
  if (phase === 'CLOSING') {
    const closingText = session.conversation?.message.text?.trim() || '';
    if (closingText && closingText === feedback) return false;
  }
  return true;
}

function clarificationMessages(turn: { turn_id: string; clarifications?: TurnClarification[] }): VoiceChatMessage[] {
  return (turn.clarifications ?? []).flatMap((item, index) => {
    const id = `clarify-${turn.turn_id}-${index}`;
    const reply: VoiceChatMessage = { id, sender: 'AI', label: item.kind === 'HINT' ? 'Gợi ý' : 'Làm rõ đề bài', body: item.answer };
    if (!item.question.trim()) return [reply];
    return [{ id: `${id}-question`, sender: 'CANDIDATE', label: 'Hỏi làm rõ', body: item.question }, reply];
  });
}

function submissionStatusTag(status: NonNullable<EvidenceSession['submission']>['status']): string {
  if (status === 'QUEUED') return 'Đang chấm…';
  if (status === 'FAILED') return 'Chưa chấm được';
  return 'Chưa chấm';
}

function resolveSubmissionTurn(
  submission: NonNullable<EvidenceSession['submission']>,
  fallbackPendingTurn?: PendingTurn | null,
): SubmissionTurn | PendingTurn | null {
  if (submission.turn?.question?.trim()) return submission.turn;
  if (fallbackPendingTurn?.turn_id === submission.turn_id && fallbackPendingTurn.question?.trim()) {
    return fallbackPendingTurn;
  }
  return submission.turn ?? null;
}

export function buildVoiceChatMessages(
  session: EvidenceSession | null,
  fallbackPendingTurn?: PendingTurn | null,
): VoiceChatMessage[] {
  if (!session) return [];
  const messages: VoiceChatMessage[] = [];
  const phase = conversationPhase(session);
  const conversation = session.conversation;

  if (conversation) {
    const openingText = conversation.opening_text?.trim() || '';
    if (phase === 'OPENING' || phase === 'SELF_INTRODUCTION') {
      const activeOpening = conversation.message.text?.trim() || openingText;
      if (activeOpening) {
        messages.push({
          id: `opening-${conversation.message.message_id}`,
          sender: 'AI',
          label: 'Mở đầu',
          body: activeOpening,
          isCurrentQuestion: true,
        });
      }
      return messages;
    }

    if (openingText) {
      messages.push({
        id: 'opening-greeting',
        sender: 'AI',
        label: 'Mở đầu',
        body: openingText,
      });
    }
    if (conversation.introduction?.trim()) {
      messages.push({
        id: 'candidate-introduction',
        sender: 'CANDIDATE',
        label: 'Giới thiệu bản thân',
        body: conversation.introduction.trim(),
        statusTag: 'Đã gửi',
      });
    }
  }

  session.turns.forEach((turn, idx) => {
    const turnNumber = idx + 1;
    const isLastTurn = idx === session.turns.length - 1;
    messages.push({
      id: `turn-q-${turn.turn_id}`,
      sender: 'AI',
      label: turnHeaderLabel(session, turn, turnNumber),
      body: turn.question,
    });
    messages.push(...clarificationMessages(turn));
    const answerBody = turn.answer?.trim() || '';
    const answerCode = turn.submitted_code?.trim() || '';
    if (answerBody || answerCode) {
      messages.push({
        id: `turn-a-${turn.turn_id}`,
        sender: 'CANDIDATE',
        label: `Câu trả lời ${turnNumber}`,
        body: answerBody,
        code: answerCode || undefined,
        statusTag: 'Đã gửi',
      });
    }
    if (shouldShowTurnFeedback(session, turn, isLastTurn, phase)) {
      messages.push({
        id: `turn-fb-${turn.turn_id}`,
        sender: 'AI',
        label: 'Nhận xét',
        body: turn.feedback!.trim(),
      });
    }
  });

  const submission = session.submission;
  const hasVisibleSubmission = Boolean(
    submission
    && !session.turns.some(turn => turn.turn_id === submission.turn_id)
    && (submission.status !== 'QUEUED' || !session.is_finished),
  );
  if (submission && hasVisibleSubmission) {
    const turnNumber = session.turns.length + 1;
    const submissionTurn = resolveSubmissionTurn(submission, fallbackPendingTurn);
    if (submissionTurn?.question?.trim() && session.pending_turn?.turn_id !== submission.turn_id) {
      const lastFeedback = session.turns.at(-1)?.feedback?.trim() || '';
      const bridgeOnly = stripDuplicateFeedback(submissionTurn.introduction || '', lastFeedback);
      messages.push({
        id: `turn-q-${submission.turn_id}`,
        sender: 'AI',
        label: turnHeaderLabel(session, submissionTurn, turnNumber),
        intro: bridgeOnly || undefined,
        body: submissionTurn.question,
      });
      messages.push(...clarificationMessages({ turn_id: submission.turn_id, clarifications: submissionTurn.clarifications }));
    }
    const queuedText = submission.candidate_response?.trim() || '';
    const queuedCode = submission.submitted_code?.trim() || '';
    if (queuedText || queuedCode) {
      messages.push({
        id: `turn-a-${submission.turn_id}`,
        sender: 'CANDIDATE',
        label: `Câu trả lời ${turnNumber}`,
        body: queuedText,
        code: queuedCode || undefined,
        statusTag: submissionStatusTag(submission.status),
      });
    }
  }

  if (phase === 'INTERVIEW' && session.pending_turn) {
    const pending = session.pending_turn;
    const lastFeedback = session.turns.at(-1)?.feedback?.trim() || '';
    const bridgeOnly = stripDuplicateFeedback(pending.introduction || '', lastFeedback);
    messages.push({
      id: `turn-q-${pending.turn_id}`,
      sender: 'AI',
      label: turnHeaderLabel(session, pending, session.turns.length + 1),
      intro: bridgeOnly || undefined,
      body: pending.question,
      isCurrentQuestion: true,
    });
    messages.push(...clarificationMessages(pending));
  } else if (phase === 'CLOSING' && conversation?.message.text?.trim()) {
    messages.push({
      id: `closing-${conversation.message.message_id}`,
      sender: 'AI',
      label: 'Kết thúc buổi phỏng vấn',
      body: conversation.message.text.trim(),
      isCurrentQuestion: true,
    });
  }

  return messages;
}
