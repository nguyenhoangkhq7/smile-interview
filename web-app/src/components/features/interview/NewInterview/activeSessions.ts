import type { SessionHistoryItem } from '@/services/historyService';
import type { ApplicationDraft } from '@/services/applicationProfiles';

export type SessionStage = 'UPLOADED' | 'ASSESSED' | 'INTERVIEWING';
export type SessionKind = 'draft' | 'interview';
export type TimeFilter = 'all' | 'today' | 'week' | 'month';

export const TIME_FILTER_LABELS: Record<TimeFilter, string> = {
  all: 'Tất cả thời gian',
  today: 'Hôm nay',
  week: '7 ngày qua',
  month: '30 ngày qua',
};

export interface ActiveSession {
  sessionId: string;
  kind: SessionKind;
  roleTitle: string;
  cvFilename: string;
  jdFilename: string;
  status: string;
  date: string;
  hasAssessment: boolean;
  hasQuestions: boolean;
  stage: SessionStage;
  answeredCount: number;
  totalQuestions: number;
  applicationProfileId?: string;
  applicationProfileTitle?: string;
  applicationProfileCompany?: string | null;
  attemptNumber?: number;
  canDelete: boolean;
}

function timestampOf(dateStr: string): number {
  const time = new Date(dateStr).getTime();
  return Number.isNaN(time) ? 0 : time;
}

function normalizeText(value?: string | null): string {
  return (value ?? '').trim().toLowerCase().replace(/\s+/g, ' ');
}

export function classifyActiveSessions(
  sessions: readonly SessionHistoryItem[],
  drafts: readonly ApplicationDraft[] = []
): ActiveSession[] {
  const draftItems: ActiveSession[] = drafts.map((d) => ({
    sessionId: d.id,
    kind: 'draft',
    roleTitle: d.roleTitle,
    cvFilename: d.cvFilename || 'cv_text.txt',
    jdFilename: d.jdTitle || 'jd_text.txt',
    status: 'Not started',
    date: d.createdAt,
    hasAssessment: d.analyzed,
    hasQuestions: false,
    stage: d.analyzed ? 'ASSESSED' : 'UPLOADED',
    answeredCount: 0,
    totalQuestions: 0,
    canDelete: true,
  }));

  const sessionItems = sessions
    .filter((s) => ['Not started', 'In progress'].includes(s.status))
    .flatMap<ActiveSession>((s) => {
      const hasAssessment = Boolean(s.skillGapResults && s.skillGapReport);
      const questions = s.questions || [];
      const hasQuestions = questions.length > 0;
      const answeredCount = questions.filter((q) => q.answer && q.answer.trim() !== '').length;
      const interviewStarted = Boolean(
        s.hasInterviewRun ||
          hasQuestions ||
          (s.status === 'In progress' && s.applicationProfileId)
      );

      if (s.applicationProfileId && !interviewStarted) {
        return [];
      }

      if (interviewStarted) {
        if (s.status !== 'In progress') {
          return [];
        }
        return [
          {
            sessionId: s.id,
            kind: 'interview',
            roleTitle: s.roleTitle,
            cvFilename: s.cvFilename,
            jdFilename: s.jdFilename,
            status: s.status,
            date: s.date,
            hasAssessment,
            hasQuestions,
            stage: 'INTERVIEWING',
            answeredCount,
            totalQuestions: questions.length,
            applicationProfileId: s.applicationProfileId,
            applicationProfileTitle: s.applicationProfileTitle,
            applicationProfileCompany: s.applicationProfileCompany,
            attemptNumber: s.attemptNumber,
            canDelete: false,
          },
        ];
      }

      return [
        {
          sessionId: s.id,
          kind: 'draft',
          roleTitle: s.roleTitle,
          cvFilename: s.cvFilename,
          jdFilename: s.jdFilename,
          status: s.status,
          date: s.date,
          hasAssessment,
          hasQuestions: false,
          stage: hasAssessment ? 'ASSESSED' : 'UPLOADED',
          answeredCount: 0,
          totalQuestions: 0,
          canDelete: true,
        },
      ];
    });

  return (draftItems.length ? sessionItems.concat(draftItems) : sessionItems)
    .sort((a, b) => timestampOf(b.date) - timestampOf(a.date));
}

export function hasDistinctJdLabel(roleTitle?: string | null, jdFilename?: string | null): boolean {
  const normalizedJd = normalizeText(jdFilename);
  if (!normalizedJd || normalizedJd === 'jd_text.txt') {
    return false;
  }
  return normalizedJd !== normalizeText(roleTitle);
}

export function filterSessionsByTime(
  sessions: readonly ActiveSession[],
  timeFilter: TimeFilter,
  now = new Date()
): ActiveSession[] {
  if (timeFilter === 'all') {
    return [...sessions];
  }

  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const nowMs = now.getTime();
  const minTime =
    timeFilter === 'today'
      ? todayStart
      : timeFilter === 'week'
      ? todayStart - 6 * 86_400_000
      : todayStart - 29 * 86_400_000;

  return sessions.filter((s) => {
    const t = new Date(s.date).getTime();
    return !Number.isNaN(t) && t >= minTime && t <= nowMs;
  });
}

export function formatSessionDate(dateStr: string): string {
  const date = new Date(dateStr);
  if (Number.isNaN(date.getTime())) {
    return 'Chưa rõ thời gian';
  }
  return date.toLocaleString('vi-VN', {
    hour: '2-digit',
    minute: '2-digit',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
}
