'use client';

import { useState } from 'react';
import Link from 'next/link';
import { ArrowDownUp, ExternalLink, Radio } from 'lucide-react';
import { useHrInterview } from '@/hooks/useHrInterview';
import type { InterviewSnapshot } from '@/services/hrInterview';
import { InterviewTurnCard } from './InterviewTurnCard';
import { initials, LoadingPanel, RequestError } from '../live/Present';
import styles from '../hr-workspace.module.css';

const sessionLabels = {
  IN_PROGRESS: 'Đang phỏng vấn',
  COMPLETED: 'Đã hoàn tất',
  STOPPED_EARLY: 'Đã dừng sớm',
  CANCELLED: 'Đã hủy',
};
const purposeLabels = {
  ASSESSMENT: 'Đánh giá năng lực',
  PRACTICE: 'Luyện tập',
  RECHECK: 'Kiểm tra lại',
};
const connectionLabels = {
  connecting: 'Đang kết nối',
  connected: 'Tự động cập nhật',
  reconnecting: 'Đang kết nối lại',
  unavailable: 'Không thể truy cập',
};
const time = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short' });

function SessionTimeline({
  profileId,
  interview,
  embedded,
  connection,
}: {
  profileId: string;
  interview: NonNullable<InterviewSnapshot['interview']>;
  embedded: boolean;
  connection: keyof typeof connectionLabels;
}) {
  const [newestFirst, setNewestFirst] = useState(false);
  const lastTurn = interview.turns.at(-1);
  const active = interview.status === 'IN_PROGRESS';
  const progress = !active
    ? ''
    : interview.preparingQuestion
      ? 'Đang chuẩn bị câu hỏi tiếp theo'
      : lastTurn?.status === 'GRADING'
        ? 'Đã nhận câu trả lời, đang chấm'
        : lastTurn?.status === 'GRADING_FAILED'
          ? 'Lượt mới nhất gặp lỗi khi chấm'
          : lastTurn?.status === 'WAITING_FOR_ANSWER'
            ? 'Đang chờ ứng viên trả lời'
            : 'Đang phỏng vấn';

  const orderedTurns = newestFirst ? [...interview.turns].reverse() : interview.turns;

  return (
    <div className="space-y-2.5">
      <section className={styles.panel + ' flex flex-wrap items-center justify-between gap-2 py-3!'}>
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold">
              Nhật ký phiên {interview.attempt} · {purposeLabels[interview.purpose]}
            </h2>
            <span
              className={styles.badge}
              data-tone={active ? 'progress' : interview.status === 'COMPLETED' ? 'success' : 'neutral'}
            >
              {sessionLabels[interview.status]}
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            {interview.startedAt && (
              <>
                Bắt đầu <time dateTime={interview.startedAt}>{time.format(new Date(interview.startedAt))}</time> ·{' '}
              </>
            )}
            {interview.endedAt && (
              <>
                Kết thúc <time dateTime={interview.endedAt}>{time.format(new Date(interview.endedAt))}</time> ·{' '}
              </>
            )}
            <strong>{interview.turns.length}</strong> lượt hỏi-đáp
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {embedded && (
            <span
              role="status"
              className={styles.badge + ' text-[11px]!'}
              data-tone={active && connection === 'connected' ? 'success' : 'neutral'}
            >
              <Radio size={12} aria-hidden="true" />
              {active ? connectionLabels[connection] : 'Phiên đã kết thúc'}
            </span>
          )}
          {interview.turns.length > 1 && (
            <button
              type="button"
              onClick={() => setNewestFirst((v) => !v)}
              className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-1 text-[11px] font-medium text-foreground hover:bg-muted cursor-pointer"
            >
              <ArrowDownUp size={12} aria-hidden="true" />
              {newestFirst ? 'Mới nhất trước' : 'Thứ tự 1 → ' + interview.turns.length}
            </button>
          )}
          {embedded && (
            <Link
              href={{ pathname: '/hr/reviews', query: { candidate: profileId, view: 'interview' } }}
              className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-1 text-[11px] font-medium text-primary hover:bg-primary/5"
            >
              <ExternalLink size={12} aria-hidden="true" />
              Toàn màn hình
            </Link>
          )}
        </div>
      </section>

      <p role="status" className="sr-only">
        {active ? progress : sessionLabels[interview.status]}
      </p>

      {interview.turns.length === 0 && (
        <p className={styles.message}>
          {active ? 'Đang chờ câu hỏi đầu tiên.' : 'Phiên này chưa có lượt hỏi-đáp đã lưu.'}
        </p>
      )}
      {interview.preparingQuestion && interview.turns.length > 0 && (
        <p className={styles.muted + ' text-xs'}>{progress}…</p>
      )}

      <div className="space-y-2.5">
        {orderedTurns.map((turn) => (
          <InterviewTurnCard key={turn.id} turn={turn} />
        ))}
      </div>
    </div>
  );
}

export function InterviewMonitor({
  profileId,
  embedded = false,
}: {
  profileId: string;
  embedded?: boolean;
}) {
  const { snapshot, connection, retry } = useHrInterview(profileId);
  if (!snapshot && connection === 'connecting') return <LoadingPanel>Đang tải nhật ký phỏng vấn…</LoadingPanel>;
  if (!snapshot && connection === 'reconnecting') {
    return <RequestError title="Chưa kết nối được tới phiên phỏng vấn. Đang thử kết nối lại…" retry={retry} />;
  }
  const finished = Boolean(snapshot?.interview && snapshot.interview.status !== 'IN_PROGRESS');

  return (
    <div className={embedded ? 'space-y-2.5' : styles.timeline}>
      {!embedded && (
        <div className={styles.profile + ' flex flex-wrap items-center justify-between gap-2'}>
          {snapshot && (
            <div className="flex min-w-0 items-center gap-2.5">
              <span className={styles.identity} aria-hidden="true">
                {initials(snapshot.candidate)}
              </span>
              <div className="min-w-0">
                <p className="text-base font-semibold break-words">{snapshot.candidate}</p>
                <p className={styles.muted + ' text-sm break-words'}>{snapshot.position}</p>
              </div>
            </div>
          )}
          <span role="status" className={styles.badge} data-tone={connection === 'connected' ? 'success' : 'neutral'}>
            <Radio size={15} aria-hidden="true" />
            {finished ? 'Phiên đã kết thúc' : connectionLabels[connection]}
          </span>
        </div>
      )}

      {connection === 'unavailable' && (
        <p role="alert" className={styles.message}>
          Hồ sơ này không còn khả dụng trong không gian HR.
        </p>
      )}

      {snapshot &&
        (snapshot.interview ? (
          <SessionTimeline
            key={snapshot.interview.id}
            profileId={profileId}
            interview={snapshot.interview}
            embedded={embedded}
            connection={connection}
          />
        ) : (
          <p className={styles.message}>
            Chưa có phiên phỏng vấn nào cho hồ sơ này. Nhật ký hỏi-đáp sẽ tự động hiện khi ứng viên bắt đầu phỏng vấn.
          </p>
        ))}
    </div>
  );
}
