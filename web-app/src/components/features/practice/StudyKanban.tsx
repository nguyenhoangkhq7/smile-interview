'use client';

import { useEffect, useId, useRef, useState, type DragEvent } from 'react';
import { BookOpen, Check, ChevronDown, Circle, CircleCheck, Clock3, ListChecks, Plus, X } from 'lucide-react';
import { formatProfileDate, skillLabel } from '@/components/features/applications/applicationUi';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { canRecheck } from '@/lib/studyRecheck';
import { cn } from '@/lib/utils';
import { isSelfStudyTask, isStudyCriterion, recheckStateLabels, studyTaskTones, type NewStudyTask, type StudyChecklistItem, type StudyTask, type StudyTaskStatus, type StudyTrack } from './studyPlan';
import styles from './practice.module.css';
import { useStudyTaskDrag } from './useStudyTaskDrag';
import { StudyRecheckColumnActions, StudyRecheckSelection, type StudyQueue } from './StudyRecheckQueue';

type BoardStage = StudyTaskStatus | 'READY';
const stageIcons = { TODO: Circle, IN_PROGRESS: Circle, READY: Clock3, DONE: CircleCheck };
const boardColumns: Record<StudyTrack, readonly { stage: BoardStage; label: string; movable: boolean }[]> = {
  'self-study': [
    { stage: 'TODO', label: 'Cần làm', movable: true },
    { stage: 'IN_PROGRESS', label: 'Đang làm', movable: true },
    { stage: 'DONE', label: 'Đã hoàn thành', movable: true },
  ],
  interview: [
    { stage: 'TODO', label: 'Cần ôn', movable: true },
    { stage: 'IN_PROGRESS', label: 'Đang ôn', movable: true },
    { stage: 'READY', label: 'Chờ kiểm chứng', movable: false },
    { stage: 'DONE', label: 'Đã kiểm chứng đạt', movable: false },
  ],
};

function stageForTask(task: StudyTask, track: StudyTrack): BoardStage {
  if (track === 'interview' && task.status !== 'DONE' && task.checklist.some(canRecheck)) return 'READY';
  return task.status;
}

interface StudyKanbanProps {
  track: StudyTrack;
  queue: StudyQueue;
  tasks: readonly StudyTask[];
  selectedTaskId: number | null;
  disabled: boolean;
  hasActiveFilters: boolean;
  completedTaskId: number | null;
  attentionTaskIds?: ReadonlySet<number>;
  onSelect: (id: number) => void;
  onMove: (task: StudyTask, status: StudyTaskStatus, beforeTaskId?: number | null) => Promise<boolean>;
  onChangeParent: (task: StudyTask, parentTaskId: number | null, status?: StudyTaskStatus) => Promise<boolean>;
  onToggleChecklist: (taskId: number, item: StudyChecklistItem) => Promise<boolean>;
  onCreate: (task: NewStudyTask) => Promise<boolean>;
}

interface StudyTaskCardProps {
  task: StudyTask;
  children: readonly StudyTask[];
  childrenById: ReadonlyMap<number, readonly StudyTask[]>;
  selectedTaskId: number | null;
  draggingId: number | null;
  draggable: boolean;
  recheck?: { queue: StudyQueue; disabled: boolean; selecting: boolean };
  completedTaskId: number | null;
  attentionTaskIds?: ReadonlySet<number>;
  nestTargetId: number | null;
  nestingTaskId: number | null;
  onSelect: (task: StudyTask) => void;
  onDragStart: (event: DragEvent<HTMLButtonElement>, task: StudyTask) => void;
  onDragEnd: () => void;
  onDropOnTask: (event: DragEvent<HTMLElement>, target: StudyTask, action?: 'preview' | 'leave') => void;
  onComplete: (task: StudyTask) => void;
  onToggleChecklist: (taskId: number, item: StudyChecklistItem) => Promise<boolean>;
}

