import { ArrowRight, Check, ChevronDown, CircleAlert, CircleCheck, CircleHelp } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { cn } from '@/lib/utils';
import { passedRecheck } from '@/lib/studyRecheck';
import type { RecheckResult } from '@/services/studyPlans';
import { RecheckAttemptEvidence } from '@/components/features/interview/RecheckAttemptEvidence';
import { assessmentLabels } from '@/components/features/interview/result/resultData';

export function ChecklistRecheckResult({ result, latest = false, completed, disabled, onConfirm }: {
  result: RecheckResult;
  latest?: boolean;
  completed?: boolean;
  disabled?: boolean;
  onConfirm?: () => void;
}) {
  const title = latest ? 'Kết quả kiểm chứng gần nhất' : 'Kết quả kiểm chứng';
  const status = result.after.assessment;
  const passed = passedRecheck(status) && result.after.turns.length > 0;
  const inconclusive = status === 'NOT_ASSESSED' || status === 'INSUFFICIENT_EVIDENCE';
  const StatusIcon = passed ? CircleCheck : inconclusive ? CircleHelp : CircleAlert;
  const statusTone = passed ? 'border border-emerald-soft-border bg-emerald-soft text-emerald-soft-text'
    : inconclusive ? 'border border-border-subtle bg-recessed text-text-secondary'
      : 'border border-orange-soft-border bg-orange-soft text-orange-soft-text';
  return (
    <section aria-label={title} data-recheck-result={result.after.sessionId} tabIndex={-1}
      className="@container min-w-0 overflow-hidden rounded-xl border border-border-subtle bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 bg-recessed px-3 py-2.5">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className={cn('hidden size-8 shrink-0 place-items-center rounded-lg @xs:grid', statusTone)}>
            <StatusIcon size={16} aria-hidden="true" />
          </span>
          <div className="min-w-0 space-y-1 text-xs leading-snug">
            {latest && <h4 className="font-semibold">{title}</h4>}
            <div className="flex items-center gap-2">
              <p className="flex min-w-0 flex-wrap items-baseline gap-x-1.5">
                <span className="text-text-secondary">Trước khi ôn</span>
                <strong className="font-semibold">{result.before ? assessmentLabels[result.before.assessment] : 'Chưa có kết quả'}</strong>
              </p>
              <ArrowRight size={14} className="shrink-0 text-muted-foreground" aria-hidden="true" />
              <p className="flex min-w-0 flex-wrap items-baseline gap-x-1.5">
                <span className="text-text-secondary">Sau khi ôn</span>
                <strong className="font-semibold">{assessmentLabels[status]}</strong>
              </p>
            </div>
          </div>
        </div>
        {passed && completed && <span className="inline-flex items-center gap-1 rounded-full border border-emerald-soft-border bg-emerald-soft px-2 py-0.5 text-xs font-medium text-emerald-soft-text">
          <Check size={12} aria-hidden="true" /> Đã hoàn thành tiêu chí
        </span>}
        {passed && !completed && onConfirm && (
          <Button type="button" size="sm" disabled={disabled} onClick={onConfirm}
            className="h-auto min-h-8 max-w-full py-1.5 whitespace-normal">
            <Check aria-hidden="true" /> Xác nhận hoàn thành tiêu chí
          </Button>
        )}
      </div>
      {inconclusive && <p className="px-3 pt-2.5 text-xs leading-relaxed text-muted-foreground">
        Cần thêm câu trả lời có thể đánh giá.
      </p>}
      <details className="group/comparison border-t">
        <summary className="flex min-h-9 cursor-pointer list-none items-center justify-between gap-2 px-3 py-2 text-xs font-semibold text-foreground hover:bg-muted/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
          Xem chi tiết kiểm chứng
          <ChevronDown size={15} aria-hidden="true" className="shrink-0 text-muted-foreground group-open/comparison:rotate-180" />
        </summary>
        <Tabs defaultValue="after" className="border-t bg-muted/20 px-3 py-2.5">
          <TabsList variant="line" aria-label="Lượt kiểm chứng" className="h-9 max-w-full border-b">
            <TabsTrigger value="after" className="text-xs">Sau khi ôn</TabsTrigger>
            <TabsTrigger value="before" className="text-xs">Trước khi ôn</TabsTrigger>
          </TabsList>
          <TabsContent value="after" className="min-w-0">
            <RecheckAttemptEvidence attempt={result.after} collapsibleTurns empty="Chưa có câu trả lời được chấm." />
          </TabsContent>
          <TabsContent value="before" className="min-w-0">
            <RecheckAttemptEvidence attempt={result.before} collapsibleTurns empty="Chưa có câu trả lời cho tiêu chí này." />
          </TabsContent>
        </Tabs>
      </details>
    </section>
  );
}
