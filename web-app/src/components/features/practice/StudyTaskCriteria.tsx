'use client';

import Link from 'next/link';
import { ArrowUpRight, RotateCcw, Target } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useStudyTaskRechecks } from '@/hooks/useStudyTaskRechecks';
import { canRecheck, checklistAnchor } from '@/lib/studyRecheck';
import { cn } from '@/lib/utils';
import { ChecklistRecheckResult } from './ChecklistRecheckResult';
import { recheckStateLabels, type StudyChecklistItem } from './studyPlan';

export interface StudyTaskCriterionActions {
  confirm: (itemId: number, sessionId: string) => Promise<boolean>;
  ready: (item: StudyChecklistItem, ready: boolean) => Promise<boolean>;
  start: (item: StudyChecklistItem) => void;
  activeItemId?: number;
}

export function StudyTaskCriteria({ items, actions, disabled, profileId, taskId }: {
  items: readonly StudyChecklistItem[];
  actions: StudyTaskCriterionActions;
  disabled: boolean;
  profileId: string;
  taskId: number;
}) {
  const rechecks = useStudyTaskRechecks(profileId, taskId, actions.confirm);
  return (
    <section aria-label="Tiêu chí cần đạt" className="space-y-2">
      <h3 className="flex items-center gap-2 text-sm font-semibold"><Target size={15} className="text-(--practice-accent-text)" aria-hidden="true" /> Tiêu chí cần đạt</h3>
      <ul className="grid gap-2">
        {items.map(item => <StudyCriterion key={item.id} item={item} rechecks={rechecks} actions={actions} disabled={disabled} />)}
      </ul>
      {rechecks.request.state.status === 'error' && <div role="alert" className="flex flex-wrap items-center gap-2 text-xs text-destructive">
        Không tải được kết quả kiểm chứng.
        <Button type="button" variant="outline" size="sm" onClick={rechecks.request.retry}>Thử lại</Button>
      </div>}
    </section>
  );
}

function StudyCriterion({ item, rechecks, actions, disabled }: {
  item: StudyChecklistItem;
  rechecks: ReturnType<typeof useStudyTaskRechecks>;
  actions: StudyTaskCriterionActions;
  disabled: boolean;
}) {
  const { returnTarget, request, error } = rechecks;
  const anchor = checklistAnchor(item.id);
  const returned = returnTarget?.anchor === anchor;
  const itemResults = request.state.status === 'ready'
    ? request.state.data.filter(result => result.checklistItemId === item.id) : [];
  const latest = itemResults[0];
  const returnedResult = returned && itemResults.find(result => result.after.sessionId === returnTarget.sessionId);
  const displayed = returnedResult || latest;
  const previous = itemResults.filter(result => result !== displayed);
  const legacy = !item.recheckState && Boolean(item.sourceCriterionId);

  return (
    <li id={anchor} tabIndex={-1} className={cn('space-y-2 rounded-lg border border-border-subtle bg-recessed p-3',
      returned && 'ring-1 ring-border-strong')}>
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
        <p className="min-w-0 flex-1 basis-44 text-sm font-medium leading-relaxed wrap-anywhere">{item.content}</p>
        {item.recheckState && <span className={cn('rounded border px-1.5 py-0.5 text-xs font-medium',
          item.recheckState === 'VERIFIED'
            ? 'border-emerald-soft-border bg-emerald-soft text-emerald-soft-text'
            : item.recheckState === 'READY' || item.recheckState === 'FOLLOW_UP'
              ? 'border-orange-soft-border bg-orange-soft text-orange-soft-text'
              : 'border-border-subtle bg-surface text-text-secondary')}>
          {recheckStateLabels[item.recheckState]}
        </span>}
      </div>
      {item.sourceSessionId && <Link href={`/interview/session/${encodeURIComponent(item.sourceSessionId)}/result`}
        className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground hover:underline">
        {item.sourceAttemptNumber ? `Nguồn · Lượt ${item.sourceAttemptNumber}` : 'Xem phỏng vấn nguồn'}
        <ArrowUpRight size={12} aria-hidden="true" />
      </Link>}
      {displayed && <ChecklistRecheckResult result={displayed} expanded={returned} completed={item.isCompleted}
        disabled={disabled}
        onConfirm={legacy && displayed === latest ? () => void rechecks.confirm(item.id, displayed.after.sessionId) : undefined} />}
      {previous.length > 0 && <details className="text-xs">
        <summary className="w-fit cursor-pointer font-medium">Lịch sử kiểm chứng ({previous.length})</summary>
        <div className="mt-2 space-y-2">{previous.map(result => <ChecklistRecheckResult key={result.after.sessionId} result={result} />)}</div>
      </details>}
      {returned && request.state.status === 'ready' && returnTarget.sessionId && !returnedResult && (
        <p role="status" className="text-xs text-muted-foreground">Chưa tải được kết quả của lượt vừa kết thúc.</p>
      )}
      {returned && request.state.status === 'loading' && <p role="status" className="text-xs text-muted-foreground">Đang tải kết quả kiểm chứng…</p>}
      {legacy && <Button type="button" size="sm" variant="outline" disabled={disabled} onClick={() => actions.start(item)}>
        {latest && <RotateCcw aria-hidden="true" />}
        {actions.activeItemId === item.id ? 'Tiếp tục phiên đang mở' : latest ? 'Kiểm chứng lại' : 'Kiểm chứng'}
      </Button>}
      {error?.itemId === item.id && <p role="alert" className="text-xs text-destructive">{error.message}</p>}
    </li>
  );
}

export function StudyCriterionFooterActions({ item, actions, disabled, blockedReason, secondary }: {
  item: StudyChecklistItem;
  actions: StudyTaskCriterionActions;
  disabled: boolean;
  blockedReason?: string;
  secondary: boolean;
}) {
  if (!item.sourceCriterionId) return null;
  const variant = secondary ? 'outline' : 'default';
  if (actions.activeItemId === item.id) return <Button type="button" variant={variant} disabled={disabled} onClick={() => actions.start(item)}>
    Tiếp tục phiên đang mở
  </Button>;
  if (item.recheckState === 'STUDYING') return (
    <div className="space-y-1 text-right">
      <Button type="button" variant={variant} disabled={disabled || Boolean(blockedReason)} onClick={() => void actions.ready(item, true)}>
        Đã ôn, sẵn sàng kiểm chứng
      </Button>
      {blockedReason && <p className="text-xs text-muted-foreground">{blockedReason}</p>}
    </div>
  );
  if (!canRecheck(item)) return null;
  return <>
    {item.recheckState === 'READY' && <Button type="button" variant="ghost" disabled={disabled} onClick={() => void actions.ready(item, false)}>Quay lại ôn</Button>}
    <Button type="button" variant={variant} disabled={disabled} onClick={() => actions.start(item)}>
      {item.recheckState === 'FOLLOW_UP' ? 'Kiểm chứng thêm' : 'Phỏng vấn kiểm chứng'}
    </Button>
  </>;
}
