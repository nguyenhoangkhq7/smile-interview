'use client';

import { useState, type FormEvent } from 'react';
import Link from 'next/link';
import { Check, Pencil } from 'lucide-react';
import { skillLabel } from '@/components/features/applications/applicationUi';
import { Button } from '@/components/ui/button';
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import { Textarea } from '@/components/ui/textarea';
import { isCriterionRecommended, type ObjectiveSuggestion, type CriterionSuggestion } from '@/services/studyPlans';
import type { NewStudyTask, StudyTaskStatus } from './studyPlan';
import { criterionTaskFields, studyTitle, suggestedSteps } from './criterionTask';
import styles from './practice.module.css';

const labels: Record<CriterionSuggestion['kind'], string> = {
  REVIEW: 'Cần ôn', VERIFY: 'Cần thử lại', REINFORCE: 'Củng cố thêm', UNASSESSED: 'Chưa đánh giá', MET: 'Đã đạt',
};

function studyReason(item: CriterionSuggestion) {
  switch (item.kind) {
    case 'REVIEW': return 'Trong phần trả lời phỏng vấn, bạn chưa làm được đầy đủ nội dung này.';
    case 'VERIFY': return item.assessment === 'NEEDS_VERIFICATION'
      ? 'Kết quả các lần kiểm tra chưa nhất quán. Bạn nên thực hành thêm rồi thử trả lời lại.'
      : 'Câu trả lời trước chưa đủ rõ để biết bạn đã làm được nội dung này hay chưa.';
    case 'REINFORCE': return 'Bạn đã đạt yêu cầu. Luyện thêm sẽ giúp bạn tự thực hiện vững hơn.';
    case 'UNASSESSED': return 'Nội dung này chưa được kiểm tra trong buổi phỏng vấn. Bạn có thể chủ động ôn trước.';
    case 'MET': return 'Bạn đã làm được nội dung này trong phần trả lời phỏng vấn. Có thể ôn lại nếu cần.';
  }
}

function studyGoals(goal: string) {
  return goal.split(/[;\n]+/).map(value => value.trim()
    .replace(/\bloading\b/gi, 'trạng thái đang tải')
    .replace(/\berror state\b/gi, 'trạng thái lỗi')).filter(Boolean);
}

