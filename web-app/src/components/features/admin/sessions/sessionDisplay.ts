import { assessmentLabels, resultReasons } from '@/components/features/interview/result/resultData';
import type { Assessment } from '@/services/evidenceInterview';
import type { InterviewStatus, InterviewSummary } from './types';

export const statusLabels: Record<InterviewStatus, string> = {
  NOT_STARTED: 'Chưa bắt đầu',
  IN_PROGRESS: 'Đang diễn ra',
  COMPLETED: 'Đã hoàn thành',
  ANOMALY: 'Dừng sớm / bất thường',
  OTHER: 'Trạng thái khác',
};

const statusTheme: Record<InterviewStatus, string> = {
  NOT_STARTED: 'bg-recessed text-text-secondary',
  IN_PROGRESS: 'bg-status-info/10 text-status-info',
  COMPLETED: 'bg-emerald-soft text-emerald-soft-text',
  ANOMALY: 'bg-destructive-soft text-destructive',
  OTHER: 'bg-recessed text-text-secondary',
};

const date = new Intl.DateTimeFormat('vi-VN', {
  timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'short', timeStyle: 'short',
});

export function dateLabel(stamp: string | null) {
  return stamp ? date.format(new Date(stamp)) : '—';
}

export function durationLabel(session: InterviewSummary) {
  if (!session.startedAt || !session.endedAt) return '—';
  const seconds = Math.floor((Date.parse(session.endedAt) - Date.parse(session.startedAt)) / 1000);
  return seconds >= 0 ? Math.floor(seconds / 60) + ' phút ' + seconds % 60 + ' giây' : '—';
}

export function modeLabel(mode: InterviewSummary['mode']) {
  return mode === 'VOICE' ? 'Giọng nói' : mode === 'TEXT' ? 'Văn bản' : 'Chưa xác định';
}

export function terminationLabel(reason: string | null | undefined) {
  if (reason === 'USER_STOP') return 'Ứng viên chủ động dừng phiên';
  if (reason === 'ADMIN_STOP') return 'Quản trị viên dừng cưỡng bức phiên';
  if (reason === 'ALL_COMPATIBLE_SKILLS_MASTERED') return 'Đã đạt các kỹ năng cần đánh giá';
  return reason && Object.hasOwn(resultReasons, reason) ? resultReasons[reason] : reason ?? null;
}

export function assessmentLabel(assessment: Assessment) {
  return Object.hasOwn(assessmentLabels, assessment) ? assessmentLabels[assessment] : assessment;
}

export function statusStyle(status: InterviewStatus) {
  return statusTheme[status];
}
