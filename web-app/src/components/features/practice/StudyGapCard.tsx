'use client';

import type { RefObject } from 'react';
import Link from 'next/link';
import { Check, ChevronDown, GripVertical, Plus } from 'lucide-react';
import { skillLabel } from '@/components/features/applications/applicationUi';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { StudyGap } from './studyGaps';

export type { StudyGap } from './studyGaps';

export const studyGapDragType = 'application/x-smile-study-gap';

export interface StudyGapActions {
  source: RefObject<StudyGap | null>;
  disabled: boolean;
  canDrag: boolean;
  add: (gap: StudyGap) => Promise<boolean>;
  openTask: (taskId: number) => void;
}

export function StudyGapCard({ gap, actions }: {
  gap: StudyGap;
  actions: StudyGapActions;
}) {
  const label = skillLabel(gap.skillId);
  const { objective, recommended, coveredIds, linkedTask, remaining } = gap;
  const covered = recommended.length - remaining;
  const isCovered = remaining === 0;
  const draggable = !isCovered && actions.canDrag && !actions.disabled;
  return (
    <article draggable={draggable}
      onDragStart={(event) => {
        if (!draggable) {
          event.preventDefault();
          return;
        }
        actions.source.current = gap;
        event.dataTransfer.effectAllowed = 'copy';
        event.dataTransfer.setData(studyGapDragType, gap.skillId);
      }}
      onDragEnd={() => { actions.source.current = null; }}
      className={cn('space-y-1.5 px-3 py-2.5 text-xs wrap-anywhere',
        draggable && 'cursor-grab active:cursor-grabbing')}>
      <div className="flex items-center gap-2">
        <p className="mr-auto font-semibold text-(--practice-muted)">{label}</p>
        {isCovered ? (
          <span className="inline-flex shrink-0 items-center gap-1 rounded-md bg-(--practice-green-bg) px-1.5 py-0.5 font-medium text-(--practice-green)">
            <Check size={12} aria-hidden="true" /> Đã thêm đầu việc
          </span>
        ) : linkedTask && <span className="shrink-0 text-(--practice-muted)">Đã thêm {covered}/{recommended.length}</span>}
        {draggable && <span title="Kéo vào cột Kanban"><GripVertical size={15} className="shrink-0 text-(--practice-muted)" aria-hidden="true" /></span>}
      </div>
      <p className={cn('text-sm leading-snug font-semibold', isCovered && 'text-(--practice-muted) line-through')}>
        {objective.claim}
      </p>
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <details className="group/gap basis-full text-(--practice-muted) sm:basis-auto [&[open]]:basis-full">
          <summary className="flex w-fit cursor-pointer list-none items-center gap-1 font-medium hover:text-foreground [&::-webkit-details-marker]:hidden">
            <ChevronDown size={13} aria-hidden="true" className="group-open/gap:rotate-180" />
            {isCovered ? `${recommended.length} tiêu chí` : `${remaining} tiêu chí cần thêm`}
          </summary>
          <ul className="mt-1.5 list-disc space-y-1 pl-4 leading-relaxed">
            {recommended.map(criterion => <li key={criterion.criterionId}>
              <span className={cn(coveredIds.has(criterion.criterionId) && 'line-through')}>{criterion.description}</span>
              {coveredIds.has(criterion.criterionId) && <span className="sr-only"> · Đã thêm đầu việc</span>}
            </li>)}
          </ul>
          {objective.source && <Link draggable={false} className="mt-1.5 inline-block font-medium text-(--practice-primary) hover:underline"
            href={`/interview/session/${encodeURIComponent(objective.source.sessionId)}/result`}>
            Xem kết quả lượt {objective.source.attemptNumber}
          </Link>}
        </details>
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          {linkedTask && <Button type="button" variant="ghost" size="xs" draggable={false}
            aria-label={`Mở đầu việc ${linkedTask.title}`} onClick={() => actions.openTask(linkedTask.id)}>
            Mở đầu việc
          </Button>}
          {!isCovered && <Button type="button" variant="outline" size="xs" draggable={false} disabled={actions.disabled}
            onClick={() => void actions.add(gap)} aria-label={`Thêm đầu việc cho ${objective.claim}`}
            className="text-(--practice-primary)">
            <Plus size={13} aria-hidden="true" /> {linkedTask ? 'Thêm phần còn lại' : 'Thêm đầu việc'}
          </Button>}
        </div>
      </div>
    </article>
  );
}
