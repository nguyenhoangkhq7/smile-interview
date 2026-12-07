'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import {
  ArrowLeft, ArrowRight, LayoutGrid, Network, Radar, Search, SlidersHorizontal, X,
} from 'lucide-react';
import { activeAttempt, skillLabel } from '@/components/features/applications/applicationUi';
import { Button, buttonVariants } from '@/components/ui/button';
import { Dialog, DialogClose, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { usePracticeKnowledgeGaps } from '@/hooks/usePracticeProfiles';
import { useStudyPlan } from '@/hooks/useStudyPlan';
import { useStudyRecheckQueue } from '@/hooks/useStudyRecheckQueue';
import { cn } from '@/lib/utils';
import { isRecheckHistory } from '@/lib/studyRecheck';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { isCriterionRecommended, studyPlans, type ObjectiveSuggestion, type PracticeProfile, type StudyPlanView } from '@/services/studyPlans';
import {
  hasVerifiedStudyCriteria, isSelfStudyTask, isStudyCriterion, studyTrackForTask,
  type NewStudyTask, type StudyChecklistItem, type StudyTask, type StudyTaskStatus, type StudyTaskUpdate, type StudyTrack,
} from './studyPlan';
import { StudyTaskCreateDialog } from './StudyTaskCreateDialog';
import { PracticeMindMap } from './PracticeMindMap';
import type { MindMapPositions } from './useMindMapPosition';
import { PracticeTaskInspector } from './PracticeTaskInspector';
import { StudyPlanOverview } from './StudyPlanOverview';
import { StudyKanban } from './StudyKanban';
import { StudyGapCard, type StudyGap, type StudyGapActions } from './StudyGapCard';
import { StudyGapTaskDialog } from './StudyGapTaskDialog';
import { StudyRecheckQueue, StudyTaskHistory } from './StudyRecheckQueue';
import { buildStudyGaps } from './studyGaps';
import styles from './practice.module.css';

const mutedText = 'text-sm leading-6 text-(--practice-muted)';
const toolbarButton = 'inline-flex h-9 shrink-0 cursor-pointer items-center justify-center gap-2 rounded-lg px-2.5 text-sm font-medium whitespace-nowrap text-text-secondary hover:bg-control-hover hover:text-text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring';
const toolbarSummary = cn(toolbarButton, 'list-none [&::-webkit-details-marker]:hidden border border-border-control bg-control text-text-primary hover:border-border-strong hover:bg-control-hover');
const toolbarPopup = 'absolute inset-x-0 top-full z-40 mt-2 rounded-xl border border-border-strong bg-surface shadow-popover sm:right-0 sm:left-auto';

type PlanView = 'kanban' | 'mind-map';
type TaskFilterState = { query: string; skillId: string; improvementOnly: boolean; checklistOpenOnly: boolean };

const emptyTaskFilters: TaskFilterState = { query: '', skillId: '', improvementOnly: false, checklistOpenOnly: false };
const noTaskSkill = '__unassigned__';

function normalizeTaskSearch(value: string) {
  return value.trim().toLocaleLowerCase('vi').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd');
}

const planViews = [
  { value: 'kanban', label: 'Bảng', Icon: LayoutGrid },
  { value: 'mind-map', label: 'Mind Map', Icon: Network },
] as const;

const studyTracks = [
  { value: 'interview', label: 'Theo kết quả phỏng vấn' },
  { value: 'self-study', label: 'Tự ôn' },
] as const;

function KnowledgeGaps({ profile, request, items, actions }: {
  profile: PracticeProfile;
  request: ReturnType<typeof usePracticeKnowledgeGaps>;
  items: readonly StudyGap[];
  actions: StudyGapActions;
}) {
  const attempt = activeAttempt(profile.attempts);
  const applicationUrl = `/applications/${profile.id}`;
  const href = attempt ? `/interview/session/${attempt.id}` : applicationUrl;
  const action = attempt?.status === 'In progress' ? 'Tiếp tục phỏng vấn'
    : attempt ? 'Mở lượt phỏng vấn' : 'Mở hồ sơ để phỏng vấn';
  const { state, retry } = request;
  const data = state.status === 'ready' ? state.data : null;
  const sorted = [...items].sort((left, right) => Number(right.remaining > 0) - Number(left.remaining > 0));

  return (
    <section aria-label="Tiêu chí cần ôn">
      <div>
        {state.status === 'loading' ? <p role="status" className={cn(mutedText, 'p-3')}>Đang tải lỗ hổng kiến thức…</p> :
          state.status === 'error' ? (
            <div role="alert" className="space-y-2 p-3">
              <p className={mutedText}>Không tải được lỗ hổng kiến thức.</p>
              <Button type="button" variant="outline" size="sm" onClick={retry}>Thử lại</Button>
            </div>
          ) : data && data.completedAttempts > 0 ? (
            sorted.length ? <ul className={cn('grid items-start gap-3', sorted.length > 1 && 'sm:grid-cols-2')}>
              {sorted.map(gap => <li key={gap.objective.objectiveId}><StudyGapCard gap={gap} actions={actions} /></li>)}
            </ul> : <p className={cn(mutedText, 'p-3')}>Chưa ghi nhận lỗ hổng cần ôn thêm.</p>
          ) : (
            <div className="space-y-2.5 p-3">
              <p className={mutedText}>Hoàn thành một lượt phỏng vấn ở chế độ đánh giá để nhận gợi ý ôn theo tiêu chí.</p>
              <Link href={href} className={buttonVariants({ variant: 'outline', size: 'sm' })}>
                {action} <ArrowRight size={14} aria-hidden="true" />
              </Link>
            </div>
          )}
      </div>
    </section>
  );
}

function describeInterviewTrack(request: ReturnType<typeof usePracticeKnowledgeGaps>,
  criterionCounts: { recommended: number; remaining: number }) {
  if (request.state.status === 'loading') return 'Đang tải kết quả đánh giá…';
  if (request.state.status === 'error') return 'Chưa tải được kết quả đánh giá.';
  const attempts = request.state.data.completedAttempts;
  if (!attempts) return 'Hoàn thành một lượt đánh giá để nhận gợi ý ôn theo tiêu chí.';
  const basis = `Dựa trên ${attempts} lượt đánh giá.`;
  if (!criterionCounts.recommended) return `${basis} Chưa ghi nhận tiêu chí cần ôn thêm.`;
  if (!criterionCounts.remaining) return `${basis} Các tiêu chí cần ôn đã có thẻ.`;
  return `${basis} ${criterionCounts.remaining} tiêu chí cần tạo thẻ ôn.`;
}

function findIncompleteDescendants(tasks: readonly StudyTask[], parentId: number): StudyTask[] {
  const descendants = new Set<number>([parentId]);
  let expanded = true;
  while (expanded) {
    expanded = false;
    for (const task of tasks) {
      if (task.parentTaskId != null && descendants.has(task.parentTaskId) && !descendants.has(task.id)) {
        descendants.add(task.id);
        expanded = true;
      }
    }
  }
  return tasks.filter((task) => task.id !== parentId && descendants.has(task.id) && task.status !== 'DONE');
}

export function PracticePlanBoard({ profile, initialPlan }: {
  profile: PracticeProfile;
  initialPlan: StudyPlanView;
}) {
  const [selectedTaskId, setSelectedTaskId] = useState<number | null>(() =>
    typeof window === 'undefined' ? null : Number(new URLSearchParams(window.location.search).get('task')) || null);
  const [preferredTrack, setPreferredTrack] = useState<StudyTrack | null>(() =>
    studyTrackForTask(initialPlan.tasks.find(task => task.id === selectedTaskId)));
  const [gapDraft, setGapDraft] = useState<{ objective: ObjectiveSuggestion; coveredIds: ReadonlySet<string> } | null>(null);
  const [scopeOpen, setScopeOpen] = useState(false);
  const filtersDetailsRef = useRef<HTMLDetailsElement>(null);
  const [view, setView] = useState<PlanView>('kanban');
  const [completedTaskId, setCompletedTaskId] = useState<number | null>(null);
  const [attentionTaskIds, setAttentionTaskIds] = useState<ReadonlySet<number>>(() => new Set());
  const [focusRequest, setFocusRequest] = useState<{ taskId: number; seq: number } | null>(null);
  const attentionTimerRef = useRef<number | null>(null);
  const [mindMapPositions, setMindMapPositions] = useState<Record<StudyTrack, MindMapPositions>>({ interview: {}, 'self-study': {} });
  const [taskFilters, setTaskFilters] = useState(emptyTaskFilters);
  const { data, pending, error, needsRefresh, save, reload, refreshQuietly } = useStudyPlan(profile.id, initialPlan);
  const gaps = usePracticeKnowledgeGaps(profile.id);
  const { plan } = data;
  const storedTasks = data.tasks;
  const queue = useStudyRecheckQueue(profile.id, storedTasks, profile.attempts);
  const disabled = pending || needsRefresh;
  const skillIds = [...new Set(profile.skills.map(({ id }) => id))];
  const isMindMap = view === 'mind-map';
  const knowledgeGapData = gaps.state.status === 'ready' ? gaps.state.data : null;
  const hasAssessment = !profile.jdOnly && Boolean(knowledgeGapData?.completedAttempts);
  const track = profile.jdOnly ? 'self-study' : preferredTrack ?? (hasAssessment ? 'interview' : 'self-study');
  const studyScopeAction = hasAssessment ? 'Ôn theo kết quả phỏng vấn' : profile.jdOnly
    ? 'Xem kỹ năng trong JD' : gaps.state.status === 'error' ? 'Xem trạng thái đánh giá' : 'Xem cách bắt đầu phỏng vấn';
  const recommendedObjectives = knowledgeGapData?.objectiveSuggestions.filter(objective => objective.criteria.some(isCriterionRecommended)) ?? [];
  const improvementSkillIds = new Set([
    ...(knowledgeGapData?.weak.map(({ skillId }) => skillId) ?? []),
    ...(knowledgeGapData?.needsVerification.map(({ skillId }) => skillId) ?? []),
    ...recommendedObjectives.map(objective => objective.skillId),
  ]);
  const latestAssessmentAttemptNumber = profile.attempts
    .filter((attempt) => attempt.status === 'Completed')
    .reduce((latest, attempt) => Math.max(latest, attempt.number), 0);
  const notAssessedSkillIds = new Set(knowledgeGapData?.notAssessedSkillIds ?? []);
  const notAssessedCount = skillIds.filter(id => notAssessedSkillIds.has(id)).length;
  const allStudyGaps = buildStudyGaps(knowledgeGapData?.objectiveSuggestions ?? [], storedTasks);
  const studyGaps = allStudyGaps.filter(gap => gap.recommended.length > 0);
  const otherObjectives = allStudyGaps.map(({ objective, coveredIds }) => ({
    ...objective, criteria: objective.criteria.filter(item => !isCriterionRecommended(item) && !coveredIds.has(item.criterionId)),
  })).filter(objective => objective.criteria.length > 0);
  const criterionCounts = studyGaps.reduce((counts, gap) => ({
    recommended: counts.recommended + gap.recommended.length,
    remaining: counts.remaining + gap.remaining,
  }), { recommended: 0, remaining: 0 });
  const history = storedTasks.filter(isRecheckHistory);
  const legacyHistory = storedTasks.filter(task => !isSelfStudyTask(task) && task.status === 'DONE' && !isRecheckHistory(task));
  const tasks = storedTasks.map((task) => ({
    ...task,
    gapNeedsConfirmation: !task.checklist.some(item => item.recheckState) && (task.gapSourceObjectiveId ? Boolean(
      task.status !== 'DONE' && task.checklist.some(item => item.sourceCriterionId)
      && task.checklist.filter(item => item.sourceCriterionId).every(item => {
        const criterion = knowledgeGapData?.objectiveSuggestions?.find(o => o.objectiveId === task.gapSourceObjectiveId)
          ?.criteria.find(c => c.criterionId === item.sourceCriterionId);
        return criterion && ['DEMONSTRATED_AT_TARGET', 'DEMONSTRATED_ABOVE_TARGET'].includes(criterion.assessment)
          && (criterion.lastAssessment?.attemptNumber ?? 0) > (item.sourceAttemptNumber ?? task.gapSourceAttemptNumber ?? 0);
      })
    ) : Boolean(
      knowledgeGapData?.completedAttempts && task.status !== 'DONE' && task.gapSourceSkillId
      && latestAssessmentAttemptNumber > (task.gapSourceAttemptNumber ?? 0)
      && !improvementSkillIds.has(task.gapSourceSkillId)
      && !notAssessedSkillIds.has(task.gapSourceSkillId)
    )),
  }));
  const selectedTask = tasks.find(task => task.id === selectedTaskId);
  const viewTasks = tasks.filter(task => studyTrackForTask(task) === track
    && (track === 'self-study' || task.status !== 'DONE' || (!isMindMap && isRecheckHistory(task))));
  const query = normalizeTaskSearch(taskFilters.query);
  const skillOptions = [...new Set(viewTasks.flatMap((task) => task.skillId ? [task.skillId] : []))]
    .sort((a, b) => skillLabel(a).localeCompare(skillLabel(b), 'vi'));
  const selectedSkillIds = taskFilters.skillId && taskFilters.skillId !== noTaskSkill ? new Set([taskFilters.skillId]) : null;
  const taskById = new Map(tasks.map((task) => [task.id, task]));
  function hasSkillInTaskLineage(task: StudyTask, skills: ReadonlySet<string>) {
    let current: StudyTask | undefined = task;
    while (current) {
      if (current.skillId && skills.has(current.skillId)) return true;
      current = current.parentTaskId == null ? undefined : taskById.get(current.parentTaskId);
    }
    return false;
  }
  const matchingTasks = viewTasks.filter((task) => {
    if (query && !normalizeTaskSearch(task.title).includes(query)) return false;
    if (taskFilters.skillId === noTaskSkill && task.skillId) return false;
    if (selectedSkillIds && !hasSkillInTaskLineage(task, selectedSkillIds)) return false;
    if (taskFilters.improvementOnly && !hasSkillInTaskLineage(task, improvementSkillIds)) return false;
    if (taskFilters.checklistOpenOnly && !task.checklist.some(item => !isStudyCriterion(item) && !item.isCompleted)) return false;
    return true;
  });
  const matchingTaskIds = new Set(matchingTasks.map(({ id }) => id));
  const visibleTaskIds = new Set(matchingTaskIds);
  for (const task of matchingTasks) {
    let parentId = task.parentTaskId;
    while (parentId != null && !visibleTaskIds.has(parentId)) {
      visibleTaskIds.add(parentId);
      parentId = taskById.get(parentId)?.parentTaskId;
    }
  }
  const visibleTasks = viewTasks.filter((task) => visibleTaskIds.has(task.id));
  const advancedFilterCount = [taskFilters.skillId, taskFilters.improvementOnly, taskFilters.checklistOpenOnly].filter(Boolean).length;
  const hasActiveTaskFilters = Boolean(query || advancedFilterCount);

  const gapRefresh = useRef(gaps.refresh);
  gapRefresh.current = gaps.refresh;
  const planRefresh = useRef(refreshQuietly);
  planRefresh.current = refreshQuietly;
  useEffect(() => {
    let lastRefresh = 0;
    const refreshGaps = () => {
      if (document.visibilityState !== 'visible' || Date.now() - lastRefresh < 1500) return;
      lastRefresh = Date.now();
      gapRefresh.current();
      void planRefresh.current();
    };
    window.addEventListener('focus', refreshGaps);
    document.addEventListener('visibilitychange', refreshGaps);
    return () => {
      window.removeEventListener('focus', refreshGaps);
      document.removeEventListener('visibilitychange', refreshGaps);
    };
  }, []);

  useEffect(() => {
    if (completedTaskId === null) return;
    const timer = window.setTimeout(() => setCompletedTaskId(null), 650);
    return () => window.clearTimeout(timer);
  }, [completedTaskId]);

  useEffect(() => () => {
    if (attentionTimerRef.current !== null) window.clearTimeout(attentionTimerRef.current);
  }, []);

  useEffect(() => {
    if (!focusRequest || isMindMap) return;
    const frame = window.requestAnimationFrame(() => {
      const card = document.querySelector<HTMLElement>(`[data-task-card-id="${focusRequest.taskId}"]`);
      if (!card) return;
      card.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
      const button = card.querySelector<HTMLButtonElement>(':scope > button[draggable]');
      button?.focus({ preventScroll: true });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [focusRequest, isMindMap]);

  useEffect(() => {
    function handlePointerDown(event: PointerEvent) {
      const target = event.target;
      if (!(target instanceof Element)) return;

      const filters = filtersDetailsRef.current;
      if (filters?.open && !filters.contains(target)) filters.open = false;

      if (
        selectedTaskId !== null &&
        !target.closest('[data-task-inspector], [data-kanban-task-id], [data-task-id], [role="dialog"], [data-slot="dialog-overlay"], [data-slot="dialog-content"], [data-slot="dialog-portal"]')
      ) {
        setSelectedTaskId(null);
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key !== 'Escape' || document.querySelector('[role="dialog"]')) return;
      const filters = filtersDetailsRef.current;
      if (filters?.open) {
        filters.open = false;
        filters.querySelector('summary')?.focus();
        return;
      }
      if (selectedTaskId !== null) setSelectedTaskId(null);
    }

    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [selectedTaskId]);

  function selectTrack(next: StudyTrack) {
    setPreferredTrack(next);
    if (next !== track) {
      setTaskFilters(emptyTaskFilters);
      setFocusRequest(null);
    }
  }

  async function createTask(task: NewStudyTask) {
    const result = await save(() => studyPlans.createTask(profile.id, task));
    if (result) {
      selectTrack(task.gapOrigin || task.checklistOrigins?.some(item => item.sourceCriterionId) ? 'interview' : 'self-study');
      setSelectedTaskId(null);
      if (isMindMap) {
        setTaskFilters(emptyTaskFilters);
        setFocusRequest({ taskId: result.value.id, seq: Date.now() });
      }
    }
    return Boolean(result);
  }

  function openGapDraft(gap: StudyGap) {
    if (disabled || gap.remaining === 0) return;
    setGapDraft({ objective: gap.objective, coveredIds: gap.coveredIds });
  }

  async function createSuggestedTask(task: NewStudyTask) {
    const saved = await createTask(task);
    if (saved) {
      setGapDraft(null);
      setScopeOpen(false);
    }
    return saved;
  }

  function openTask(taskId: number | null) {
    const targetTrack = studyTrackForTask(storedTasks.find(task => task.id === taskId));
    if (targetTrack) selectTrack(targetTrack);
    setSelectedTaskId(taskId);
  }

  function guardParentDone(task: StudyTask, nextStatus?: StudyTaskStatus): boolean {
    if (nextStatus !== 'DONE') return true;
    if (task.status !== 'DONE' && !isSelfStudyTask(task) && !hasVerifiedStudyCriteria(task)) {
      toast.error('Thẻ chuyển sang Đã kiểm chứng đạt khi kết quả kiểm chứng xác nhận đạt tiêu chí.');
      return false;
    }
    const incomplete = findIncompleteDescendants(storedTasks, task.id);
    if (incomplete.length === 0) return true;
    toast.error('Hoàn thành các đầu việc con trước khi đánh dấu đầu việc cha là đã xong.');
    setSelectedTaskId(null);
    const childTrack = studyTrackForTask(incomplete[0]);
    if (childTrack) selectTrack(childTrack);
    setTaskFilters(emptyTaskFilters);
    setAttentionTaskIds(new Set(incomplete.map((item) => item.id)));
    if (attentionTimerRef.current !== null) window.clearTimeout(attentionTimerRef.current);
    attentionTimerRef.current = window.setTimeout(() => setAttentionTaskIds(new Set()), 3200);
    setFocusRequest({ taskId: incomplete[0].id, seq: Date.now() });
    return false;
  }

  async function updateTask(task: StudyTask, update: StudyTaskUpdate) {
    if (!guardParentDone(task, update.status)) return false;
    const { title, skillId, notes, status, sortOrder } = task;
    const result = await save(() => studyPlans.updateTask(profile.id, task.id, { title, skillId, notes, status, sortOrder, ...update }));
    if (result && status !== 'DONE' && update.status === 'DONE') setCompletedTaskId(task.id);
    return Boolean(result);
  }

  async function moveTask(task: StudyTask, status: StudyTaskStatus, beforeTaskId?: number | null) {
    if (!guardParentDone(task, status)) return false;
    if (beforeTaskId === undefined) return updateTask(task, { status });
    const result = await save(() => studyPlans.moveTask(profile.id, task.id, status, beforeTaskId));
    if (result && task.status !== 'DONE' && status === 'DONE') setCompletedTaskId(task.id);
    return Boolean(result);
  }

  async function changeTaskParent(task: StudyTask, parentTaskId: number | null, status?: StudyTaskStatus) {
    if (!guardParentDone(task, status)) return false;
    const result = await save(() => studyPlans.updateTaskParent(profile.id, task.id, parentTaskId, status));
    if (result && task.status !== 'DONE' && status === 'DONE') setCompletedTaskId(task.id);
    return Boolean(result);
  }

  async function toggleChecklistItem(taskId: number, item: StudyChecklistItem) {
    return Boolean(await save(() => studyPlans.updateChecklist(profile.id, taskId, { ...item, isCompleted: !item.isCompleted })));
  }

  async function deleteTask(task: StudyTask) {
    const result = await save(() => studyPlans.deleteTask(profile.id, task.id));
    if (result) {
      setSelectedTaskId((id) => id === task.id ? null : id);
    }
    return Boolean(result);
  }

  const selectedCriterionSuggestions = selectedTask?.gapSourceObjectiveId
    ? knowledgeGapData?.objectiveSuggestions.find(o => o.objectiveId === selectedTask.gapSourceObjectiveId)?.criteria
    : undefined;
  const inspector = selectedTask && <PracticeTaskInspector key={selectedTask.id} task={selectedTask} profileId={profile.id}
    disabled={disabled || queue.starting} skillIds={skillIds} onUpdate={(update) => updateTask(selectedTask, update)}
    onCreateSubtask={createTask}
    onDelete={() => deleteTask(selectedTask)}
    hasOpenSubtasks={findIncompleteDescendants(storedTasks, selectedTask.id).length > 0}
    criterionSuggestions={selectedCriterionSuggestions}
    nextRecheck={!isSelfStudyTask(selectedTask) && queue.waiting.length > 0 && !queue.active ? () => void queue.start() : undefined}
    checklist={{
      add: async (content, sortOrder) => Boolean(await save(() => studyPlans.addChecklist(profile.id, selectedTask.id, content, sortOrder))),
      update: async (item) => Boolean(await save(() => studyPlans.updateChecklist(profile.id, selectedTask.id, item))),
      remove: (item) => save(() => studyPlans.deleteChecklist(profile.id, selectedTask.id, item.id)),
    }}
    criterionActions={{
      activeItemId: queue.active?.target.checklistItemId,
      ready: async (item, ready) => Boolean(await save(() => studyPlans.updateChecklist(profile.id, selectedTask.id, item, ready))),
      start: (item) => queue.start({ taskId: selectedTask.id, checklistItemId: item.id }),
      confirm: async (itemId, sessionId) => {
        const confirmed = await save(async () => {
          await studyPlans.confirmRecheck(profile.id, selectedTask.id, itemId, sessionId);
          return true;
        });
        if (confirmed) gaps.refresh();
        return Boolean(confirmed);
      },
    }}
    resources={{
      add: async (title, url) => Boolean(await save(() => studyPlans.addResource(profile.id, selectedTask.id, title, url))),
      update: async (resource, title, url) => Boolean(await save(() => studyPlans.updateResource(profile.id, selectedTask.id, resource.id, title, url))),
      upload: async (file) => Boolean(await save(() => studyPlans.uploadResource(profile.id, selectedTask.id, file))),
      download: (resource) => studyPlans.downloadResource(profile.id, selectedTask.id, resource.id),
      remove: (resource) => save(() => studyPlans.deleteResource(profile.id, selectedTask.id, resource.id)),
    }}
    onClose={() => setSelectedTaskId(null)} />;

  const scopeDialog = (
    <Dialog open={scopeOpen} onOpenChange={open => {
      if (open && hasAssessment && !isMindMap) selectTrack('interview');
      setScopeOpen(open);
    }}>
      <DialogTrigger render={<Button type="button" size="lg" variant={hasAssessment ? 'default' : 'outline'}
        className="h-auto min-h-9 max-w-full py-1.5 whitespace-normal text-left" />}>
        <Radar size={16} aria-hidden="true" /> {studyScopeAction}
      </DialogTrigger>
      <DialogContent showCloseButton={false} className={cn(styles.taskDialog,
        'flex max-h-[calc(100dvh-2rem)] flex-col gap-0 overflow-hidden p-0', hasAssessment && 'sm:max-w-3xl')}>
        <DialogHeader className="shrink-0 border-b px-4 py-4 pr-12">
          <DialogTitle>{profile.jdOnly ? 'Kỹ năng trong JD' : hasAssessment ? 'Tiêu chí cần ôn' : studyScopeAction}</DialogTitle>
        </DialogHeader>
        <DialogClose aria-label="Đóng" render={<Button type="button" variant="ghost" size="icon-sm" className="absolute top-2 right-2" />}>
          <X aria-hidden="true" />
        </DialogClose>
        <div className="min-h-0 overflow-y-auto p-4">
          {profile.jdOnly ? (
            <ul className="flex flex-wrap gap-2">
              {profile.skills.map(({ id, name }) => (
                <li key={id} className="rounded-md bg-muted px-2.5 py-1.5 text-sm">{skillLabel(id, name)}</li>
              ))}
            </ul>
          ) : (
            <>
              {hasAssessment && (
                <div className="mb-3 border-b pb-2 text-sm">
                  <Link href={`/applications/${profile.id}#competency`} className="font-medium text-(--practice-accent-text) hover:underline">
                    Xem đánh giá năng lực
                  </Link>
                </div>
              )}
              <KnowledgeGaps profile={profile} request={gaps} items={studyGaps}
                actions={{ disabled, add: openGapDraft, openTask: taskId => { setScopeOpen(false); openTask(taskId); } }} />
              {hasAssessment && otherObjectives.length > 0 && (
                <div className="mt-3 border-t pt-3">
                  <StudyTaskCreateDialog skillIds={skillIds} objectives={otherObjectives} onCreate={createSuggestedTask}
                    disabled={disabled} triggerVariant="outline" />
                </div>
              )}
            </>
          )}
        </div>
        {gapDraft && <StudyGapTaskDialog key={gapDraft.objective.objectiveId} objective={gapDraft.objective}
          coveredIds={gapDraft.coveredIds} disabled={disabled} onCreate={createSuggestedTask} onClose={() => setGapDraft(null)} />}
      </DialogContent>
    </Dialog>
  );

  const kanban = (
    <div className="space-y-3">
      <StudyKanban key={track} track={track} queue={queue} tasks={visibleTasks} selectedTaskId={selectedTaskId}
        onCreate={createTask} onSelect={openTask} onMove={moveTask} onChangeParent={changeTaskParent}
        onToggleChecklist={toggleChecklistItem} completedTaskId={completedTaskId} attentionTaskIds={attentionTaskIds}
        disabled={disabled} hasActiveFilters={hasActiveTaskFilters} />
      {track === 'interview' && (
        <StudyTaskHistory title="Thẻ cũ đã đóng" tasks={legacyHistory} profileId={profile.id} onOpen={openTask} />
      )}
    </div>
  );

  const currentView = isMindMap ? (
    <section aria-label="Mind Map" className={styles.mindMapWorkspace}>
      <PracticeMindMap
        key={track}
        title={plan.title}
        subtitle={profile.jdOnly ? '' : profile.roleTitle}
        tasks={viewTasks}
        track={track}
        positions={mindMapPositions[track]}
        onPosition={(id, point) => setMindMapPositions(current => ({ ...current, [track]: { ...current[track], [id]: point } }))}
        onResetPositions={() => setMindMapPositions(current => ({ ...current, [track]: {} }))}
        gaps={track === 'interview' ? knowledgeGapData ?? undefined : undefined}
        selectedTaskId={selectedTaskId}
        onSelect={openTask}
        disabled={disabled}
        filterTaskIds={visibleTaskIds}
        matchingTaskIds={matchingTaskIds}
        hasTaskFilters={hasActiveTaskFilters}
        onMove={moveTask}
        onChangeParent={changeTaskParent}
        completedTaskId={completedTaskId}
        attentionTaskIds={attentionTaskIds}
        focusTaskRequest={focusRequest}
      />
    </section>
  ) : kanban;

  return (
    <div className="space-y-3">
      {(error || needsRefresh) && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-destructive/20 bg-card p-3 text-sm">
          <span>{error ?? 'Hãy tải lại kế hoạch để đồng bộ dữ liệu.'}</span>
          {needsRefresh && <Button type="button" size="sm" variant="outline" disabled={pending} onClick={() => void reload()}>Tải lại kế hoạch</Button>}
        </div>
      )}
      <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b pb-2">
        <div className="flex min-w-0 flex-1 basis-full items-center gap-1.5 md:basis-auto">
          <Link href="/practice" aria-label="Kế hoạch ôn tập" title="Kế hoạch ôn tập"
            className={cn(toolbarButton, 'size-9 px-0')}>
            <ArrowLeft size={17} aria-hidden="true" />
          </Link>
          <h1 className="min-w-0 text-lg leading-tight font-semibold tracking-tight wrap-anywhere sm:text-xl">{plan.title}</h1>
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-1.5">
          {(track === 'interview' || !hasAssessment) && scopeDialog}
          {track === 'self-study' && <StudyTaskCreateDialog skillIds={skillIds} onCreate={createTask} disabled={disabled} />}
          <StudyPlanOverview tasks={storedTasks} description={plan.description}
            interviewContext={profile.jdOnly ? undefined : describeInterviewTrack(gaps, criterionCounts)}
            application={profile.jdOnly ? undefined : { href: `/applications/${profile.id}`, label: profile.roleTitle || 'Xem hồ sơ ứng tuyển' }} />
        </div>
      </header>

      <Tabs value={track} onValueChange={value => {
        if (value === 'self-study' || value === 'interview') selectTrack(value);
      }} className="gap-3">
        <div className="relative flex flex-wrap items-center gap-x-4 gap-y-2">
          <div className="flex min-w-0 flex-wrap items-center gap-2.5">
            <h2 className="text-lg font-semibold tracking-tight">Đầu việc</h2>
            <div role="group" aria-label="Chế độ xem kế hoạch" className={cn(styles.segmentedControl, 'flex w-fit items-center gap-0.5 rounded-lg border')}>
              {planViews.map(({ value, label, Icon }) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={view === value}
                  onClick={() => { setView(value); setFocusRequest(null); }}
                  className={cn(toolbarButton, styles.segmentedOption, 'h-8 rounded-md border border-transparent px-2.5')}
                >
                  <Icon size={15} aria-hidden="true" />
                  {label}
                </button>
              ))}
            </div>
          </div>
          {!profile.jdOnly && (
            <TabsList aria-label="Luồng ôn luyện" className={cn(styles.segmentedControl, 'group-data-horizontal/tabs:h-auto w-full flex-wrap justify-start rounded-lg border sm:w-fit')}>
              {studyTracks.map(({ value, label }) => (
                <TabsTrigger key={value} value={value} className={cn(styles.segmentedOption, 'min-h-8 rounded-md px-3 whitespace-normal data-active:border-transparent data-active:bg-segmented-active data-active:font-medium data-active:text-text-primary data-active:shadow-xs sm:flex-none sm:whitespace-nowrap')}>{label}</TabsTrigger>
              ))}
            </TabsList>
          )}
          <div className="ml-auto flex w-full min-w-0 flex-wrap items-center justify-end gap-1.5 sm:w-auto">
            <div role="search" aria-label="Tìm và lọc đầu việc" className="flex min-w-0 flex-1 basis-40 items-center gap-1.5 sm:flex-none">
              <div className="relative min-w-0 flex-1 sm:w-56">
                <label htmlFor="practice-task-search" className="sr-only">Tìm theo tên đầu việc</label>
                <Search size={15} aria-hidden="true" className="pointer-events-none absolute inset-y-0 left-2.5 my-auto text-(--practice-muted)" />
                <Input
                  id="practice-task-search"
                  type="search"
                  value={taskFilters.query}
                  onChange={(event) => setTaskFilters((current) => ({ ...current, query: event.target.value }))}
                  placeholder="Tìm thẻ"
                  className="h-9 rounded-lg pl-8 text-sm shadow-none"
                />
              </div>
              <details name="practice-board-tools" ref={filtersDetailsRef} className="group/filter sm:relative">
                <summary className={cn(toolbarSummary, 'px-2.5 group-open/filter:bg-control-hover', advancedFilterCount > 0 && 'border-emerald-soft-border bg-emerald-soft text-emerald-soft-text')}>
                  <SlidersHorizontal size={15} aria-hidden="true" />
                  Lọc{advancedFilterCount > 0 && <span className="rounded bg-surface px-1.5 text-xs tabular-nums text-emerald-soft-text">{advancedFilterCount}</span>}
                </summary>
                <div className={cn(toolbarPopup, 'space-y-3 p-3 text-sm sm:w-64')}>
                  <div className="grid gap-1.5">
                    <label htmlFor="practice-skill-filter" className="font-medium">Kỹ năng</label>
                    <select
                      id="practice-skill-filter"
                      value={taskFilters.skillId}
                      onChange={(event) => setTaskFilters((current) => ({ ...current, skillId: event.target.value }))}
                      className="h-9 w-full rounded-lg border border-border-strong bg-input-bg px-2 text-text-primary focus-visible:outline-2 focus-visible:outline-ring"
                    >
                      <option value="">Tất cả kỹ năng</option>
                      <option value={noTaskSkill}>Chưa gắn kỹ năng</option>
                      {skillOptions.map((skillId) => <option key={skillId} value={skillId}>{skillLabel(skillId)}</option>)}
                    </select>
                  </div>
                  <div className="grid gap-2">
                    {!profile.jdOnly && track === 'interview' && (
                      <label className="flex min-h-7 cursor-pointer items-center gap-2 has-disabled:cursor-not-allowed has-disabled:opacity-60">
                        <input
                          type="checkbox"
                          className="size-4 shrink-0 accent-(--practice-primary)"
                          checked={taskFilters.improvementOnly}
                          disabled={gaps.state.status !== 'ready'}
                          onChange={(event) => setTaskFilters((current) => ({ ...current, improvementOnly: event.target.checked }))}
                        />
                        Kỹ năng cần cải thiện
                      </label>
                    )}
                    <label className="flex min-h-7 cursor-pointer items-center gap-2">
                      <input
                        type="checkbox"
                        className="size-4 shrink-0 accent-(--practice-primary)"
                        checked={taskFilters.checklistOpenOnly}
                        onChange={(event) => setTaskFilters((current) => ({ ...current, checklistOpenOnly: event.target.checked }))}
                      />
                      Checklist còn việc
                    </label>
                  </div>
                </div>
              </details>
            </div>
            {isMindMap && track === 'interview' && <StudyRecheckQueue queue={queue} disabled={disabled} onOpen={openTask} />}
          </div>
        </div>
        {hasActiveTaskFilters && (
          <div className="flex items-center justify-between gap-2 px-1 text-xs text-(--practice-muted)">
            <span role="status" className="tabular-nums">{matchingTasks.length}/{viewTasks.length} đầu việc phù hợp</span>
            <Button type="button" size="sm" variant="ghost" onClick={() => setTaskFilters(emptyTaskFilters)}>
              <X aria-hidden="true" /> Xóa lọc
            </Button>
          </div>
        )}
        {profile.jdOnly ? currentView : studyTracks.map(({ value }) => (
          <TabsContent key={value} value={value} className="space-y-3">
            {track === value && value === 'interview' && knowledgeGapData && skillIds.length > 0 && (
              <section aria-label="Phạm vi đánh giá" className="flex flex-wrap items-center gap-x-4 gap-y-1 px-1 text-sm">
                <p className="text-text-secondary">
                  Đã kiểm tra <strong className="text-text-primary tabular-nums">{skillIds.length - notAssessedCount}/{skillIds.length}</strong> kỹ năng
                </p>
                {notAssessedCount > 0 && (
                  <Link
                    href={`/applications/${profile.id}?skillFilter=unassessed#competency`}
                    className="inline-flex min-h-8 items-center gap-1 rounded-sm font-medium text-(--practice-accent-text) hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                  >
                    Xem {notAssessedCount} kỹ năng chưa đánh giá <ArrowRight size={14} aria-hidden="true" />
                  </Link>
                )}
              </section>
            )}
            {track === value && currentView}
          </TabsContent>
        ))}
      </Tabs>
      {isMindMap && track === 'interview' && (
        <div className="space-y-3">
          <StudyTaskHistory title="Lịch sử kiểm chứng đạt" tasks={history} profileId={profile.id} onOpen={openTask} />
          <StudyTaskHistory title="Thẻ cũ đã đóng" tasks={legacyHistory} profileId={profile.id} onOpen={openTask} />
        </div>
      )}
      {inspector}
    </div>
  );
}
