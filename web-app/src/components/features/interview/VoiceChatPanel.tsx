'use client';

import type { KeyboardEvent } from 'react';
import { Check, Clock3, Keyboard, MessageSquare, RotateCcw, Send, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { MarkdownContent } from '@/components/common/MarkdownContent';
import type { VoiceInterviewRoom } from '@/hooks/useVoiceInterviewRoom';
import { turnSkillId } from '@/services/evidenceInterview';
import { InterviewCodeEditor } from './InterviewCodeEditor';
import type { VoiceChatMessage } from './voiceChatMessages';
import styles from './EvidenceVoiceInterview.module.css';

function VoiceCodeAnswer({ room }: { room: VoiceInterviewRoom }) {
  const pending = room.session?.pending_turn;
  const isPractice = room.session?.config.session_purpose === 'PRACTICE';
  if (!room.session || !pending) return null;
  const starterCode = (pending.coding_spec?.starter_code ?? '').trim();
  const hasCode = Boolean(room.code.trim());
  const hasEditedCode = Boolean(hasCode && (!starterCode || room.code.trim() !== starterCode));
  const canSubmit = hasEditedCode || (!pending.requires_code && Boolean(room.answer.trim()));

  return (
    <div id="voice-code-wrapper" className={styles.codeSection}>
      <p className={styles.codeSectionTitle}>Mã nguồn</p>
      <InterviewCodeEditor
        key={pending.turn_id}
        sessionId={room.session.session_id}
        turnId={pending.turn_id}
        value={room.code}
        onChange={room.setCode}
        codingSpec={pending.coding_spec}
        lockedLanguage={pending.coding_language}
        questionHint={`${turnSkillId(room.session, pending)} ${pending.question}`}
        disabled={room.busy}
        defaultAutocomplete={isPractice}
      />
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          disabled={!canSubmit || room.cannotSubmit}
          title={!canSubmit && Boolean(starterCode) ? 'Hãy chỉnh sửa mã nguồn trước khi nộp bài' : undefined}
          onClick={() => void room.submit(room.answer, hasCode ? room.code : undefined)}
        >
          Nộp bài
        </Button>
        {pending.requires_code && (
          <Button
            size="sm"
            variant="outline"
            disabled={room.cannotSubmit}
            onClick={() => void room.interview.submitInability()}
          >
            Chưa làm được
          </Button>
        )}
      </div>
    </div>
  );
}

function ChatMessageItem({
  message,
  interviewerName,
}: {
  message: VoiceChatMessage;
  interviewerName: string;
}) {
  const isAi = message.sender === 'AI';
  return (
    <article
      className={isAi ? styles.chatRowAi : styles.chatRowCandidate}
      data-sender={message.sender}
    >
      <div className={styles.chatMeta}>
        <span className={styles.chatAuthor}>{isAi ? interviewerName : 'Bạn'}</span>
        <span className={styles.chatLabel}>{message.label}</span>
        {message.statusTag && (
          <span className={styles.sentBadge}>
            {message.statusTag === 'Đã gửi' && <Check size={11} aria-hidden="true" />}
            {message.statusTag}
          </span>
        )}
      </div>
      <div
        className={isAi ? styles.chatBubbleAi : styles.chatBubbleCandidate}
        aria-label={message.isCurrentQuestion ? 'Nội dung câu hỏi' : undefined}
      >
        {message.intro && (
          <div className={styles.introduction}>
            <MarkdownContent content={message.intro} />
          </div>
        )}
        {isAi ? (
          <MarkdownContent content={message.body} />
        ) : (
          message.body && <p className={styles.candidateText}>{message.body}</p>
        )}
        {message.code && (
          <pre className={styles.chatCodeBlock}>
            <code>{message.code}</code>
          </pre>
        )}
      </div>
    </article>
  );
}

export function VoiceChatPanel({ room }: { room: VoiceInterviewRoom }) {
  const pending = room.session?.pending_turn ?? null;
  const awaiting = Boolean(room.session?.awaiting_question);
  const showLiveTranscript = Boolean(
    !room.typing && !room.presenting && !awaiting && !room.session?.submission,
  );
  const liveText = room.voice.captions || room.interview.answer;
  const hasLiveDraft = Boolean(liveText.trim());
  const canResetDraft = Boolean(
    showLiveTranscript && hasLiveDraft && !room.busy
    && !room.voice.listening && !room.voice.transcribing && !room.voice.review,
  );
  const canType = Boolean(
    room.typing && !room.presenting && !awaiting && !room.session?.submission,
  );
  const timeLeft = `${Math.floor(room.interview.secondsLeft / 60)}:${String(room.interview.secondsLeft % 60).padStart(2, '0')}`;

  const handleComposerKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && !room.cannotSubmit && room.answer.trim()) {
      event.preventDefault();
      void room.submit(room.answer);
    }
  };

  if (!room.chatOpen) return null;

  return (
    <>
      <div className={styles.chatBackdrop} aria-hidden="true" onClick={room.closeChat} />
      <aside
        className={styles.chatPanel}
        data-wide={room.hasCodeEditor || undefined}
        aria-label="Đoạn chat buổi phỏng vấn"
      >
        <header className={styles.chatHeader}>
          <div className={styles.chatHeaderTitle}>
            <MessageSquare size={16} aria-hidden="true" />
            <div>
              <h2>Đoạn chat</h2>
              {room.phase === 'INTERVIEW' && room.session && (
                <p className={styles.chatSubmeta}>
                  <span>{room.session.turns.length}/{room.session.config.max_questions} câu</span>
                  <span aria-hidden="true">·</span>
                  <Clock3 size={11} aria-hidden="true" />
                  <span>{timeLeft}</span>
                </p>
              )}
            </div>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-8"
            aria-label="Đóng đoạn chat"
            title="Ẩn đoạn chat"
            onClick={room.closeChat}
          >
            <X size={16} aria-hidden="true" />
          </Button>
        </header>

        <div
          ref={room.chatScrollRef}
          role="region"
          aria-label="Lịch sử câu hỏi và câu trả lời"
          tabIndex={0}
          className={styles.chatFeed}
        >
          {room.chatMessages.length > 0 ? (
            room.chatMessages.map(message => (
              <ChatMessageItem
                key={message.id}
                message={message}
                interviewerName={room.interviewerName}
              />
            ))
          ) : (
            <p className={styles.placeholder}>Câu hỏi của người phỏng vấn sẽ xuất hiện tại đây.</p>
          )}

          {awaiting && (
            <div className={styles.chatRowAi}>
              <div className={styles.chatMeta}>
                <span className={styles.chatAuthor}>{room.interviewerName}</span>
              </div>
              <div className={styles.typingBubble} role="status">
                <span>Đang chuẩn bị câu hỏi tiếp theo</span>
                <span className={styles.typingDots} aria-hidden="true">
                  <span /><span /><span />
                </span>
              </div>
            </div>
          )}

          {showLiveTranscript && (
            <div
              role="log"
              aria-live="polite"
              aria-relevant="text additions"
              aria-label="Nội dung lời nói"
              tabIndex={0}
              className={styles.liveDraftBox}
              data-has-text={hasLiveDraft || undefined}
            >
              <div className={styles.liveDraftHeader}>
                <span>
                  {room.voice.listening
                    ? 'Đang nghe bạn…'
                    : room.voice.transcribing
                      ? 'Đang nhận diện lời nói…'
                      : hasLiveDraft
                        ? 'Lời bạn vừa nói'
                        : 'Phụ đề trực tiếp'}
                </span>
                {canResetDraft && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-6 px-2 text-xs text-muted-foreground hover:text-foreground"
                    title="Xóa bản nhận diện hiện tại để nói lại"
                    onClick={() => room.voice.clearDraft()}
                  >
                    <RotateCcw size={11} aria-hidden="true" />
                    Nói lại
                  </Button>
                )}
              </div>
              {hasLiveDraft ? (
                <p className={styles.candidateText}>{liveText}</p>
              ) : (
                <p className={styles.placeholder}>
                  {room.voice.retryAvailable
                    ? 'Chưa nhận diện được đoạn vừa nói.'
                    : 'Lời bạn nói sẽ hiện trực tiếp tại đây.'}
                </p>
              )}
            </div>
          )}
        </div>

        {room.hasCodeEditor && pending && <VoiceCodeAnswer key={pending.turn_id} room={room} />}

        <footer className={styles.chatFooter}>
          {canType ? (
            <div className={styles.chatComposer}>
              <textarea
                aria-label="Nhập câu trả lời"
                className={styles.composerTextarea}
                rows={3}
                placeholder="Nhập câu trả lời của bạn… (Ctrl+Enter để gửi)"
                value={room.answer}
                disabled={room.busy}
                onKeyDown={handleComposerKeyDown}
                onChange={event => room.setTypedAnswer(event.target.value)}
              />
              <div className={styles.composerActions}>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={room.busy}
                  onClick={() => room.setTyping(false)}
                >
                  Quay lại giọng nói
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={room.cannotSubmit || !room.answer.trim()}
                  onClick={() => void room.submit(room.answer)}
                >
                  <Send size={14} aria-hidden="true" />
                  Gửi câu trả lời
                </Button>
              </div>
            </div>
          ) : (
            <div className={styles.chatFooterHint}>
              <span>
                {room.voice.enabled
                  ? 'Hội thoại đang được ghi nhận tự động theo thời gian thực.'
                  : 'Bấm "Bắt đầu trò chuyện" để trả lời bằng giọng nói.'}
              </span>
              {room.phase !== 'CLOSING' && (
                <button
                  type="button"
                  className={styles.switchTypeLink}
                  disabled={room.busy}
                  onClick={() => room.setTyping(true)}
                >
                  <Keyboard size={13} aria-hidden="true" />
                  Nhập văn bản
                </button>
              )}
            </div>
          )}
        </footer>
      </aside>
    </>
  );
}
