'use client';

import { useId, useRef, useState, type FormEvent } from 'react';
import { FileText, Link2, ListChecks, Plus, X } from 'lucide-react';
import { skillLabel } from '@/components/features/applications/applicationUi';
import { Button } from '@/components/ui/button';
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { cn } from '@/lib/utils';
import { getStudyReferenceUrl, type NewStudyTask } from './studyPlan';
import type { ObjectiveSuggestion } from '@/services/studyPlans';
import { criterionTaskFields } from './criterionTask';
import styles from './practice.module.css';

const selectClassName = 'h-9 w-full min-w-0 truncate rounded-md border border-input bg-card px-2 text-base outline-none transition-colors focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50 md:text-sm';
const detailLabelClassName = 'flex items-center gap-1.5 text-sm font-medium';

function ChecklistFields({ limit }: { limit: number }) {
  const labelId = useId();
  const [items, setItems] = useState([0]);
  const nextId = useRef(1);
  const focusId = useRef<number | null>(null);

  function addItem() {
    const id = nextId.current++;
    focusId.current = id;
    setItems((current) => [...current, id]);
  }

  return (
    <div role="group" aria-labelledby={labelId} className="grid min-w-0 gap-1.5">
      <div className="flex items-center justify-between gap-2">
        <p id={labelId} className={detailLabelClassName}>
          <ListChecks size={15} className="text-muted-foreground" aria-hidden="true" /> Checklist
        </p>
        <Button type="button" variant="ghost" size="sm" className="h-8 text-muted-foreground"
        disabled={items.length >= limit} onClick={addItem}>
          <Plus aria-hidden="true" /> Thêm mục
        </Button>
      </div>
      {items.map((id, index) => (
        <div key={id} className="flex items-center gap-1.5">
          <Input
            name="checklist"
            aria-label={`Mục checklist ${index + 1}`}
            placeholder="Nhập nội dung cần thực hiện"
            maxLength={250}
            className="h-9 rounded-md"
            ref={(input) => {
              if (input && focusId.current === id) {
                focusId.current = null;
                input.focus();
              }
            }}
          />
          <Button type="button" variant="ghost" size="icon" className="size-9 text-muted-foreground"
            aria-label={`Xóa mục checklist ${index + 1}`}
            onClick={() => setItems((current) => current.filter((item) => item !== id))}>
            <X aria-hidden="true" />
          </Button>
        </div>
      ))}
    </div>
  );
}

interface CreateStudyTaskProps {
  skillIds: readonly string[];
  onCreate: (task: NewStudyTask) => Promise<boolean>;
  disabled: boolean;
  objectives?: readonly ObjectiveSuggestion[];
  triggerVariant?: 'default' | 'outline';
  parent?: { id: number; title: string; skillId?: string | null };
  branch?: { title: string; skillId?: string | null };
  connector?: { color: string; filled?: boolean };
}

