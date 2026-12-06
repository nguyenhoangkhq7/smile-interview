'use client';

import { useId, useState, type FormEvent } from 'react';
import { ChevronDown, Settings2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Dialog, DialogClose, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { finishedAttempt } from '@/components/features/applications/applicationUi';
import type { InterviewAttempt } from '@/services/applicationProfiles';
import type { StudyPlanDetails } from '@/services/studyPlans';

export function StudyPlanSettings({ plan, attempts, showAssessmentSource, disabled, pending, error, onSave }: {
  plan: StudyPlanDetails;
  attempts: readonly InterviewAttempt[];
  showAssessmentSource: boolean;
  disabled: boolean;
  pending: boolean;
  error?: string;
  onSave: (input: StudyPlanDetails) => Promise<boolean>;
}) {
  const [open, setOpen] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const sourceHelpId = useId();
  const sources = attempts.filter((attempt) => finishedAttempt(attempt) && attempt.answeredCount > 0);
  const hasSources = sources.length > 0 || Boolean(plan.sourceSessionId);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled) return;
    const data = new FormData(event.currentTarget);
    const value = (field: string) => String(data.get(field) ?? '').trim();
    const title = value('title');
    if (!title) return;

    setSaveFailed(false);
    const saved = await onSave({
      title,
      description: value('description') || null,
      targetCompletionPercent: plan.targetCompletionPercent,
      targetDate: value('date') || null,
      sourceSessionId: value('source') || null,
    });
    if (saved) setOpen(false);
    else setSaveFailed(true);
  }

  return (
    <Dialog open={open} onOpenChange={(nextOpen) => {
      if (pending) return;
      if (nextOpen) setSaveFailed(false);
      setOpen(nextOpen);
    }}>
      <DialogTrigger render={<Button type="button" variant="ghost" size="icon-lg" aria-label="Cài đặt kế hoạch"
        title="Cài đặt kế hoạch" className="text-(--practice-muted)" disabled={disabled} />}>
        <Settings2 size={16} aria-hidden="true" />
      </DialogTrigger>
      <DialogContent showCloseButton={false}
        className="flex max-h-[calc(100dvh-1.5rem)] flex-col gap-0 overflow-hidden bg-card p-0 text-card-foreground sm:max-w-lg">
        <DialogHeader className="shrink-0 border-b px-4 py-3.5 sm:px-5">
          <DialogTitle className="text-lg font-semibold leading-tight">Cài đặt kế hoạch</DialogTitle>
        </DialogHeader>
        <form onSubmit={submit} aria-busy={pending || undefined} className="flex min-h-0 flex-col">
          <div className="min-h-0 overflow-y-auto overscroll-contain p-4 sm:px-5">
            <fieldset disabled={disabled} className="grid min-w-0 gap-4">
              <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_10rem]">
                <label className="grid min-w-0 content-start gap-1.5 font-medium">
                  Tên kế hoạch
                  <Input className="h-9 font-normal" name="title" required pattern=".*\S.*" maxLength={255} defaultValue={plan.title} />
                </label>
                <label className="grid min-w-0 content-start gap-1.5 font-medium">
                  Ngày mục tiêu
                  <Input className="h-9 font-normal" name="date" type="date" defaultValue={plan.targetDate ?? ''} />
                </label>
              </div>
              <label className="grid gap-1.5 font-medium">
                <span>Mô tả <span className="text-xs font-normal text-muted-foreground">(tùy chọn)</span></span>
                <Textarea className="min-h-16 max-h-40 resize-y field-sizing-fixed font-normal" name="description" rows={2} maxLength={10000}
                  defaultValue={plan.description ?? ''} />
              </label>
              {showAssessmentSource && <div className="grid gap-1.5 border-t pt-3">
                <label className="grid gap-1.5 font-medium">
                  Lượt phỏng vấn làm mốc
                  <span className="relative">
                    <select name="source" aria-describedby={sourceHelpId} disabled={!hasSources}
                      className="h-9 w-full appearance-none rounded-lg border border-border-strong bg-input-bg pr-8 pl-2.5 text-base font-normal text-text-primary outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:bg-recessed disabled:text-text-muted md:text-sm"
                      defaultValue={plan.sourceSessionId ?? ''}>
                      <option value="">{hasSources ? 'Tự chọn theo bằng chứng' : 'Chưa có dữ liệu phỏng vấn'}</option>
                      {sources.map((attempt) => <option key={attempt.id} value={attempt.id}>Lượt {attempt.number}</option>)}
                      {plan.sourceSessionId && !sources.some((attempt) => attempt.id === plan.sourceSessionId)
                        && <option value={plan.sourceSessionId}>Lượt đã lưu</option>}
                    </select>
                    <ChevronDown size={14} aria-hidden="true" className="pointer-events-none absolute inset-y-0 right-2.5 my-auto text-muted-foreground" />
                  </span>
                </label>
                <p id={sourceHelpId} className="text-xs text-muted-foreground">Dùng làm mốc so sánh trước và sau khi ôn.</p>
              </div>}
            </fieldset>
          </div>
          <div className="shrink-0 space-y-2 border-t px-4 py-3 sm:px-5">
            {saveFailed && <p role="alert" className="text-sm text-destructive">{error ?? 'Không lưu được kế hoạch. Hãy thử lại.'}</p>}
            <div className="flex justify-end gap-2">
              <DialogClose render={<Button type="button" variant="ghost" className="h-9 px-3" disabled={pending} />}>Hủy</DialogClose>
              <Button type="submit" className="h-9 px-3" disabled={disabled}>{pending ? 'Đang lưu…' : 'Lưu thay đổi'}</Button>
            </div>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
