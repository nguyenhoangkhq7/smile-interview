'use client';

import { useRef, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { ArrowUpRight, Check, Pencil, Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import type { StudyChecklistItem } from './studyPlan';
import styles from './practice.module.css';

export interface StudyTaskChecklistActions {
  add: (content: string, sortOrder: number) => Promise<boolean>;
  update: (item: StudyChecklistItem) => Promise<boolean>;
  remove: (item: StudyChecklistItem) => void;
}

export function StudyTaskChecklist({ items, actions, disabled }: {
  items: readonly StudyChecklistItem[];
  actions: StudyTaskChecklistActions;
  disabled: boolean;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [addingOpen, setAddingOpen] = useState(false);
  const count = items.filter(item => item.isCompleted).length;
  const percent = items.length > 0 ? Math.round((count / items.length) * 100) : 0;

  async function submit(event: FormEvent<HTMLFormElement>, item?: StudyChecklistItem) {
    event.preventDefault();
    const form = event.currentTarget;
    const content = String(new FormData(form).get('content') ?? '').trim();
    if (!content) return;
    if (item) {
      if (await actions.update({ ...item, content })) setEditingId(null);
    } else if (await actions.add(content, (items.at(-1)?.sortOrder ?? -1) + 1)) {
      form.reset();
    }
  }

  function openAddInput() {
    setAddingOpen(true);
    window.requestAnimationFrame(() => inputRef.current?.focus());
  }

  return (
    <section aria-label="Checklist" className="grid gap-2">
      <div className="flex min-h-7 flex-wrap items-center justify-between gap-2">
        <div className="flex items-baseline gap-2">
          <h3 className="text-sm font-semibold">Checklist</h3>
          {items.length > 0 && <span className="text-xs tabular-nums text-muted-foreground">{count}/{items.length}</span>}
        </div>
        {items.length > 0 && !addingOpen && <Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={openAddInput}>
          <Plus aria-hidden="true" /> Thêm mục
        </Button>}
      </div>

      {items.length > 0 && <>
        <div role="progressbar" aria-label="Tiến độ checklist" aria-valuenow={percent} aria-valuetext={`${count}/${items.length} mục hoàn thành`}
          className="h-1.5 overflow-hidden rounded-full bg-muted">
          <div className="h-full rounded-full bg-(--practice-green)" style={{ width: `${percent}%` }} />
        </div>
        <ul className="grid gap-0.5">
          {items.map(item => <li key={item.id} className="group rounded-md px-1.5 py-1 hover:bg-muted/65">
            {editingId === item.id ? (
              <form className="space-y-2" onSubmit={event => void submit(event, item)}>
                <Input name="content" aria-label="Sửa mục checklist" defaultValue={item.content} required pattern=".*\S.*"
                  maxLength={500} disabled={disabled} />
                <div className="flex justify-end gap-2">
                  <Button type="button" size="sm" variant="ghost" onClick={() => setEditingId(null)}>Hủy</Button>
                  <Button type="submit" size="sm" disabled={disabled}>Lưu checklist</Button>
                </div>
              </form>
            ) : (
              <div className="flex items-start gap-2.5">
                <label className="flex min-h-7 min-w-0 flex-1 cursor-pointer items-start gap-2 py-1 select-none">
                  <input type="checkbox" className="peer sr-only" checked={item.isCompleted} disabled={disabled}
                    onChange={event => void actions.update({ ...item, isCompleted: event.target.checked })} />
                  <span aria-hidden="true" className={cn(styles.checklistCheckbox,
                    'mt-px grid size-4 shrink-0 place-items-center rounded border peer-focus-visible:ring-2 peer-focus-visible:ring-offset-2',
                    item.isCompleted ? 'border-(--practice-green) bg-(--practice-green) text-card' : 'border-input bg-card text-transparent')}>
                    <Check size={12} strokeWidth={2.5} />
                  </span>
                  <span className={cn('text-sm leading-snug wrap-anywhere', item.isCompleted ? 'text-(--practice-muted) line-through' : 'text-foreground')}>
                    {item.content}
                  </span>
                </label>
                <div className="flex shrink-0 items-center gap-0.5 pointer-fine:opacity-0 group-hover:opacity-100 focus-within:opacity-100">
                  <Button type="button" variant="ghost" size="icon-xs" aria-label={`Sửa mục ${item.content}`} disabled={disabled}
                    onClick={() => setEditingId(item.id)}><Pencil aria-hidden="true" /></Button>
                  <Button type="button" variant="ghost" size="icon-xs" aria-label={`Xóa mục ${item.content}`} disabled={disabled}
                    onClick={() => actions.remove(item)} className="hover:text-destructive"><Trash2 aria-hidden="true" /></Button>
                </div>
              </div>
            )}
            {item.sourceSessionId && <Link href={`/interview/session/${encodeURIComponent(item.sourceSessionId)}/result`}
              className="ml-7 mt-1 inline-flex items-center gap-1 text-xs text-muted-foreground hover:underline">
              Nguồn: lượt {item.sourceAttemptNumber ?? 'phỏng vấn'} <ArrowUpRight size={12} aria-hidden="true" />
            </Link>}
          </li>)}
        </ul>
      </>}

      {(addingOpen || items.length === 0) && (
        <form className="flex flex-wrap items-center gap-2 pt-1" onSubmit={event => void submit(event)}>
          <Input ref={inputRef} name="content" aria-label="Mục checklist mới" placeholder="Mục checklist mới…" className="min-w-0 flex-1"
            required pattern=".*\S.*" maxLength={500} disabled={disabled} onKeyDown={event => {
              if (event.key === 'Escape' && addingOpen) {
                event.stopPropagation();
                setAddingOpen(false);
              }
            }} />
          <Button type="submit" variant="outline" disabled={disabled}>Thêm</Button>
          {addingOpen && items.length > 0 && <Button type="button" size="sm" variant="ghost" onClick={() => setAddingOpen(false)}>Hủy</Button>}
        </form>
      )}
    </section>
  );
}