function StudyTaskForm({ skillIds, onCreate, disabled, parent, branch, objectives = [] }: CreateStudyTaskProps) {
  const id = useId();
  const [error, setError] = useState<{ field: 'title' | 'criterion' | 'reference' | 'checklist'; message: string }>();
  const [saveFailed, setSaveFailed] = useState(false);
  const [criterionKey, setCriterionKey] = useState('');
  const inheritedSkill = parent?.skillId ?? '';
  const [objectiveId, criterionId] = criterionKey ? JSON.parse(criterionKey) as [string, string] : [];
  const objective = objectives.find(item => item.objectiveId === objectiveId);
  const criterion = objective?.criteria.find(item => item.criterionId === criterionId);
  const criterionRequired = objectives.length > 0;
  const canChooseSkill = branch?.skillId === undefined && !criterionRequired;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const value = (field: string) => String(data.get(field) ?? '').trim();
    const title = value('title');
    const reference = value('reference');
    const referenceUrl = reference ? getStudyReferenceUrl(reference) : null;
    const activities = data.getAll('checklist').map(item => String(item).trim()).filter(Boolean);
    const activityLimit = criterionRequired ? 49 : 50;
    const invalid = !title ? { field: 'title' as const, message: 'Hãy nhập tên thẻ.' }
      : criterionRequired && !criterion ? { field: 'criterion' as const, message: 'Hãy chọn tiêu chí cho thẻ.' }
      : reference && !referenceUrl ? { field: 'reference' as const, message: 'Đường dẫn cần bắt đầu bằng http:// hoặc https://.' }
        : activities.length > activityLimit ? { field: 'checklist' as const, message: 'Thẻ kiểm chứng chứa tối đa 49 hoạt động ôn.' } : null;

    setSaveFailed(false);
    if (invalid) {
      setError(invalid);
      const field = form.elements.namedItem(invalid.field);
      if (field instanceof HTMLElement) field.focus();
      return;
    }

    setError(undefined);
    const saved = await onCreate({
      title,
      status: 'TODO',
      parentTaskId: parent?.id,
      skillId: branch?.skillId === undefined ? value('skill') || undefined : branch.skillId,
      notes: value('notes') || undefined,
      checklist: [...(criterion ? [criterion.description.slice(0, 500)] : []), ...activities],
      referenceUrl: referenceUrl ?? undefined,
      ...(objective && criterion ? criterionTaskFields(objective, criterion) : {}),
    });
    if (!saved) setSaveFailed(true);
  }

  return (
    <form noValidate onSubmit={submit} aria-busy={disabled || undefined} className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 scroll-py-3 overflow-y-auto overscroll-contain px-4 py-3 sm:px-5">
        <fieldset disabled={disabled} className="grid min-w-0 gap-3">
          <div className="grid gap-1.5">
            <label htmlFor={`${id}-title`} className="flex flex-wrap items-baseline gap-x-2 font-semibold">
              Tên thẻ <span aria-hidden="true" className="text-xs font-normal text-muted-foreground">Bắt buộc</span>
            </label>
            <Input id={`${id}-title`} name="title" required maxLength={160} placeholder="Nhập tên thẻ"
              className="h-10 rounded-md font-medium md:text-base"
              aria-invalid={error?.field === 'title'} aria-describedby={error?.field === 'title' ? `${id}-title-error` : undefined} />
            {error?.field === 'title' && <p id={`${id}-title-error`} role="alert" className="text-xs text-destructive">{error.message}</p>}
          </div>
          {(criterionRequired || canChooseSkill) && (
            <div className="grid gap-2 rounded-lg bg-muted/45 p-2.5 min-[380px]:grid-cols-2 [&>*:only-child]:col-span-full">
              {criterionRequired && (
                <div className="grid min-w-0 gap-1">
                  <label htmlFor={`${id}-criterion`} className="text-xs font-medium">Tiêu chí kiểm chứng</label>
                  <select id={`${id}-criterion`} name="criterion" required value={criterionKey} onChange={event => setCriterionKey(event.target.value)}
                    className={selectClassName} aria-invalid={error?.field === 'criterion'}
                    aria-describedby={error?.field === 'criterion' ? `${id}-criterion-error` : undefined}>
                    <option value="" disabled>Chọn tiêu chí</option>
                    {objectives.map(item => <optgroup key={item.objectiveId} label={`${skillLabel(item.skillId)} · ${item.claim}`}>
                      {item.criteria.map(option => <option key={option.criterionId} value={JSON.stringify([item.objectiveId, option.criterionId])}>
                        {option.description}
                      </option>)}
                    </optgroup>)}
                  </select>
                  {error?.field === 'criterion' && <p id={`${id}-criterion-error`} role="alert" className="text-xs text-destructive">{error.message}</p>}
                </div>
              )}
              {canChooseSkill && (
                <div className="grid min-w-0 gap-1">
                  <label htmlFor={`${id}-skill`} className="text-xs font-medium">Kỹ năng</label>
                  <select id={`${id}-skill`} name="skill" defaultValue={inheritedSkill} className={selectClassName}>
                    <option value="">Chưa chọn</option>
                    {inheritedSkill && !skillIds.includes(inheritedSkill) && <option value={inheritedSkill}>{skillLabel(inheritedSkill)}</option>}
                    {skillIds.map((skill) => <option key={skill} value={skill}>{skillLabel(skill)}</option>)}
                  </select>
                </div>
              )}
            </div>
          )}
          <div className="grid gap-1.5">
            <label htmlFor={`${id}-notes`} className={detailLabelClassName}>
              <FileText size={15} className="text-muted-foreground" aria-hidden="true" /> Ghi chú
            </label>
            <Textarea id={`${id}-notes`} name="notes" rows={2} maxLength={2000} className="min-h-13 max-h-40 resize-y field-sizing-fixed rounded-md py-1.5" />
          </div>
          <div className="grid gap-1.5">
            <label htmlFor={`${id}-reference`} className={detailLabelClassName}>
              <Link2 size={15} className="text-muted-foreground" aria-hidden="true" /> Liên kết tài liệu
            </label>
            <Input id={`${id}-reference`} name="reference" type="url" maxLength={2048} placeholder="https://…" className="h-9 rounded-md"
              aria-invalid={error?.field === 'reference'} aria-describedby={error?.field === 'reference' ? `${id}-reference-error` : undefined} />
            {error?.field === 'reference' && <p id={`${id}-reference-error`} role="alert" className="text-xs text-destructive">{error.message}</p>}
          </div>
          <ChecklistFields limit={criterionRequired ? 49 : 50} />
          {error?.field === 'checklist' && <p role="alert" className="text-xs text-destructive">{error.message}</p>}
        </fieldset>
      </div>
      <div className="shrink-0 space-y-2 border-t px-4 py-2.5 sm:px-5">
        {saveFailed && <p role="alert" className="text-sm text-destructive">Không tạo được thẻ. Hãy thử lại.</p>}
        <div className="flex justify-end gap-2">
          <DialogClose render={<Button type="button" variant="ghost" className="h-10 px-4 sm:h-9" disabled={disabled} />}>Hủy</DialogClose>
          <Button type="submit" className="h-10 px-4 sm:h-9" disabled={disabled}>{disabled ? 'Đang tạo…' : 'Tạo thẻ'}</Button>
        </div>
      </div>
    </form>
  );
}