export function StudyGapTaskDialog({ objective, coveredIds, disabled, onCreate, onClose }: {
  objective: ObjectiveSuggestion;
  coveredIds: ReadonlySet<string>;
  disabled: boolean;
  onCreate: (task: NewStudyTask) => Promise<boolean>;
  onClose: () => void;
}) {
  const [customTitle, setTitle] = useState<string>();
  const [items, setItems] = useState(() => objective.criteria.filter(criterion => !coveredIds.has(criterion.criterionId)).map(criterion => ({
    ...criterion, content: criterion.goal.slice(0, 500),
  })));
  const [notes, setNotes] = useState('');
  const [status, setStatus] = useState<Extract<StudyTaskStatus, 'TODO' | 'IN_PROGRESS'>>('TODO');
  const [failed, setFailed] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [criterionId, setCriterionId] = useState(() => (items.find(isCriterionRecommended) ?? items[0])?.criterionId);
  const selected = items.filter(item => item.criterionId === criterionId);
  const criterion = selected[0];
  const title = customTitle ?? (criterion ? studyTitle(skillLabel(objective.skillId), criterion.goal) : '');
  const steps = criterion ? suggestedSteps(criterion, criterion.content) : [];

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled || !title.trim() || !criterion?.content.trim()) return;
    setFailed(false);
    const source = criterion.source ?? objective.source;
    const referenceUrl = source
      ? new URL(`/interview/session/${encodeURIComponent(source.sessionId)}/result`, window.location.origin).href : undefined;
    const saved = await onCreate({
      title: title.trim(), status,
      notes: [notes.trim(), studyReason(criterion)].filter(Boolean).join('\n\n'),
      checklist: [criterion.content.trim(), ...steps],
      referenceUrl,
      ...criterionTaskFields(objective, criterion),
    });
    if (saved) onClose();
    else setFailed(true);
  }

  return <Dialog open onOpenChange={open => { if (!open && !disabled) onClose(); }}>
    <DialogContent overlayClassName="z-60" className={cn(styles.taskDialog, 'z-60 flex max-h-[calc(100dvh-2rem)] flex-col gap-0 overflow-hidden rounded-2xl p-0 sm:max-w-xl')}>
      <div className="space-y-1 border-b px-5 py-4 pr-12">
        <DialogTitle>Tạo đầu việc ôn tập</DialogTitle>
        <DialogDescription>{skillLabel(objective.skillId)}</DialogDescription>
      </div>
      <form onSubmit={submit} className="flex min-h-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <fieldset disabled={disabled} className="min-w-0 space-y-5 px-5 py-4">
            <label className="block space-y-1.5 text-sm font-medium">Tên đầu việc
              <Input required maxLength={255} value={title} onChange={event => setTitle(event.target.value)} />
            </label>
            <label className="block space-y-1.5 text-sm font-medium">Cột trên bảng
              <select value={status} onChange={event => setStatus(event.target.value === 'IN_PROGRESS' ? 'IN_PROGRESS' : 'TODO')}
                className="block h-9 w-full rounded-lg border border-border-strong bg-input-bg px-2 text-text-primary focus-visible:outline-2 focus-visible:outline-ring">
                <option value="TODO">Cần ôn</option>
                <option value="IN_PROGRESS">Đang ôn</option>
              </select>
            </label>
            <div className="space-y-2">
            <p className="text-sm font-semibold">Chọn một tiêu chí cho thẻ</p>
            <div className="divide-y rounded-xl border">
              {items.map((item, index) => <div key={item.criterionId} className="space-y-2 px-3 py-2.5">
                <div className="flex items-center gap-2">
                  <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-2 text-sm">
                    <input type="radio" name="criterion" checked={item.criterionId === criterionId} aria-label={`Ôn ${item.goal}`}
                      className="mt-0.5 size-4 shrink-0 accent-(--practice-primary)"
                      onChange={() => { setCriterionId(item.criterionId); setEditingId(null); }} />
                    <span className="min-w-0 flex-1 wrap-anywhere">{item.content || item.goal}</span>
                  </label>
                  <span className="shrink-0 text-[11px] text-muted-foreground">{labels[item.kind]}</span>
                  {item.criterionId === criterionId && <Button type="button" variant="ghost" size="icon-xs"
                    aria-label={`Sửa nội dung ${item.goal}`} aria-expanded={editingId === item.criterionId}
                    onClick={() => setEditingId(current => current === item.criterionId ? null : item.criterionId)}>
                    {editingId === item.criterionId ? <Check size={13} /> : <Pencil size={13} />}
                  </Button>}
                </div>
                {item.criterionId === criterionId && editingId === item.criterionId && <Input autoFocus required maxLength={500}
                  aria-label={`Nội dung checklist ${item.goal}`} value={item.content}
                  onChange={event => setItems(current => current.map((value, i) => i === index ? { ...value, content: event.target.value } : value))} />}
              </div>)}
            </div>
            </div>
            {steps.length > 0 && <div className="space-y-1 text-sm">
              <p className="font-medium">Các ý cần luyện trước khi kiểm chứng</p>
              <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
                {steps.map(step => <li key={step}>{step}</li>)}
              </ul>
            </div>}
            <details className="text-xs">
              <summary className="w-fit cursor-pointer text-muted-foreground hover:text-foreground">Thông tin thêm</summary>
              <div className="mt-3 space-y-4">
                {selected.map(item => <div key={item.criterionId} className="space-y-3 rounded-lg bg-muted/40 p-3 leading-5">
                  <p className="font-medium">{item.content || item.goal}</p>
                  <div className="space-y-1">
                    <p className="font-medium">Vì sao nên ôn?</p>
                    <p className="text-muted-foreground">{studyReason(item)}</p>
                  </div>
                  {item.goal && item.content !== item.goal && <div className="space-y-1">
                    <p className="font-medium">Sau khi ôn, bạn cần làm được:</p>
                    <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
                      {studyGoals(item.goal).map((goal, index) => <li key={index}>{goal}</li>)}
                    </ul>
                  </div>}
                  {item.source && <Link href={`/interview/session/${encodeURIComponent(item.source.sessionId)}/result`} target="_blank"
                    className="inline-block font-medium text-(--practice-accent-text) hover:underline">Xem lại kết quả phỏng vấn · Lượt {item.source.attemptNumber}</Link>}
                </div>)}
                <label className="block space-y-1.5 font-medium">Ghi chú thêm
                  <Textarea value={notes} onChange={event => setNotes(event.target.value)} maxLength={2000} rows={2} />
                </label>
              </div>
            </details>
          </fieldset>
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t bg-card px-5 py-3">
          {failed && <p role="alert" className="mr-auto text-xs text-destructive">Không tạo được đầu việc. Hãy thử lại.</p>}
          {!criterion && <p role="status" className="mr-auto text-xs text-muted-foreground">Chọn một tiêu chí để tạo thẻ.</p>}
          <DialogClose render={<Button variant="outline" type="button" disabled={disabled} />}>Hủy</DialogClose>
          <Button type="submit" disabled={disabled || !title.trim() || !criterion?.content.trim()}>{disabled ? 'Đang lưu…' : 'Tạo đầu việc'}</Button>
        </div>
      </form>
    </DialogContent>
  </Dialog>;
}
