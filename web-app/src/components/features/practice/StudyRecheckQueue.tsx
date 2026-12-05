import Link from 'next/link';
import { Button } from '@/components/ui/button';
import type { useStudyRecheckQueue } from '@/hooks/useStudyRecheckQueue';
import type { StudyTask } from './studyPlan';

export type StudyQueue = ReturnType<typeof useStudyRecheckQueue>;

export function StudyRecheckSelection({ queue, item, disabled }: {
  queue: StudyQueue;
  item: StudyQueue['eligible'][number];
  disabled: boolean;
}) {
  const active = queue.active?.target.checklistItemId === item.checklistItemId;
  const selected = queue.waiting.some(target => target.checklistItemId === item.checklistItemId);
  return (
    <label className="flex min-w-0 cursor-pointer items-center gap-2 text-xs text-(--practice-muted) has-disabled:cursor-default">
      <input type="checkbox" aria-label={`Chọn kiểm chứng ${item.title}`} checked={active || selected}
        disabled={disabled || queue.starting || active} onChange={() => queue.toggle(item)} className="size-4 shrink-0 accent-primary" />
      {active ? 'Đang kiểm chứng' : 'Chọn vào hàng đợi'}
    </label>
  );
}

export function StudyRecheckQueue({ queue, disabled, onOpen }: {
  queue: StudyQueue;
  disabled: boolean;
  onOpen?: (taskId: number) => void;
}) {
  if (!queue.eligible.length && !queue.active) return null;
  const selected = new Set(queue.waiting.map(item => item.checklistItemId));
  return (
    <section aria-label="Hàng đợi kiểm chứng" className="space-y-2 rounded-xl border bg-card p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          {onOpen && <h2 className="text-base font-semibold">Chờ kiểm chứng</h2>}
          {!queue.active && !selected.size && (
            <p className="text-sm text-(--practice-muted)">Chọn thẻ bạn đã ôn để bắt đầu kiểm chứng.</p>
          )}
        </div>
        <div className="flex flex-wrap gap-1">
          {queue.discardPrepared && <Button type="button" size="sm" variant="ghost" disabled={disabled || queue.starting}
            onClick={queue.discardPrepared}>Bỏ lượt chưa bắt đầu</Button>}
          <Button type="button" size="sm" disabled={disabled || queue.starting || (!queue.active && !selected.size)}
            onClick={() => void queue.start()}>
            {queue.active ? 'Tiếp tục phiên đang mở' : `Kiểm chứng lần lượt${selected.size ? ` (${selected.size})` : ''}`}
          </Button>
        </div>
      </div>
      {onOpen && <ul className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">
        {queue.eligible.map(item => {
          const active = queue.active?.target.checklistItemId === item.checklistItemId;
          return <li key={item.checklistItemId} className="flex min-w-0 items-center gap-2 rounded-lg bg-muted/45 px-2.5 py-2 text-sm">
            <input type="checkbox" aria-label={`Chọn kiểm chứng ${item.title}`} checked={active || selected.has(item.checklistItemId)}
              disabled={disabled || queue.starting || active} onChange={() => queue.toggle(item)} className="size-4 shrink-0 accent-primary" />
            <button type="button" onClick={() => onOpen(item.taskId)} className="min-w-0 cursor-pointer truncate text-left hover:underline">{item.title}</button>
            {(active || item.followUp) && <span className="ml-auto shrink-0 text-xs text-muted-foreground">{active ? 'Đang kiểm chứng' : 'Cần xác nhận thêm'}</span>}
          </li>;
        })}
      </ul>}
    </section>
  );
}

export function StudyTaskHistory({ title, tasks, profileId, onOpen }: {
  title: string;
  tasks: readonly StudyTask[];
  profileId: string;
  onOpen: (taskId: number) => void;
}) {
  if (!tasks.length) return null;
  return <details className="rounded-xl border bg-card px-3 py-2 text-sm">
    <summary className="cursor-pointer py-1 font-semibold">{title} ({tasks.length})</summary>
    <ul className="divide-y">
      {tasks.map(task => <li key={task.id} className="py-2">
        <Link href={`/practice/${encodeURIComponent(profileId)}?task=${task.id}`} onClick={event => {
          if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          onOpen(task.id);
        }} className="block w-fit wrap-anywhere hover:underline">{task.title}</Link>
      </li>)}
    </ul>
  </details>;
}