export function StudyTaskCreateDialog({ skillIds, onCreate, disabled, parent, branch, connector, objectives,
  triggerVariant = 'default' }: CreateStudyTaskProps) {
  const [open, setOpen] = useState(false);
  const [formKey, setFormKey] = useState(0);
  const criterionRequired = Boolean(objectives?.length);
  const title = parent ? 'Tạo thẻ con' : branch ? 'Tạo thẻ' : criterionRequired ? 'Tạo thẻ theo tiêu chí' : 'Tạo thẻ tự ôn';

  return (
    <Dialog open={open} onOpenChange={(nextOpen) => {
      if (disabled) return;
      if (nextOpen) setFormKey((current) => current + 1);
      setOpen(nextOpen);
    }}>
      {parent || branch ? (
        <DialogTrigger render={<button type="button" disabled={disabled}
          aria-label={parent ? `Thêm đầu việc con cho ${parent.title}` : `Thêm đầu việc vào ${branch?.title}`}
          title={parent ? 'Thêm đầu việc con' : 'Thêm đầu việc'}
          style={connector?.filled ? { backgroundColor: connector.color, color: 'var(--primary-foreground)', borderColor: 'var(--card)' }
            : connector ? { color: connector.color, borderColor: connector.color } : undefined}
          className="absolute top-1/2 right-0 z-10 grid size-5 translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border border-(--practice-blue-strong) bg-card text-(--practice-primary) shadow-xs hover:border-(--practice-primary) hover:bg-(--practice-orange) hover:shadow-sm focus-visible:outline-2 disabled:opacity-50" />}>
          <Plus size={12} aria-hidden="true" />
        </DialogTrigger>
      ) : (
        <DialogTrigger render={<Button type="button" variant={triggerVariant} size="lg"
          className={cn(triggerVariant === 'default' && 'bg-(--practice-primary) font-semibold hover:bg-(--practice-primary-hover)')}
          disabled={disabled} />}>
          <Plus size={16} aria-hidden="true" /> {criterionRequired ? 'Chọn tiêu chí khác' : 'Tạo thẻ tự ôn'}
        </DialogTrigger>
      )}
      <DialogContent showCloseButton={false} overlayClassName="z-60"
        className={cn(styles.taskDialog, 'z-60 flex max-h-[calc(100dvh-1.5rem)] flex-col gap-0 overflow-clip bg-card p-0 text-card-foreground shadow-lg sm:max-w-md')}>
        <DialogHeader className="shrink-0 gap-0.5 border-b px-4 py-3 sm:px-5">
          <DialogTitle className="text-base leading-tight font-semibold">{title}</DialogTitle>
          {(parent || branch) && (
            <DialogDescription className="line-clamp-2 text-xs wrap-anywhere">
              {parent ? `Thẻ cha: ${parent.title}` : `Nhánh: ${branch?.title}`}
            </DialogDescription>
          )}
        </DialogHeader>
        <StudyTaskForm key={formKey} skillIds={skillIds} objectives={objectives} disabled={disabled} parent={parent} branch={branch} onCreate={async (task) => {
          const saved = await onCreate(task);
          if (saved) setOpen(false);
          return saved;
        }} />
      </DialogContent>
    </Dialog>
  );
}
