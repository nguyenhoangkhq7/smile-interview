import Link from 'next/link';
import { Clock3, ListChecks, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { cn } from '@/lib/utils';
import type { useStudyRecheckQueue } from '@/hooks/useStudyRecheckQueue';
import type { StudyTask } from './studyPlan';

export type StudyQueue = ReturnType<typeof useStudyRecheckQueue>;

export function StudyRecheckSelection({ queue, item, disabled, showLabel = true }: {
  queue: StudyQueue;
  item: StudyQueue['eligible'][number];
  disabled: boolean;
  showLabel?: boolean;
}) {
  const active = queue.active?.target.checklistItemId === item.checklistItemId;
  const selected = queue.waiting.some(target => target.checklistItemId === item.checklistItemId);
  return (
    <label className={cn('flex min-w-0 cursor-pointer items-center gap-2 text-xs text-text-secondary has-disabled:cursor-default',
      !showLabel && 'size-8 shrink-0 justify-center')}>
      <input type="checkbox" aria-label={`Chọn kiểm chứng ${item.title}`} checked={active || selected}
        disabled={disabled || queue.starting || active} onChange={() => queue.toggle(item)} className="size-4 shrink-0 accent-primary" />
      {showLabel && 'Chọn để kiểm chứng'}
    </label>
  );
}

interface StudyRecheckQueueProps {
  queue: StudyQueue;
  disabled: boolean;
  onOpen: (taskId: number) => void;
}

function StudyRecheckQueueList({ queue, disabled, onOpen }: StudyRecheckQueueProps) {
  const positions = new Map(queue.waiting.map((target, index) => [target.checklistItemId, index + 1]));

  return (
    <ul className="space-y-1.5" aria-label="Thẻ có thể kiểm chứng">
      {queue.eligible.map(item => {
        const position = positions.get(item.checklistItemId);
        const active = queue.active?.target.checklistItemId === item.checklistItemId;
        return (
          <li key={item.checklistItemId} className={cn('flex items-start gap-1 rounded-lg border border-border-subtle bg-card-nested p-1.5',
            position !== undefined && 'border-emerald-soft-border bg-emerald-soft/50')}>
            <StudyRecheckSelection queue={queue} item={item} disabled={disabled} showLabel={false} />
            <div className="min-w-0 flex-1 py-1.5">
              <DialogClose aria-label={`Mở đầu việc ${item.title}`} onClick={() => onOpen(item.taskId)}
                render={<button type="button" className="block cursor-pointer rounded-sm text-left font-medium wrap-anywhere hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring" />}>
                {item.title}
              </DialogClose>
              {(active || item.followUp) && <span className="mt-1 block text-xs text-orange-soft-text">
                {active ? 'Đang kiểm chứng' : 'Cần xác nhận thêm'}
              </span>}
            </div>
            {position !== undefined && <span className="mt-1 mr-1 grid size-6 shrink-0 place-items-center rounded-md bg-emerald-soft text-xs font-medium text-emerald-soft-text">
              <span className="sr-only">Thứ tự kiểm chứng </span>{position}
            </span>}
          </li>
        );
      })}
    </ul>
  );
}

function StudyRecheckStartButton({ queue, disabled, size }: {
  queue: StudyQueue;
  disabled: boolean;
  size?: 'lg';
}) {
  return <Button type="button" size={size} disabled={disabled || queue.starting || (!queue.active && !queue.waiting.length)}
    onClick={() => void queue.start()}>
    {queue.active ? 'Tiếp tục phiên đang mở' : 'Chuẩn bị kiểm chứng'}
  </Button>;
}

export function StudyRecheckColumnActions({ queue, disabled, selecting, listId, hiddenSelectedCount, onToggleSelection }: {
  queue: StudyQueue;
  disabled: boolean;
  selecting: boolean;
  listId: string;
  hiddenSelectedCount: number;
  onToggleSelection: () => void;
}) {
  return (
    <div className="grid shrink-0 gap-2 px-1">
      {selecting && <p role="status" className="text-xs tabular-nums text-text-secondary">
        Đã chọn {queue.waiting.length} thẻ{hiddenSelectedCount > 0 && ` (${hiddenSelectedCount} thẻ ngoài kết quả lọc)`}
      </p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant={selecting ? 'outline' : 'tertiary'} aria-expanded={selecting} aria-controls={listId}
          disabled={disabled || queue.starting} onClick={onToggleSelection}>
          {!selecting && <ListChecks aria-hidden="true" />}
          {selecting ? 'Hủy chọn' : 'Kiểm chứng'}
        </Button>
        {(selecting || queue.active) && <StudyRecheckStartButton queue={queue} disabled={disabled} />}
      </div>
    </div>
  );
}

export function StudyRecheckQueue({ queue, disabled, onOpen }: StudyRecheckQueueProps) {
  if (!queue.eligible.length && !queue.active) return null;
  const selectedCount = queue.waiting.length;
  const triggerLabel = [
    'Kiểm chứng',
    queue.active && 'có phiên đang mở',
    selectedCount > 0 && `${selectedCount} thẻ đã chọn`,
  ].filter(Boolean).join(', ');

  return (
    <Dialog>
      <DialogTrigger aria-label={triggerLabel} render={<Button type="button" size="lg" variant="outline" />}>
        {queue.active ? <Clock3 className="text-orange-soft-text" aria-hidden="true" /> : <ListChecks aria-hidden="true" />}
        Kiểm chứng
        {selectedCount > 0 && <span className="rounded-md bg-emerald-soft px-1.5 text-xs font-semibold tabular-nums text-emerald-soft-text">{selectedCount}</span>}
      </DialogTrigger>
      <DialogContent showCloseButton={false} className="flex max-h-[calc(100dvh-2rem)] flex-col gap-0 overflow-hidden p-0 sm:max-w-lg">
        <DialogHeader className="shrink-0 border-b border-border-subtle px-4 py-4 pr-12">
          <DialogTitle className="text-lg font-semibold">Kiểm chứng</DialogTitle>
          {queue.eligible.length > 0 && <DialogDescription>
            Chọn các thẻ đã ôn để kiểm chứng theo thứ tự chọn.
          </DialogDescription>}
        </DialogHeader>
        <DialogClose aria-label="Đóng kiểm chứng" render={<Button type="button" variant="ghost" size="icon-sm" className="absolute top-2.5 right-2.5" />}>
          <X aria-hidden="true" />
        </DialogClose>
        <div className="min-h-0 space-y-3 overflow-y-auto overscroll-contain px-4 py-3">
          {queue.active && <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-orange-soft-border bg-orange-soft px-3 py-2 text-sm text-orange-soft-text">
            <span className="flex items-center gap-2"><Clock3 size={15} aria-hidden="true" /> Đang có phiên kiểm chứng chưa kết thúc.</span>
          </div>}
          {queue.eligible.length > 0 && <StudyRecheckQueueList queue={queue} disabled={disabled} onOpen={onOpen} />}
        </div>
        <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-border-subtle bg-recessed/60 px-4 py-3">
          <span role="status" className="text-sm tabular-nums text-text-secondary">Đã chọn {selectedCount} thẻ</span>
          <StudyRecheckStartButton queue={queue} disabled={disabled} size="lg" />
        </footer>
      </DialogContent>
    </Dialog>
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
