'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { Building2, Clock3, Mic, MicOff, UserRound, Video, VideoOff, Volume2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import type { VoiceInterviewRoom } from '@/hooks/useVoiceInterviewRoom';
import { VoiceCallBar, VoiceRecovery } from './VoiceInterviewControls';
import styles from './EvidenceVoiceInterview.module.css';

type FeatherMode = 'none' | 'horizontal' | 'vertical';

const ASPECT_FEATHER_TOLERANCE = 1.06;

function formatTimer(secondsLeft: number): string {
  const safe = Math.max(0, secondsLeft);
  const minutes = Math.floor(safe / 60);
  const seconds = String(safe % 60).padStart(2, '0');
  return `${minutes}:${seconds}`;
}

function computeFeatherMode(
  stageWidth: number,
  stageHeight: number,
  videoWidth: number,
  videoHeight: number,
): FeatherMode {
  if (!stageWidth || !stageHeight || !videoWidth || !videoHeight) return 'none';
  const stageRatio = stageWidth / stageHeight;
  const videoRatio = videoWidth / videoHeight;
  if (stageRatio > videoRatio * ASPECT_FEATHER_TOLERANCE) return 'horizontal';
  if (videoRatio > stageRatio * ASPECT_FEATHER_TOLERANCE) return 'vertical';
  return 'none';
}

function AvatarOverlayHeader({ room }: { room: VoiceInterviewRoom }) {
  const { voice, session } = room;
  const timeLeft = formatTimer(room.interview.secondsLeft);

  return (
    <div className={styles.stageTopHud}>
      <div className={styles.interviewerBadge} data-speaking={voice.speaking || undefined}>
        <div className={styles.interviewerNameRow}>
          <span className={styles.interviewerName}>{room.interviewerName}</span>
          {voice.speaking && (
            <span className={styles.speakingTag} aria-label="Đang nói">
              <Volume2 size={12} aria-hidden="true" />
            </span>
          )}
        </div>
        <p className={styles.interviewerRole}>{room.interviewerRole}</p>
      </div>

      <div className={styles.positionStack}>
        <div className={styles.positionBadge}>
          <p className={styles.positionLine}>
            <span className={styles.positionPrefix}>Vị trí:</span>{' '}
            <span className={styles.positionValue}>{room.positionTitle}</span>
          </p>
          {room.companyName && (
            <p className={styles.companyLine}>
              <Building2 size={12} aria-hidden="true" />
              <span>{room.companyName}</span>
            </p>
          )}
        </div>
        {room.phase === 'INTERVIEW' && session && (
          <div
            className={styles.timerPill}
            title="Đồng hồ tạm dừng khi AI chấm và chuẩn bị câu tiếp theo"
          >
            <span>{session.turns.length}/{session.config.max_questions} câu</span>
            <span aria-hidden="true">·</span>
            <Clock3 size={12} aria-hidden="true" />
            <span>{timeLeft}</span>
          </div>
        )}
      </div>
    </div>
  );
}

function CandidateCameraPip({ room }: { room: VoiceInterviewRoom }) {
  const { camera, voice } = room;
  const isMuted = voice.enabled && voice.paused;
  const isSpeaking = voice.enabled && voice.listening;

  return (
    <div
      className={styles.selfPip}
      data-speaking={isSpeaking || undefined}
      data-camera-on={camera.active || undefined}
      aria-label="Khung camera của bạn"
    >
      <video
        ref={camera.videoRef}
        autoPlay
        playsInline
        muted
        disablePictureInPicture
        className={styles.selfVideo}
        data-active={camera.active}
        aria-label="Camera của bạn"
      />
      {!camera.active && (
        <div className={styles.selfPlaceholder}>
          <div className={styles.selfAvatarCircle}>
            {camera.loading ? <Video size={18} aria-hidden="true" /> : <VideoOff size={18} aria-hidden="true" />}
          </div>
          <span className={styles.selfPlaceholderText}>
            {camera.loading ? 'Đang bật…' : camera.error ? 'Chưa bật cam' : 'Camera tắt'}
          </span>
          {!camera.loading && (
            <button
              type="button"
              className={styles.selfEnableLink}
              onClick={camera.toggle}
            >
              Bật camera
            </button>
          )}
        </div>
      )}
      <div className={styles.selfTag}>
        {isSpeaking && <span className={styles.selfSpeakingDot} aria-hidden="true" />}
        {isMuted && <MicOff size={11} className={styles.selfMutedIcon} aria-hidden="true" />}
        <span>Bạn</span>
      </div>
    </div>
  );
}

