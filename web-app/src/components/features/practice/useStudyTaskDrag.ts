import { useRef, useState, type DragEvent } from 'react';
import { boardStages, stageForTask, type StudyTask, type BoardStage, type StudyDropPolicy } from './studyPlan';

type Arrival = { id: number; status: BoardStage; direction: 'left' | 'right' };

interface StudyTaskDragOptions {
  disabled: boolean;
  dropReason: StudyDropPolicy;
  onMove: (task: StudyTask, status: BoardStage, beforeTaskId?: number | null) => Promise<boolean>;
}

export function useStudyTaskDrag({ disabled, onMove, dropReason }: StudyTaskDragOptions) {
  const dragSource = useRef<StudyTask | null>(null);
  const [draggingId, setDraggingId] = useState<number | null>(null);
  const [dropStatus, setDropStatus] = useState<BoardStage | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const [arrival, setArrival] = useState<Arrival | null>(null);
  const [savingStatus, setSavingStatus] = useState<BoardStage | null>(null);

  function finishDrag() {
    dragSource.current = null;
    setDraggingId(null);
    setDropStatus(null);
  }

  function startDrag(event: DragEvent<HTMLButtonElement>, task: StudyTask) {
    if (disabled) {
      event.preventDefault();
      return;
    }
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', String(task.id));
    const node = event.currentTarget;
    const bounds = node.getBoundingClientRect();
    const image = node.cloneNode(true) as HTMLButtonElement;
    image.style.cssText = 'position:fixed;left:-10000px;top:0;pointer-events:none;transform:rotate(-2deg);background:var(--bg-card-nested);box-shadow:0 8px 22px #0003';
    image.style.width = bounds.width + 'px';
    image.setAttribute('aria-hidden', 'true');
    node.parentElement?.appendChild(image);
    event.dataTransfer.setDragImage(image, event.clientX - bounds.left, event.clientY - bounds.top);
    requestAnimationFrame(() => image.remove());
    dragSource.current = task;
    setDraggingId(task.id);
    setArrival(null);
    const targets = boardStages.filter(({ value }) => value !== stageForTask(task) && !dropReason(task, value));
    setAnnouncement('Có thể chuyển tới ' + targets.map(target => target.label).join(', '));
  }

  function dragOver(event: DragEvent<HTMLElement>, status: BoardStage, allowReorder = false) {
    if (disabled || !dragSource.current || dropReason(dragSource.current, status) || (!allowReorder && stageForTask(dragSource.current) === status)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    setDropStatus(status);
    return true;
  }

  async function drop(event: DragEvent<HTMLElement>, status: BoardStage, label: string, beforeTaskId?: number | null) {
    const task = dragSource.current;
    if (!task) return;
    event.preventDefault();
    finishDrag();
    if (disabled || dropReason(task, status) || (beforeTaskId === undefined && stageForTask(task) === status) || event.dataTransfer.getData('text/plain') !== String(task.id)) return;

    const from = boardStages.findIndex(({ value }) => value === stageForTask(task));
    const to = boardStages.findIndex(({ value }) => value === status);
    if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setArrival({ id: task.id, status, direction: from < to ? 'left' : 'right' });
    }
    setSavingStatus(status);
    setAnnouncement(`Đang chuyển ${task.title} sang ${label}.`);
    const saved = await onMove(task, status, beforeTaskId);
    setSavingStatus(null);
    if (!saved) setArrival(null);
    setAnnouncement(saved ? `Đã chuyển ${task.title} sang ${label}.` : `Không chuyển được ${task.title}.`);
  }

  function dragLeave(event: DragEvent<HTMLElement>, status: BoardStage) {
    if (event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget)) return;
    setDropStatus((current) => current === status ? null : current);
  }

  function finishArrival(task: StudyTask) {
    setArrival((current) => current?.id === task.id && current.status === stageForTask(task) ? null : current);
  }

  return { draggingId, dropStatus, savingStatus, announcement, arrival, startDrag, finishDrag, dragOver, dragLeave, drop, finishArrival };
}
