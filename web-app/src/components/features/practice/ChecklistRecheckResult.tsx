import { Check, ChevronDown, CircleAlert, CircleCheck, CircleHelp } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { passedRecheck } from '@/lib/studyRecheck';
import type { RecheckResult } from '@/services/studyPlans';
import { RecheckAttemptEvidence } from '@/components/features/interview/RecheckAttemptEvidence';
import { assessmentLabels } from '@/components/features/interview/result/resultData';

export function ChecklistRecheckResult({ result, expanded, completed, disabled, onConfirm }: {
  result: RecheckResult;
  expanded?: boolean;
  completed?: boolean;
  disabled?: boolean;
  onConfirm?: () => void;
}) {
  const status = result.after.assessment;
  const passed = passedRecheck(status) && result.after.turns.length > 0;
  const inconclusive = status === 'NOT_ASSESSED' || status === 'INSUFFICIENT_EVIDENCE';
  const StatusIcon = passed ? CircleCheck : inconclusive ? CircleHelp : CircleAlert;
  const statusTone = passed ? 'bg-emerald-100 text-emerald-800 dark:bg-brand-green-light dark:text-brand-green'
    : inconclusive ? 'bg-muted text-muted-foreground'
      : 'bg-amber-100 text-amber-900 dark:bg-amber-400/15 dark:text-amber-200';
  return (
    <section aria-label="Kết quả kiểm chứng" className="@container min-w-0 overflow-hidden rounded-xl border border-border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 bg-muted/30 px-3 py-2.5">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className={cn('grid size-8 shrink-0 place-items-center rounded-lg', statusTone)}>
            <StatusIcon size={16} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <p className="text-xs text-muted-foreground">Kết quả kiểm chứng</p>
            <p className="text-sm leading-snug font-semibold wrap-anywhere">{assessmentLabels[status]}</p>
          </div>
        </div>
        {passed && completed && <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-800 dark:bg-brand-green-light dark:text-brand-green">
          <Check size={12} aria-hidden="true" /> Đã hoàn thành tiêu chí
        </span>}
        {passed && !completed && onConfirm && (
          <Button type="button" size="sm" disabled={disabled} onClick={onConfirm}
            className="h-auto min-h-8 max-w-full bg-emerald-700 py-1.5 whitespace-normal text-white hover:bg-emerald-800 dark:bg-brand-green dark:text-background dark:hover:bg-brand-green/85">
            <Check aria-hidden="true" /> Xác nhận hoàn thành tiêu chí
          </Button>
        )}
      </div>
      {!passed && <p className="px-3 pt-2.5 text-xs leading-relaxed text-muted-foreground">
        {inconclusive
          ? 'Cần thêm câu trả lời có thể đánh giá. Bạn có thể kiểm chứng lại tiêu chí này.'
          : 'Xem câu trả lời sau khi ôn và báo cáo để biết phần cần luyện lại.'}
      </p>}
      <details open={expanded} className="group/comparison">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3 py-2 text-xs font-semibold text-foreground hover:bg-muted/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
          So sánh trước và sau khi ôn
          <ChevronDown size={15} aria-hidden="true" className="shrink-0 text-muted-foreground group-open/comparison:rotate-180" />
        </summary>
        <div className="grid gap-2.5 border-t bg-muted/20 p-2.5 @md:grid-cols-2">
          <RecheckAttemptEvidence attempt={result.before} label="Trước khi ôn" empty="Chưa có câu trả lời cho tiêu chí này." />
          <RecheckAttemptEvidence attempt={result.after} label="Sau khi ôn" empty="Chưa có câu trả lời được chấm." />
        </div>
      </details>
    </section>
  );
}
