export const studyTaskStatuses = [
  { value: 'TODO', label: 'Cần ôn' },
  { value: 'IN_PROGRESS', label: 'Đang ôn' },
  { value: 'DONE', label: 'Đã xong' },
] as const;

export type StudyTaskStatus = (typeof studyTaskStatuses)[number]['value'];
export type StudyTrack = 'self-study' | 'interview';

export interface StudyTaskFields {
  title: string;
  status: StudyTaskStatus;
  skillId?: string | null;
  notes?: string | null;
  sortOrder?: number;
}

export interface StudyChecklistItem {
  id: number;
  content: string;
  isCompleted: boolean;
  completedAt?: string | null;
  sortOrder: number;
  sourceCriterionId?: string | null;
  sourceSessionId?: string | null;
  sourceAttemptNumber?: number | null;
  recheckState?: 'STUDYING' | 'READY' | 'FOLLOW_UP' | 'VERIFIED' | null;
}

export interface StudyResource {
  id: number;
  title: string;
  url: string | null;
  fileName: string | null;
}

export interface StudyTask extends StudyTaskFields {
  id: number;
  parentTaskId?: number | null;
  gapSourceSkillId?: string | null;
  gapSourceSessionId?: string | null;
  gapSourceAttemptNumber?: number | null;
  gapSourceObjectiveId?: string | null;
  gapNeedsConfirmation?: boolean;
  checklist: readonly StudyChecklistItem[];
  resources: readonly StudyResource[];
}

export interface NewStudyTask extends StudyTaskFields {
  parentTaskId?: number;
  checklist: readonly string[];
  checklistOrigins?: readonly {
    sourceCriterionId: string;
    sourceSessionId?: string | null;
    sourceAttemptNumber?: number | null;
  }[];
  referenceUrl?: string;
  gapOrigin?: { skillId: string; sessionId?: string | null; attemptNumber?: number | null; objectiveId?: string };
}

export type StudyTaskUpdate = Partial<StudyTaskFields>;

export const studyTaskTones = {
  TODO: { color: 'var(--text-secondary)', screenColor: 'var(--practice-task-todo)', badge: 'border border-border-subtle bg-recessed text-text-secondary' },
  IN_PROGRESS: { color: 'var(--status-info-text)', screenColor: 'var(--practice-task-in-progress)', badge: 'border border-border-subtle bg-surface text-status-info' },
  DONE: { color: 'var(--brand-emerald-text)', screenColor: 'var(--practice-green)', badge: 'border border-emerald-soft-border bg-emerald-soft text-emerald-soft-text' },
};

const percentFormat = new Intl.NumberFormat('vi-VN', { style: 'percent', maximumFractionDigits: 2 });
export const formatStudyPercent = (value: number) => percentFormat.format(value / 100);

export const suggestedStudyTarget = 80;

export function studyProgressTone(percent: number | null, target: number) {
  if (percent === null) return { text: 'text-text-secondary', fill: '', badge: 'bg-recessed' };
  if (percent <= 35) return { text: 'text-destructive', fill: 'bg-destructive', badge: 'bg-destructive-soft' };
  if (percent <= target) return { text: 'text-orange-soft-text', fill: 'bg-orange-accent', badge: 'bg-orange-soft' };
  return { text: 'text-emerald-soft-text', fill: 'bg-emerald-text', badge: 'bg-emerald-soft' };
}

export function getStudyReferenceUrl(value: string) {
  try {
    const url = new URL(value);
    return (url.protocol === 'http:' || url.protocol === 'https:') && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

export interface StudyProgress {
  done: number;
  total: number;
  percent: number | null;
  meetsTarget: boolean | null;
}

export const recheckStateLabels: Record<NonNullable<StudyChecklistItem['recheckState']>, string> = {
  STUDYING: 'Cần ôn',
  READY: 'Chờ kiểm chứng',
  FOLLOW_UP: 'Cần xác nhận thêm',
  VERIFIED: 'Đã kiểm chứng đạt',
};

export function isStudyCriterion(item: StudyChecklistItem) {
  return Boolean(item.sourceCriterionId || item.recheckState);
}

export function isSelfStudyTask(task: StudyTask) {
  return !task.gapSourceSkillId && !task.gapSourceObjectiveId && !task.gapSourceSessionId
    && !task.checklist.some(isStudyCriterion);
}

export function studyTrackForTask(task: StudyTask | undefined): StudyTrack | null {
  if (!task) return null;
  return isSelfStudyTask(task) ? 'self-study' : 'interview';
}

export function hasVerifiedStudyCriteria(task: StudyTask) {
  const criteria = task.checklist.filter(isStudyCriterion);
  return criteria.length > 0 && criteria.every(item => item.recheckState === 'VERIFIED');
}

export function studyProgressByType(tasks: readonly StudyTask[]) {
  const selfStudy = { done: 0, total: 0 };
  const criteria = new Map<string, { open: boolean; verified: boolean }>();

  for (const task of tasks) {
    if (isSelfStudyTask(task)) {
      selfStudy.total++;
      if (task.status === 'DONE') selfStudy.done++;
    }
    for (const item of task.checklist.filter(isStudyCriterion)) {
      const key = item.sourceCriterionId && task.gapSourceObjectiveId
        ? JSON.stringify([task.gapSourceObjectiveId, item.sourceCriterionId]) : String(item.id);
      const previous = criteria.get(key);
      criteria.set(key, {
        open: Boolean(previous?.open) || !item.isCompleted,
        verified: Boolean(previous?.verified) || item.recheckState === 'VERIFIED',
      });
    }
  }

  return { selfStudy, verification: {
    done: [...criteria.values()].filter(criterion => criterion.verified && !criterion.open).length,
    total: criteria.size,
  } };
}