export function VoiceCallStage({ room, onStop }: { room: VoiceInterviewRoom; onStop: () => void }) {
  const { voice } = room;
  const canvasRef = useRef<HTMLDivElement>(null);
  const backdropRef = useRef<HTMLVideoElement>(null);
  const [featherMode, setFeatherMode] = useState<FeatherMode>('none');

  const syncBackdropAndFraming = useCallback(() => {
    const primary = room.videoRef.current;
    const backdrop = backdropRef.current;
    const canvas = canvasRef.current;

    if (backdrop) {
      const targetStream = voice.avatarReady ? primary?.srcObject ?? null : null;
      if (backdrop.srcObject !== targetStream) {
        backdrop.srcObject = targetStream;
        if (targetStream) {
          backdrop.muted = true;
          backdrop.playsInline = true;
          void backdrop.play().catch(() => {});
        }
      }
    }

    if (canvas && primary && primary.videoWidth > 0 && primary.videoHeight > 0) {
      setFeatherMode(computeFeatherMode(
        canvas.clientWidth,
        canvas.clientHeight,
        primary.videoWidth,
        primary.videoHeight,
      ));
    }
  }, [room.videoRef, voice.avatarReady]);

  useEffect(() => {
    syncBackdropAndFraming();
    const canvas = canvasRef.current;
    if (!canvas || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(syncBackdropAndFraming);
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [syncBackdropAndFraming]);

  const showAmbientBackdrop = voice.avatarReady && !room.avatarCloseupZoom && featherMode !== 'none';

  return (
    <section className={styles.stage} aria-label="Người phỏng vấn">
      <div ref={canvasRef} className={styles.avatarCanvas} aria-label="Avatar người phỏng vấn">
        <video
          ref={room.videoRef}
          autoPlay
          playsInline
          muted
          disablePictureInPicture
          controlsList="nodownload noplaybackrate"
          onLoadedMetadata={syncBackdropAndFraming}
          onPlay={syncBackdropAndFraming}
          className={styles.simliVideo}
          data-ready={voice.avatarReady}
          data-fit={room.avatarCloseupZoom ? 'cover' : 'natural'}
          data-feather={room.avatarCloseupZoom ? 'none' : featherMode}
          aria-label="Video người phỏng vấn Simli"
        />
        <video
          ref={backdropRef}
          autoPlay
          playsInline
          muted
          disablePictureInPicture
          tabIndex={-1}
          aria-hidden="true"
          className={styles.simliBackdropVideo}
          data-visible={showAmbientBackdrop}
        />
        <audio ref={room.audioRef} autoPlay aria-hidden="true" />

        {!voice.avatarReady && (
          <div className={styles.simliPlaceholder}>
            <div className={styles.avatarRing} data-speaking={voice.speaking || undefined}>
              <UserRound size={44} strokeWidth={1.35} aria-hidden="true" />
            </div>
            <div className={styles.placeholderCopy}>
              <p className={styles.placeholderTitle}>{room.interviewerName}</p>
              <p className={styles.placeholderSub}>
                {voice.starting
                  ? 'Đang kết nối cuộc gọi…'
                  : voice.enabled && !room.typing
                    ? 'Phát giọng đọc trên trình duyệt'
                    : room.typing
                      ? 'Đang phỏng vấn ở chế độ văn bản'
                      : 'Sẵn sàng cho buổi phỏng vấn trực tuyến'}
              </p>
            </div>
            {!room.typing && !voice.enabled && (
              <Button
                className={styles.startButton}
                disabled={voice.starting || room.busy || room.session?.awaiting_question}
                onClick={() => void room.startCall()}
              >
                <Mic size={16} aria-hidden="true" />
                {voice.starting ? 'Đang bật micro…' : 'Bắt đầu trò chuyện'}
              </Button>
            )}
            {!room.typing && !voice.enabled && (
              <p className={styles.privacyHint}>
                Camera của bạn chỉ hiển thị xem trước cục bộ, không ghi hình hay lưu lên máy chủ.
              </p>
            )}
          </div>
        )}
      </div>

      <AvatarOverlayHeader room={room} />
      <VoiceRecovery room={room} />

      <div className={styles.stageBottomLayer}>
        <CandidateCameraPip room={room} />
        <VoiceCallBar room={room} onStop={onStop} />
      </div>
    </section>
  );
}
