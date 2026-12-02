'use client';

import { Radio } from 'lucide-react';
import { useHrInterview } from '@/hooks/useHrInterview';
import type { InterviewSnapshot } from '@/services/hrInterview';
import { InterviewTurnCard } from './InterviewTurnCard';
import { initials, LoadingPanel } from '../live/Present';
import styles from '../hr-workspace.module.css';

const sessionLabels = {
  IN_PROGRESS: 'Đang phỏng vấn', COMPLETED: 'Đã hoàn tất',
  STOPPED_EARLY: 'Đã dừng sớm', CANCELLED: 'Đã hủy',
};
const purposeLabels = {
  ASSESSMENT: 'Đánh giá năng lực', PRACTICE: 'Luyện tập', RECHECK: 'Kiểm tra lại',
};
const connectionLabels = {
  connecting: 'Đang kết nối', connected: 'Tự động cập nhật',
  reconnecting: 'Đang kết nối lại', unavailable: 'Không thể truy cập',
};
const time = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short' });

function SessionTimeline({ interview }: { interview: NonNullable<InterviewSnapshot['interview']> }) {
  const lastTurn = interview.turns.at(-1);
  const active = interview.status === 'IN_PROGRESS';
  const progress = !active ? '' : interview.preparingQuestion ? 'Đang chuẩn bị câu hỏi tiếp theo'
    : lastTurn?.status === 'GRADING' ? 'Đã nhận câu trả lời, đang chấm'
    : lastTurn?.status === 'GRADING_FAILED' ? 'Lượt mới nhất gặp lỗi khi chấm'
    : lastTurn?.status === 'WAITING_FOR_ANSWER' ? 'Đang chờ ứng viên trả lời' : 'Đang phỏng vấn';
  return <>
    <section className={styles.panel + ' flex flex-wrap items-center justify-between gap-2'}>
      <div className="space-y-1">
        <h2 className={styles.sectionTitle}>Phiên {interview.attempt} · {purposeLabels[interview.purpose]}</h2>
        <p className="text-sm text-muted-foreground">
          {interview.startedAt && <>Bắt đầu <time dateTime={interview.startedAt}>{time.format(new Date(interview.startedAt))}</time> · </>}
          {interview.turns.length} câu hỏi
        </p>
      </div>
      <span className={styles.badge} data-tone={active ? 'progress' : interview.status === 'COMPLETED' ? 'success' : 'neutral'}>
        {sessionLabels[interview.status]}
      </span>
    </section>
    <p role="status" className="sr-only">{active ? progress : sessionLabels[interview.status]}</p>
    {interview.turns.length === 0 && <p className={styles.message}>
      {active ? 'Đang chờ câu hỏi đầu tiên.' : 'Phiên này chưa có câu hỏi đã lưu.'}
    </p>}
    {interview.preparingQuestion && interview.turns.length > 0 &&
      <p className={styles.muted + ' text-sm'}>{progress}…</p>}
    <div className="space-y-3">
      {[...interview.turns].reverse().map(turn => <InterviewTurnCard key={turn.id} turn={turn} />)}
    </div>
  </>;
}

export function InterviewMonitor({ profileId }: { profileId: string }) {
  const { snapshot, connection } = useHrInterview(profileId);
  if (!snapshot && connection === 'connecting') return <LoadingPanel>Đang kết nối…</LoadingPanel>;
  return <div className={styles.timeline}>
    <div className={styles.profile + ' flex flex-wrap items-center justify-between gap-2'}>
      {snapshot && <div className="flex min-w-0 items-center gap-2.5">
        <span className={styles.identity} aria-hidden="true">{initials(snapshot.candidate)}</span>
        <div className="min-w-0">
          <p className="text-base font-semibold break-words">{snapshot.candidate}</p>
          <p className={styles.muted + ' text-sm break-words'}>{snapshot.position}</p>
        </div>
      </div>}
      <span role="status" className={styles.badge} data-tone={connection === 'connected' ? 'success' : 'neutral'}>
        <Radio size={15} aria-hidden="true" />{connectionLabels[connection]}
      </span>
    </div>
    {connection === 'unavailable' && <p role="alert" className={styles.message}>
      Hồ sơ này không còn khả dụng trong không gian HR.
    </p>}
    {snapshot && (snapshot.interview ? <SessionTimeline key={snapshot.interview.id} interview={snapshot.interview} /> :
      <p className={styles.message}>
        Chưa có phiên phỏng vấn. Câu hỏi sẽ xuất hiện khi ứng viên bắt đầu.
      </p>)}
  </div>;
}
