'use client';

import Link from 'next/link';
import { Check, Plus } from 'lucide-react';
import { pair } from '@/lib/interviewAxes';
import { skillLabel } from '@/components/features/applications/applicationUi';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { StudyGap } from './studyGaps';

export type { StudyGap } from './studyGaps';

export interface StudyGapActions {
  disabled: boolean;
  add: (gap: StudyGap) => void;
  openTask: (taskId: number) => void;
}

export function StudyGapCard({ gap, actions }: {
  gap: StudyGap;
  actions: StudyGapActions;
}) {
  const label = skillLabel(gap.skillId);
  const { objective, recommended, coveredIds, reopenedIds, linkedTask, remaining } = gap;
  const covered = recommended.length - remaining;
  const isCovered = remaining === 0;
  const reopened = recommended.find(criterion => reopenedIds.has(criterion.criterionId));
  const source = reopened?.source ?? objective.source;
  const addLabel = reopened ? 'Tạo đợt ôn mới' : 'Thêm đầu việc';
  return (
    <article className="space-y-3 rounded-xl border bg-card p-3.5 wrap-anywhere">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <p className="mr-auto rounded-md border border-border-subtle bg-recessed px-2 py-1 font-medium text-text-secondary">{label}</p>
        {isCovered ? (
          <span className="inline-flex shrink-0 items-center gap-1 rounded-md border border-emerald-soft-border bg-emerald-soft px-1.5 py-0.5 font-medium text-emerald-soft-text">
            <Check size={12} aria-hidden="true" /> Đã thêm đầu việc
          </span>
        ) : covered > 0 && <span className="text-text-secondary">{covered}/{recommended.length} tiêu chí đã có thẻ</span>}
      </div>
      <h3 className="text-base leading-snug font-semibold">
        {objective.claim}
      </h3>
      {pair(objective.targetDepth, objective.targetDifficulty) && (
        <p className="text-sm text-muted-foreground">Mục tiêu · {pair(objective.targetDepth, objective.targetDifficulty)}</p>
      )}
      <ul className="divide-y rounded-lg border border-border-subtle bg-recessed">
        {recommended.map(criterion => (
          <li key={criterion.criterionId} className="space-y-1.5 px-3 py-2.5 text-sm">
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className={cn('rounded border px-1.5 py-0.5 font-medium',
                criterion.kind === 'REVIEW'
                  ? 'border-orange-soft-border bg-orange-soft text-orange-soft-text'
                  : 'border-border-subtle bg-surface text-text-secondary')}>
                {criterion.kind === 'REVIEW' ? 'Cần ôn' : 'Cần kiểm chứng thêm'}
              </span>
              <span className="text-(--practice-muted)">
                {criterion.kind === 'REVIEW'
                  ? criterion.assessment === 'NOT_DEMONSTRATED' ? 'Chưa thể hiện được' : 'Dưới mức yêu cầu'
                  : criterion.assessment === 'NEEDS_VERIFICATION' ? 'Bằng chứng chưa nhất quán' : 'Chưa đủ bằng chứng'}
              </span>
              {reopenedIds.has(criterion.criterionId) && <span className="text-(--practice-muted)">Có đánh giá mới</span>}
              {coveredIds.has(criterion.criterionId) && <span className="text-(--practice-muted)">Đã có thẻ</span>}
            </div>
            {criterion.goal && <p className="leading-5 text-(--practice-muted)"><span className="font-medium">Cần làm được</span> · {criterion.goal}</p>}
            {criterion.source && criterion.source.sessionId !== source?.sessionId && (
              <Link draggable={false} className="text-xs font-medium text-(--practice-accent-text) hover:underline"
                href={`/interview/session/${encodeURIComponent(criterion.source.sessionId)}/result`}>
                Xem kết quả lượt {criterion.source.attemptNumber}
              </Link>
            )}
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        {source && <Link draggable={false} className="font-medium text-(--practice-accent-text) hover:underline"
          href={`/interview/session/${encodeURIComponent(source.sessionId)}/result`}>
          Xem kết quả lượt {source.attemptNumber}
        </Link>}
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          {linkedTask && <Button type="button" variant="ghost" size="sm" draggable={false}
            aria-label={`Mở đầu việc ${linkedTask.title}`} onClick={() => actions.openTask(linkedTask.id)}>
            {reopened && linkedTask.status === 'DONE' ? 'Mở đợt trước' : 'Mở đầu việc'}
          </Button>}
          {!isCovered && <Button type="button" variant="outline" size="sm" draggable={false} disabled={actions.disabled}
            onClick={() => actions.add(gap)} aria-label={`${addLabel} cho ${objective.claim}`}>
            <Plus size={13} aria-hidden="true" /> {linkedTask && !reopened ? 'Thêm phần còn lại' : addLabel}
          </Button>}
        </div>
      </div>
    </article>
  );
}
