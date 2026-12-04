'use client';

import {
  AlertCircle,
  Check,
  Keyboard,
  Maximize2,
  MessageSquare,
  Mic,
  MicOff,
  Minimize2,
  PhoneOff,
  RotateCcw,
  SlidersHorizontal,
  Video,
  VideoOff,
  VolumeX,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/components/ui/dialog';
import type { VoiceInterviewRoom } from '@/hooks/useVoiceInterviewRoom';
import styles from './EvidenceVoiceInterview.module.css';

export function VoiceCallBar({ room, onStop }: { room: VoiceInterviewRoom; onStop: () => void }) {
  const { voice, camera } = room;
  const canManualSubmit = Boolean(
    (voice.enabled || room.typing)
    && !room.presenting
    && (room.answer.trim()
      || (!room.typing && (voice.listening || voice.captions.trim()))),
  );

  const micLabel = !voice.enabled
    ? 'Bật micro và bắt đầu'
    : voice.paused
      ? 'Bật micro'
      : 'Tắt micro';

  const cameraLabel = camera.active ? 'Tắt camera' : 'Bật camera';
  const chatLabel = room.chatOpen ? 'Ẩn đoạn chat' : 'Hiện đoạn chat';

  return (
    <div className={styles.callDock} aria-label="Điều khiển cuộc gọi phỏng vấn">
      <div className={styles.dockStatusGroup}>
        <p role="status" aria-live="polite" className={styles.status}>
          <span data-active={voice.listening || voice.speaking} />
          {room.status}
        </p>
        {voice.countdown && (
          <div className={styles.countdown}>
            <span>Sắp gửi…</span>
            <button type="button" onClick={voice.cancelAuto}>Chờ thêm</button>
          </div>
        )}
      </div>

      <div className={styles.dockControls}>
        {!room.typing && (
          <button
            type="button"
            className={styles.dockCircleBtn}
            data-muted={voice.enabled && voice.paused ? 'true' : undefined}
            data-listening={voice.enabled && voice.listening ? 'true' : undefined}
            disabled={voice.starting || (!voice.enabled && (room.busy || room.session?.awaiting_question))}
            aria-pressed={voice.enabled ? voice.paused : false}
            aria-label={micLabel}
            title={micLabel}
            onClick={() => {
              if (!voice.enabled) void room.startCall();
              else voice.pause();
            }}
          >
            {voice.enabled && voice.paused ? <MicOff size={19} aria-hidden="true" /> : <Mic size={19} aria-hidden="true" />}
          </button>
        )}

        <button
          type="button"
          className={styles.dockCircleBtn}
          data-muted={!camera.active ? 'true' : undefined}
          aria-pressed={camera.active}
          aria-label={cameraLabel}
          title={camera.error ? `${cameraLabel} (${camera.error})` : cameraLabel}
          onClick={camera.toggle}
        >
          {camera.active ? <Video size={19} aria-hidden="true" /> : <VideoOff size={19} aria-hidden="true" />}
        </button>

        {voice.enabled && !room.typing && (
          <>
            <button
              type="button"
              className={styles.dockCircleBtn}
              disabled={room.busy || room.session?.awaiting_question}
              aria-label="Nghe lại lời người phỏng vấn"
              title="Nghe lại lời người phỏng vấn"
              onClick={() => void voice.replay()}
            >
              <RotateCcw size={18} aria-hidden="true" />
            </button>
            {(voice.speaking || voice.loadingSpeech) && (
              <button
                type="button"
                className={styles.dockCircleBtn}
                aria-label="Dừng giọng đọc"
                title="Dừng giọng đọc"
                onClick={room.interrupt}
              >
                <VolumeX size={18} aria-hidden="true" />
              </button>
            )}
          </>
        )}

        {canManualSubmit && (
          <button
            type="button"
            className={styles.dockPrimaryPill}
            disabled={room.cannotSubmit}
            onClick={() => void room.submit(room.answer)}
          >
            <Check size={16} aria-hidden="true" />
            Tôi đã trả lời xong
          </button>
        )}

        {room.typing && room.presenting && (
          <button
            type="button"
            className={styles.dockPrimaryPill}
            disabled={room.busy}
            onClick={room.continueConversation}
          >
            {room.phase === 'CLOSING' ? 'Xem kết quả' : 'Tiếp tục'}
          </button>
        )}

        {room.phase === 'CLOSING' && !voice.enabled && !room.typing && (
          <button
            type="button"
            className={styles.dockPrimaryPill}
            disabled={room.busy}
            onClick={room.continueConversation}
          >
            Xem kết quả
          </button>
        )}

        <button
          type="button"
          className={styles.dockCircleBtn}
          data-active={room.chatOpen ? 'true' : undefined}
          aria-pressed={room.chatOpen}
          aria-label={chatLabel}
          title={chatLabel}
          onClick={room.toggleChat}
        >
          <MessageSquare size={18} aria-hidden="true" />
          {room.hasUnreadChat && <span className={styles.unreadDot} aria-label="Có tin nhắn mới" />}
        </button>

        {room.phase !== 'CLOSING' && (
          <button
            type="button"
            className={styles.dockCircleBtn}
            data-active={room.typing ? 'true' : undefined}
            disabled={room.busy}
            aria-pressed={room.typing}
            aria-label={room.typing ? 'Quay lại giọng nói' : 'Dùng văn bản'}
            title={room.typing ? 'Quay lại giọng nói' : 'Dùng văn bản'}
            onClick={() => room.setTyping(!room.typing)}
          >
            {room.typing ? <Mic size={18} aria-hidden="true" /> : <Keyboard size={18} aria-hidden="true" />}
          </button>
        )}

        {room.fullscreen.supported && (
          <button
            type="button"
            className={styles.dockCircleBtn}
            data-active={room.fullscreen.active ? 'true' : undefined}
            aria-pressed={room.fullscreen.active}
            aria-label={room.fullscreen.active ? 'Thoát toàn màn hình' : 'Toàn màn hình'}
            title={room.fullscreen.active ? 'Thoát toàn màn hình' : 'Toàn màn hình'}
            onClick={() => void room.fullscreen.toggle()}
          >
            {room.fullscreen.active ? <Minimize2 size={18} aria-hidden="true" /> : <Maximize2 size={18} aria-hidden="true" />}
          </button>
        )}

        <button
          type="button"
          className={styles.dockCircleBtn}
          aria-label="Tùy chỉnh cuộc trò chuyện"
          title="Tùy chỉnh cuộc trò chuyện"
          onClick={() => room.setSettingsOpen(true)}
        >
          <SlidersHorizontal size={18} aria-hidden="true" />
        </button>

        {room.phase !== 'CLOSING' && (
          <button
            type="button"
            className={styles.dockEndBtn}
            disabled={room.busy}
            aria-label="Kết thúc phiên"
            title="Kết thúc phiên"
            onClick={onStop}
          >
            <PhoneOff size={18} aria-hidden="true" />
          </button>
        )}
      </div>

      <div className={styles.dockSpacer} aria-hidden="true" />
    </div>
  );
}

export function VoiceSettings({ room, onStop }: { room: VoiceInterviewRoom; onStop: () => void }) {
  const { voice, session } = room;
  const time = `${Math.floor(room.interview.secondsLeft / 60)}:${String(room.interview.secondsLeft % 60).padStart(2, '0')}`;
  return (
    <Dialog open={room.settingsOpen} onOpenChange={room.setSettingsOpen}>
      <DialogContent className={styles.settingsDialog}>
        <DialogHeader>
          <DialogTitle>Tùy chỉnh cuộc trò chuyện</DialogTitle>
          <DialogDescription>Điều khiển micro, chuyển lượt và kết thúc phiên.</DialogDescription>
        </DialogHeader>
        <p className={styles.sessionInfo}>
          {room.positionTitle}
          {room.companyName && <> · {room.companyName}</>}
          {room.phase === 'INTERVIEW' && <> · Đã trả lời {session?.turns.length}/{session?.config.max_questions} câu · Còn {time}</>}
        </p>
        <label className={styles.setting}>
          <span>Tự gửi khi nói xong</span>
          <input type="checkbox" checked={voice.automatic} onChange={event => voice.setAutomatic(event.target.checked)} />
        </label>
        <label className={styles.setting}>
          <span>Phóng cận mặt AI Avatar</span>
          <input
            type="checkbox"
            checked={room.avatarCloseupZoom}
            onChange={event => room.setAvatarCloseupZoom(event.target.checked)}
          />
        </label>
        <label className={styles.setting}>
          Khoảng nghỉ để suy nghĩ
          <select aria-label="Thời gian chờ hết câu" value={voice.silenceMs} onChange={event => voice.setSilenceMs(Number(event.target.value))}>
            <option value={900}>Nhanh · 0,9 giây</option>
            <option value={1200}>Cân bằng · 1,2 giây</option>
            <option value={2200}>Chờ suy nghĩ · 2,2 giây</option>
          </select>
        </label>
        <p className={styles.sessionInfo}>
          Dùng tai nghe để hạn chế vọng tiếng. Tắt tự gửi nếu bạn muốn chủ động bấm “Tôi đã trả lời xong”.
        </p>
        {room.phase === 'SELF_INTRODUCTION' && (
          <Button variant="ghost" disabled={room.busy} onClick={room.skipIntroduction}>Bỏ qua giới thiệu</Button>
        )}
        <DialogFooter>
          {room.phase !== 'CLOSING' && (
            <Button
              variant="ghost"
              className={styles.endButton}
              disabled={room.busy}
              onClick={() => { room.setSettingsOpen(false); onStop(); }}
            >
              <PhoneOff size={16} aria-hidden="true" />
              Kết thúc phiên
            </Button>
          )}
          <Button onClick={() => room.setSettingsOpen(false)}>Xong</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function VoiceRecovery({ room }: { room: VoiceInterviewRoom }) {
  const { voice } = room;
  const error = voice.recognitionError || voice.error;
  if (!error) return null;
  return (
    <div role="alert" className={styles.error}>
      <AlertCircle size={17} aria-hidden="true" />
      <div>
        <p>{error}</p>
        {voice.retryAvailable && <p>Bản ghi còn trong tab này. Hãy giữ tab mở để thử lại.</p>}
        <div className={styles.retryActions}>
          {voice.retryAvailable && (
            <>
              <Button size="sm" variant="outline" className="border-white/30 bg-white/15 text-white hover:bg-white/25 hover:text-white" onClick={voice.retry}>
                Nhận diện lại bản ghi
              </Button>
              <Button size="sm" variant="ghost" className="text-red-100 hover:bg-white/15 hover:text-white" onClick={voice.discard}>
                Bỏ đoạn ghi lỗi
              </Button>
            </>
          )}
          {room.presenting && !room.typing && (
            <>
              <Button size="sm" variant="outline" className="border-white/30 bg-white/15 text-white hover:bg-white/25 hover:text-white" disabled={room.busy} onClick={() => void (voice.enabled ? voice.replay() : room.startCall())}>
                Thử lại giọng đọc
              </Button>
              <Button size="sm" variant="ghost" className="text-red-100 hover:bg-white/15 hover:text-white" disabled={room.busy} onClick={room.continueConversation}>
                {room.phase === 'CLOSING' ? 'Xem kết quả' : 'Tiếp tục trò chuyện'}
              </Button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export function VoiceRecognitionReview({ room }: { room: VoiceInterviewRoom }) {
  const { voice } = room;
  const review = room.typing ? null : voice.review;
  return (
    <Dialog open={Boolean(review)}>
      <DialogContent showCloseButton={false} className={styles.settingsDialog}>
        <DialogHeader>
          <DialogTitle>Xác nhận lời nói</DialogTitle>
          <DialogDescription>Chọn nội dung đúng với lời bạn nói trước khi gửi.</DialogDescription>
        </DialogHeader>
        {review && (
          <div role="region" aria-label="Xác nhận lời nói" tabIndex={0} className={styles.review}>
            <audio controls preload="none" aria-label="Nghe lại đoạn cần xác nhận" src={`data:audio/wav;base64,${review.audio}`} />
            <blockquote>{review.text}</blockquote>
            <Button variant="outline" onClick={() => voice.confirmReview(review.segment, false)}>
              Dùng bản nhận diện này
            </Button>
            {review.alternative && (
              <>
                <blockquote>{review.alternative}</blockquote>
                <Button variant="outline" onClick={() => voice.confirmReview(review.segment, true)}>
                  Dùng bản đối chiếu
                </Button>
              </>
            )}
            <Button variant="ghost" onClick={() => voice.rejectReview(review.segment)}>
              Bỏ đoạn này và nói lại
            </Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