function StudyTaskCard({ task, children, childrenById, selectedTaskId, draggingId, draggable, recheck, completedTaskId, attentionTaskIds, nestTargetId, nestingTaskId, onSelect, onDragStart, onDragEnd, onDropOnTask, onComplete, onToggleChecklist }: StudyTaskCardProps) {
  const [checklistOpen, setChecklistOpen] = useState(false);
  const pointerStartRef = useRef<{ x: number; y: number } | null>(null);
  const pointerMovedRef = useRef(false);
  const activities = task.checklist.filter(item => !isStudyCriterion(item));
  const completed = activities.filter(item => item.isCompleted).length;
  const criterion = task.checklist.find(isStudyCriterion);
  const state = task.checklist.find(item => item.recheckState)?.recheckState;
  const activeTarget = recheck?.queue.active?.target;
  const activelyRechecking = activeTarget?.taskId === task.id;
  const stateLabel = activelyRechecking ? 'Đang kiểm chứng' : state && state !== 'STUDYING' ? recheckStateLabels[state] : null;
  const verifiedAt = state === 'VERIFIED' ? criterion?.completedAt : null;
  const selfStudy = isSelfStudyTask(task);
  const checklistLabel = `${completed}/${activities.length} mục checklist hoàn thành`;

  return (
    <div data-task-card-id={task.id}
      data-selected={selectedTaskId === task.id || undefined}
      data-attention={attentionTaskIds?.has(task.id) ? 'true' : undefined}
      onDragOver={(event) => {
        if (!selfStudy || !draggable || draggingId == null) return;
        event.preventDefault();
        event.stopPropagation();
        event.dataTransfer.dropEffect = 'move';
        if (draggingId !== task.id) onDropOnTask(event, task, 'preview');
      }}
      onDragLeave={selfStudy ? (event) => { if (!(event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget))) onDropOnTask(event, task, 'leave'); } : undefined}
      onDrop={selfStudy && draggable ? event => onDropOnTask(event, task) : undefined}
      className={cn(styles.kanbanTaskCard, 'group/card relative rounded-lg border', nestTargetId === task.id && styles.kanbanNestingTarget, nestingTaskId === task.id && styles.kanbanNestedArrival)}>
      {task.status === 'DONE' ? (
        <CircleCheck size={16} className="pointer-events-none absolute top-3 right-3 text-(--practice-green)" aria-hidden="true" />
      ) : selfStudy ? (
        <button type="button"
        disabled={!draggable}
        aria-label={task.gapNeedsConfirmation ? `Xác nhận ${task.title} đã được xử lý` : `Đánh dấu ${task.title} đã hoàn thành`}
        title={task.gapNeedsConfirmation ? 'Xác nhận đã xử lý theo kết quả phỏng vấn mới' : 'Đánh dấu hoàn thành'}
        className="absolute top-1.5 right-1.5 z-10 grid size-7 cursor-pointer place-items-center rounded-md text-(--practice-muted) transition-colors hover:bg-(--practice-green-bg) hover:text-(--practice-green) focus-visible:outline-2 focus-visible:outline-(--practice-primary) disabled:opacity-40"
        onClick={(event) => { event.stopPropagation(); onComplete(task); }}>
          <Circle size={16} className="group-hover/card:hidden" aria-hidden="true" />
          <Check size={16} className="hidden group-hover/card:block" aria-hidden="true" />
        </button>
      ) : null}
      <button type="button" aria-pressed={selectedTaskId === task.id} aria-label={task.title} data-completed={completedTaskId === task.id || undefined}
        draggable={draggable}
        onPointerDown={(event) => {
          pointerStartRef.current = { x: event.clientX, y: event.clientY };
          pointerMovedRef.current = false;
        }}
        onPointerMove={(event) => {
          if (!pointerStartRef.current || pointerMovedRef.current) return;
          if (Math.hypot(event.clientX - pointerStartRef.current.x, event.clientY - pointerStartRef.current.y) > 5) {
            pointerMovedRef.current = true;
          }
        }}
        onClick={(event) => {
          const moved = event.detail > 0 && (pointerMovedRef.current || (
            pointerStartRef.current !== null &&
            Math.hypot(event.clientX - pointerStartRef.current.x, event.clientY - pointerStartRef.current.y) > 5
          ));
          pointerStartRef.current = null;
          pointerMovedRef.current = false;
          if (draggingId !== null || moved) {
            event.preventDefault();
            return;
          }
          onSelect(task);
        }}
        onDragStart={(event) => {
          pointerStartRef.current = null;
          pointerMovedRef.current = true;
          onDragStart(event, task);
        }}
        onDragEnd={() => {
          pointerStartRef.current = null;
          onDragEnd();
        }}
        className={cn(styles.kanbanCard, 'block w-full min-w-0 rounded-lg py-3 pr-10 pl-3 text-left select-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-(--practice-primary)', draggable ? 'cursor-grab active:cursor-grabbing' : 'cursor-pointer', draggingId === task.id && 'opacity-45')}>
        <span title={task.title} className="line-clamp-2 text-sm leading-snug font-semibold wrap-anywhere">{task.title}</span>
        {selfStudy && <span className="mt-1.5 inline-flex w-fit items-center gap-1 rounded border border-border-subtle bg-recessed px-1.5 py-0.5 text-xs font-medium text-text-secondary">
          <BookOpen size={12} aria-hidden="true" /> Tự học
        </span>}
        {!criterion && !selfStudy && <span className="mt-1.5 block text-xs text-text-muted">Thẻ cũ chưa gắn tiêu chí</span>}
        {(task.skillId || task.gapNeedsConfirmation || stateLabel) && (
          <span className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
            {task.skillId && <span className="wrap-anywhere text-text-muted">{skillLabel(task.skillId)}</span>}
            {verifiedAt && <span className="text-emerald-soft-text">Đạt ngày {formatProfileDate(verifiedAt)}</span>}
            {task.gapNeedsConfirmation && <span title="Kết quả phỏng vấn mới cho thấy kỹ năng đã cải thiện" className="rounded border border-emerald-soft-border bg-emerald-soft px-1.5 py-0.5 text-[11px] font-medium text-emerald-soft-text">Đã cải thiện</span>}
            {stateLabel && <span className={cn(styles.recheckBadge, 'rounded px-1.5 py-0.5 text-xs font-medium')} data-recheck-state={activelyRechecking ? undefined : state}>
              {stateLabel}
            </span>}
          </span>
        )}
        {nestTargetId === task.id && <span aria-hidden="true" className={cn(styles.kanbanNestPlaceholder, 'mt-2 grid min-h-9 place-items-center rounded-md border border-dashed px-2 text-center text-xs font-medium text-emerald-soft-text')}>Thả để lồng thành đầu việc con</span>}
      </button>
      {recheck?.selecting && recheck.queue.eligible.filter(item => item.taskId === task.id && item.checklistItemId !== activeTarget?.checklistItemId).map(item => (
        <div key={item.checklistItemId} className="border-t px-3 py-2">
          <StudyRecheckSelection queue={recheck.queue} item={item} disabled={recheck.disabled} />
        </div>
      ))}
      {activities.length > 0 && (
        <div className="px-2 pb-1.5 text-xs">
          <button
            type="button"
            aria-expanded={checklistOpen}
            aria-label={checklistLabel}
            title={checklistOpen ? 'Thu gọn checklist' : 'Mở rộng checklist'}
            onClick={(event) => {
              event.stopPropagation();
              setChecklistOpen((open) => !open);
            }}
            className="inline-flex min-h-7 cursor-pointer items-center gap-1.5 rounded-md px-1.5 font-medium tabular-nums text-text-secondary hover:bg-control-hover hover:text-text-primary"
          >
            <ListChecks size={14} aria-hidden="true" />
            <span>{completed}/{activities.length} mục checklist</span>
            <ChevronDown size={12} className={cn(checklistOpen && 'rotate-180')} aria-hidden="true" />
          </button>
          {checklistOpen && (
            <div className="mt-0.5 grid gap-0.5 text-(--practice-muted)">
              {activities.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  disabled={!draggable}
                  aria-pressed={item.isCompleted}
                  onClick={(event) => {
                    event.stopPropagation();
                    void onToggleChecklist(task.id, item);
                  }}
                  className="flex w-full min-w-0 cursor-pointer items-start gap-1.5 rounded-md px-1.5 py-1 text-left hover:bg-control-hover disabled:cursor-not-allowed disabled:opacity-60 [&_svg]:mt-0.5"
                >
                  {item.isCompleted ? (
                    <CircleCheck size={13} className="shrink-0 text-(--practice-green)" aria-hidden="true" />
                  ) : (
                    <Circle size={13} className="shrink-0" aria-hidden="true" />
                  )}
                  <span className={cn('wrap-anywhere', item.isCompleted && 'line-through')}>{item.content}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
      {children.length > 0 && <div className="mx-2 mb-2 space-y-1.5 border-l-2 border-(--practice-blue-strong) pl-2">
        {children.map((child) => <StudyTaskCard key={child.id} task={child} children={childrenById.get(child.id) ?? []} childrenById={childrenById}
          selectedTaskId={selectedTaskId}
          draggingId={draggingId} draggable={draggable} recheck={recheck} completedTaskId={completedTaskId} attentionTaskIds={attentionTaskIds} nestTargetId={nestTargetId} nestingTaskId={nestingTaskId} onSelect={onSelect}
          onDragStart={onDragStart} onDragEnd={onDragEnd} onDropOnTask={onDropOnTask} onComplete={onComplete} onToggleChecklist={onToggleChecklist} />)}
      </div>}
    </div>
  );
}

export function StudyKanban({ track, queue, tasks, selectedTaskId, disabled, hasActiveFilters, completedTaskId, attentionTaskIds,
  onSelect, onMove, onChangeParent, onToggleChecklist, onCreate }: StudyKanbanProps) {
  const { draggingId, dropStatus, savingStatus, announcement, arrival, startDrag, finishDrag, dragOver, dragLeave, drop, finishArrival } =
    useStudyTaskDrag({ disabled, onMove });
  const [insertion, setInsertion] = useState<{ status: StudyTaskStatus; beforeId: number | null }>();
  const [nestTargetId, setNestTargetId] = useState<number | null>(null);
  const [nestingTaskId, setNestingTaskId] = useState<number | null>(null);
  const nestTimer = useRef<number | null>(null);
  const suppressSelectRef = useRef(false);
  const suppressSelectTimer = useRef<number | null>(null);
  const [addingStatus, setAddingStatus] = useState<StudyTaskStatus | null>(null);
  const [newTitle, setNewTitle] = useState('');
  const [selectingRecheck, setSelectingRecheck] = useState(false);
  const recheckListId = useId();
  const taskById = new Map(tasks.map((task) => [task.id, task]));
  const childrenById = new Map<number, StudyTask[]>();
  const nestedIds = new Set<number>();
  for (const task of tasks) {
    const parent = task.parentTaskId == null ? undefined : taskById.get(task.parentTaskId);
    if (track !== 'self-study' || !parent) continue;
    const children = childrenById.get(parent.id) ?? [];
    children.push(task);
    childrenById.set(parent.id, children);
    nestedIds.add(task.id);
  }

  function blockSelectAfterDrag() {
    suppressSelectRef.current = true;
    if (suppressSelectTimer.current !== null) window.clearTimeout(suppressSelectTimer.current);
    suppressSelectTimer.current = window.setTimeout(() => {
      suppressSelectRef.current = false;
      suppressSelectTimer.current = null;
    }, 300);
  }

  useEffect(() => () => {
    if (nestTimer.current !== null) window.clearTimeout(nestTimer.current);
    if (suppressSelectTimer.current !== null) window.clearTimeout(suppressSelectTimer.current);
  }, []);

  function nestOnDrop(event: DragEvent<HTMLElement>, target: StudyTask, action?: 'preview' | 'leave') {
    if (track !== 'self-study' || disabled) return;
    if (action === 'preview') {
      if (draggingId != null && draggingId !== target.id) setNestTargetId(target.id);
      return;
    }
    if (action === 'leave') {
      setNestTargetId((current) => current === target.id ? null : current);
      return;
    }
    if (draggingId == null) return;
    const source = taskById.get(draggingId);
    if (!source) return;
    event.preventDefault();
    event.stopPropagation();
    setNestTargetId(null);
    blockSelectAfterDrag();
    if (source.id === target.id || source.parentTaskId === target.id) return;
    let ancestor: number | null | undefined = target.parentTaskId;
    while (ancestor != null) {
      if (ancestor === source.id) return;
      ancestor = taskById.get(ancestor)?.parentTaskId;
    }
    if (event.dataTransfer.getData('text/plain') !== String(source.id)) return;
    finishDrag();
    void onChangeParent(source, target.id).then((saved) => {
      if (!saved) return;
      setNestingTaskId(source.id);
      if (nestTimer.current !== null) window.clearTimeout(nestTimer.current);
      nestTimer.current = window.setTimeout(() => setNestingTaskId(null), 700);
    });
  }

  async function addQuickTask(status: StudyTaskStatus) {
    const title = newTitle.trim();
    if (!title || disabled) return;
    const saved = await onCreate({ title, status, checklist: [] });
    if (saved) {
      setNewTitle('');
      setAddingStatus(null);
    }
  }

  function getInsertion(event: DragEvent<HTMLElement>) {
    const cards = event.currentTarget.querySelectorAll<HTMLLIElement>('[data-kanban-task-id]');
    for (const card of cards) {
      const id = Number(card.dataset.kanbanTaskId);
      const bounds = card.firstElementChild?.getBoundingClientRect();
      if (id !== draggingId && bounds && event.clientY < bounds.top + bounds.height / 2) return id;
    }
    return null;
  }
  return (
    <section aria-label="Bảng đầu việc" data-track={track} className={styles.kanbanBoard}>
      <p role="status" className="sr-only">{announcement}</p>
      {boardColumns[track].map(({ stage, label, movable }) => {
        const status = stage === 'READY' ? null : stage;
        const StageIcon = stageIcons[stage];
        const columnTasks = tasks.filter(task => stageForTask(task, track) === stage && !nestedIds.has(task.id));
        const countNested = (task: StudyTask): number => 1 + (childrenById.get(task.id) ?? []).reduce((count, child) => count + countNested(child), 0);
        const visibleCardCount = columnTasks.reduce((count, task) => count + countNested(task), 0);
        const recheck = stage === 'READY' ? { queue, disabled, selecting: selectingRecheck } : undefined;
        const canDrop = movable && !disabled;
        const canDetach = canDrop && draggingId != null && nestedIds.has(draggingId);
        const isTarget = Boolean(status && canDrop && dropStatus === status);
        const isSaving = Boolean(status && savingStatus === status);
        return (
          <section key={stage} aria-label={label}
            aria-busy={isSaving || undefined}
            data-drop-active={isTarget || isSaving || undefined}
            onDragOver={(event) => {
              if (!status || !canDrop) return;
              if (!dragOver(event, status, true)) return;
              const beforeId = getInsertion(event);
              setInsertion((current) => current?.status === status && current.beforeId === beforeId ? current : { status, beforeId });
            }}
            onDragLeave={(event) => {
              if (!status || !canDrop) return;
              dragLeave(event, status);
            }}
            onDrop={(event) => {
              if (!status || !canDrop) return;
              blockSelectAfterDrag();
              const draggedTask = draggingId == null ? undefined : taskById.get(draggingId);
              if (draggedTask && nestedIds.has(draggedTask.id)) {
                event.preventDefault();
                event.stopPropagation();
                finishDrag();
                void onChangeParent(draggedTask, null, status);
                return;
              }
              const beforeId = insertion?.status === status ? insertion.beforeId : getInsertion(event);
              const sourceIndex = columnTasks.findIndex((task) => task.id === draggingId);
              setInsertion(undefined);
              if (sourceIndex >= 0 && (columnTasks[sourceIndex + 1]?.id ?? null) === beforeId) {
                event.preventDefault();
                finishDrag();
                return;
              }
              void drop(event, status, label, beforeId);
            }}
            className={cn(styles.kanbanColumn, 'flex min-w-0 flex-col gap-2.5 rounded-xl border p-3')}>
            <div className="flex shrink-0 items-center justify-between gap-2 border-b px-1 pb-2"
              title={canDetach ? 'Thả vào tiêu đề cột để tách đầu việc khỏi thẻ cha' : undefined}
              onDragOver={(event) => { if (canDetach) { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; } }}
              onDrop={(event) => {
                if (!status || !canDetach) return;
                const draggedTask = draggingId == null ? undefined : taskById.get(draggingId);
                if (!draggedTask) return;
                event.preventDefault();
                event.stopPropagation();
                blockSelectAfterDrag();
                finishDrag();
                void onChangeParent(draggedTask, null, status);
              }}>
              <h2 className="flex items-center gap-2 text-sm font-bold"
                style={{ color: status ? studyTaskTones[status].screenColor : 'var(--tertiary)' }}>
                <StageIcon size={15} className="shrink-0" aria-hidden="true" />
                {label}
              </h2>
              <span className="text-xs font-medium tabular-nums text-(--practice-muted)">{visibleCardCount} thẻ</span>
            </div>
            {recheck && (columnTasks.length > 0 || queue.active || queue.waiting.length > 0 || selectingRecheck) && (
              <StudyRecheckColumnActions queue={queue} disabled={disabled} selecting={selectingRecheck} listId={recheckListId}
                hiddenSelectedCount={queue.waiting.filter(({ taskId }) => !taskById.has(taskId)).length}
                onToggleSelection={() => {
                  if (selectingRecheck && queue.waiting.length) queue.clearWaiting();
                  setSelectingRecheck(!selectingRecheck);
                }} />
            )}
            {columnTasks.length ? (
              <ul id={recheck ? recheckListId : undefined} tabIndex={0} aria-label={`Đầu việc: ${label}`}
                className={cn(styles.kanbanList, 'space-y-2 rounded-lg focus-visible:outline-2 focus-visible:-outline-offset-2')}>
                {columnTasks.map((task) => (
                  <li key={task.id}
                    data-kanban-task-id={task.id}
                    data-insert-before={isTarget && insertion?.status === status && insertion.beforeId === task.id || undefined}
                    data-arrival={arrival?.id === task.id && arrival.status === status ? arrival.direction : undefined}
                    className={cn(styles.kanbanCardSlot, styles.kanbanInsertion)}
                    onAnimationEnd={(event) => {
                      if (event.target === event.currentTarget) {
                        finishArrival(task);
                      }
                    }}>
                    <StudyTaskCard task={task} children={childrenById.get(task.id) ?? []} childrenById={childrenById}
                      selectedTaskId={selectedTaskId} draggingId={draggingId} draggable={canDrop} completedTaskId={completedTaskId}
                      recheck={recheck}
                      attentionTaskIds={attentionTaskIds} nestTargetId={nestTargetId} nestingTaskId={nestingTaskId}
                      onSelect={(selectedTask) => {
                        if (suppressSelectRef.current || draggingId !== null) return;
                        onSelect(selectedTask.id);
                      }}
                      onDragStart={(event, dragged) => {
                        suppressSelectRef.current = true;
                        startDrag(event, dragged);
                      }}
                      onDragEnd={() => {
                        setInsertion(undefined);
                        setNestTargetId(null);
                        blockSelectAfterDrag();
                        finishDrag();
                      }}
                      onDropOnTask={nestOnDrop}
                      onComplete={(completedTask) => { void onMove(completedTask, 'DONE'); }}
                      onToggleChecklist={onToggleChecklist} />
                  </li>
                ))}
                <li aria-hidden="true" className={styles.kanbanEndInsertion}
                  data-insert-before={isTarget && insertion?.status === status && insertion.beforeId === null || undefined} />
              </ul>
            ) : (
              <p id={recheck ? recheckListId : undefined} className="rounded-lg border border-dashed border-border-dropzone px-3 py-5 text-center text-xs text-text-muted">
                {isSaving ? 'Đang chuyển…' : isTarget ? 'Thả vào đây' : hasActiveFilters ? 'Không có đầu việc phù hợp'
                  : stage === 'READY' ? 'Đánh dấu sẵn sàng trong thẻ sau khi ôn xong.'
                    : track === 'interview' && stage === 'DONE' ? 'Thẻ đạt sẽ xuất hiện ở đây.' : 'Chưa có đầu việc'}
              </p>
            )}
            {track === 'self-study' && status && (addingStatus === status ? (
              <form className="space-y-2 rounded-lg border border-border-subtle bg-card-nested p-2 shadow-card-nested" onSubmit={(event) => { event.preventDefault(); void addQuickTask(status); }}>
                <Input autoFocus aria-label={`Tên đầu việc mới trong ${label}`} maxLength={160} placeholder="Tên đầu việc…" value={newTitle}
                  onChange={(event) => setNewTitle(event.target.value)} className="h-9 px-2 text-sm shadow-none" />
                <div className="flex items-center gap-1.5">
                  <Button type="submit" size="sm" disabled={disabled || !newTitle.trim()} className="h-8">Thêm thẻ</Button>
                  <Button type="button" size="icon-sm" variant="ghost" aria-label="Hủy thêm đầu việc" onClick={() => { setAddingStatus(null); setNewTitle(''); }}><X aria-hidden="true" /></Button>
                </div>
              </form>
            ) : (
              <Button type="button" variant="ghost" disabled={disabled} onClick={() => { setAddingStatus(status); setNewTitle(''); }}
                className="h-9 w-full justify-start px-2 text-sm text-text-secondary hover:bg-control-hover hover:text-text-primary">
                <Plus size={15} aria-hidden="true" /> Thêm thẻ tự ôn
              </Button>
            ))}
          </section>
        );
      })}
    </section>
  );
}
