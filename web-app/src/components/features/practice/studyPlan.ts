export const studyTaskStatuses = [
  { value: 'TODO', label: 'Cần ôn' },
  { value: 'IN_PROGRESS', label: 'Đang ôn' },
  { value: 'DONE', label: 'Đã hoàn thành' },
] as const;

export type StudyTaskStatus = (typeof studyTaskStatuses)[number]['value'];
export const boardStages = [
  studyTaskStatuses[0], studyTaskStatuses[1],
  { value: 'READY', label: 'Chờ kiểm chứng' }, studyTaskStatuses[2],
] as const;
export type BoardStage = (typeof boardStages)[number]['value'];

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
  READY: { color: 'var(--brand-orange-soft-text)', screenColor: 'var(--brand-orange-soft-text)', badge: 'bg-orange-soft text-orange-soft-text' },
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

export function hasVerifiedStudyCriteria(task: StudyTask) {
  const criteria = task.checklist.filter(isStudyCriterion);
  return criteria.length > 0 && criteria.every(item => item.recheckState === 'VERIFIED');
}

export function stageForTask(task: StudyTask): BoardStage {
  if (task.status !== 'DONE' && task.checklist.some(item => item.recheckState === 'READY' || item.recheckState === 'FOLLOW_UP')) return 'READY';
  return task.status;
}

export type StudyDropPolicy = (task: StudyTask, stage: BoardStage) => string | null;

export function studyDropPolicy(tasks: readonly StudyTask[], activeId?: number): StudyDropPolicy {
  const byId = new Map(tasks.map(task => [task.id, task]));
  const unfinishedParents = new Set<number>();
  for (const task of tasks) {
    if (task.status === 'DONE') continue;
    let id = task.parentTaskId;
    while (id != null && !unfinishedParents.has(id)) {
      unfinishedParents.add(id);
      id = byId.get(id)?.parentTaskId;
    }
  }
  return (task, stage) => {
    if (isSelfStudyTask(task)) {
      if (stage === 'READY') return 'Thẻ tự ôn không cần kiểm chứng.';
      if (stage === 'DONE' && unfinishedParents.has(task.id)) return 'Hãy hoàn thành thẻ con trước.';
      return null;
    }
    if (activeId === task.id) return 'Hãy hoàn tất phiên kiểm chứng đang mở.';
    if (task.status === 'DONE') return 'Thẻ đã được lưu vào lịch sử.';
    if (stage === 'DONE') return 'Thẻ này cần kết quả kiểm chứng đạt.';
    const criterion = task.checklist.find(isStudyCriterion);
    if (criterion?.recheckState === 'FOLLOW_UP') return 'Hãy kiểm chứng thêm để xác nhận kết quả.';
    if (criterion?.recheckState === 'READY') return stage === 'IN_PROGRESS' ? null : 'Chọn Đang ôn để quay lại ôn.';
    if (stage !== 'READY') return null;
    if (criterion?.recheckState !== 'STUDYING') return 'Thẻ chưa có tiêu chí cần kiểm chứng.';
    if (task.checklist.some(item => !isStudyCriterion(item) && !item.isCompleted)) return 'Hãy hoàn thành checklist trước.';
    return null;
  };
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
