import Link from 'next/link';
import { ArrowRight, ChartNoAxesColumnIncreasing, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogClose, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { cn } from '@/lib/utils';
import { studyProgressByType, type StudyTask } from './studyPlan';
import styles from './practice.module.css';

function TrackProgress({ label, progress, empty, interview }: {
  label: string;
  progress: { done: number; total: number };
  empty: string;
  interview?: boolean;
}) {
  const { done, total } = progress;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h3 className="font-medium">{label}</h3>
        <span className="text-(--practice-muted) tabular-nums">{total > 0 ? `${done} / ${total}` : empty}</span>
      </div>
      {total > 0 && (
        <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={total}
          aria-valuenow={done} aria-valuetext={`${done} trên ${total}`}
          className="h-1.5 overflow-hidden rounded-full bg-muted">
          <div className={cn('h-full rounded-full', interview ? 'bg-(--practice-primary)' : 'bg-(--practice-task-in-progress)')}
            style={{ width: `${100 * done / total}%` }} />
        </div>
      )}
    </div>
  );
}

export function StudyPlanOverview({ tasks, interviewContext, application, description }: {
  tasks: readonly StudyTask[];
  interviewContext?: string;
  application?: { href: string; label: string };
  description?: string | null;
}) {
  const { selfStudy, verification } = studyProgressByType(tasks);
  return (
    <Dialog>
      <DialogTrigger render={<Button type="button" variant="outline" size="lg" />}>
        <ChartNoAxesColumnIncreasing size={16} aria-hidden="true" /> Tiến độ
      </DialogTrigger>
      <DialogContent showCloseButton={false}
        className={cn(styles.taskDialog, 'max-h-[calc(100dvh-2rem)] gap-4 overflow-y-auto sm:max-w-md')}>
        <DialogHeader className="pr-9">
          <DialogTitle>Tiến độ ôn tập</DialogTitle>
        </DialogHeader>
        <section aria-label="Tiến độ Kanban" className="space-y-4">
          <TrackProgress label="Tổng tiến độ kế hoạch" empty="Chưa có thẻ"
            progress={{ done: tasks.filter(task => task.status === 'DONE').length, total: tasks.length }} />
          {interviewContext && (
            <div className="space-y-2">
              <TrackProgress label="Tiêu chí đã kiểm chứng đạt" progress={verification} empty="Chưa có thẻ tiêu chí" interview />
              <p className="text-xs text-(--practice-muted)">{interviewContext}</p>
            </div>
          )}
          <TrackProgress label="Việc tự học đã xong" progress={selfStudy} empty="Chưa có thẻ tự ôn" />
        </section>
        {(application || description) && (
          <div className="space-y-2 border-t pt-3 text-sm text-(--practice-muted)">
            {description && <p className="wrap-anywhere whitespace-pre-wrap">{description}</p>}
            {application && <Link href={application.href} className="inline-flex items-center gap-1.5 font-medium wrap-anywhere hover:text-foreground hover:underline">
              {application.label} <ArrowRight size={13} className="shrink-0" aria-hidden="true" />
            </Link>}
          </div>
        )}
        <DialogClose aria-label="Đóng" render={<Button type="button" variant="ghost" size="icon-sm" className="absolute top-2 right-2" />}>
          <X aria-hidden="true" />
        </DialogClose>
      </DialogContent>
    </Dialog>
  );
}
