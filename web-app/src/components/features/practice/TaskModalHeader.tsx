'use client';

import { useRef, useState, type FormEvent } from 'react';
import { Check, Pencil, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import type { StudyTask, StudyTaskUpdate } from './studyPlan';

export function TaskModalHeader({ task, skill, disabled, onUpdate }: {
  task: StudyTask;
  skill?: string;
  disabled: boolean;
  onUpdate: (update: StudyTaskUpdate) => Promise<boolean>;
}) {
  const [editing, setEditing] = useState(false);
  const [failed, setFailed] = useState(false);
  const editRef = useRef<HTMLButtonElement>(null);
  const savingRef = useRef(false);

  function finishEditing(restoreFocus: boolean) {
    setEditing(false);
    if (restoreFocus) requestAnimationFrame(() => editRef.current?.focus());
  }

  async function saveTitle(form: HTMLFormElement, restoreFocus: boolean) {
    if (disabled || savingRef.current) return;
    const title = String(new FormData(form).get('title') ?? '').trim();
    if (!title || title === task.title) {
      finishEditing(restoreFocus);
      return;
    }
    savingRef.current = true;
    setFailed(false);
    try {
      if (await onUpdate({ title })) finishEditing(restoreFocus);
      else setFailed(true);
    } finally {
      savingRef.current = false;
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void saveTitle(event.currentTarget, true);
  }

  return (
    <div className="min-w-0 flex-1">
      <DialogTitle className={editing ? 'sr-only' : 'text-xl leading-snug font-semibold'}>
        {editing ? task.title : (
          <button ref={editRef} type="button" disabled={disabled} title="Sửa tên đầu việc"
            onClick={() => { setFailed(false); setEditing(true); }}
            className="inline-flex min-h-9 max-w-full items-start gap-2 rounded-md px-1.5 py-1 text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-(--practice-primary) disabled:hover:bg-transparent">
            <span className="line-clamp-2 wrap-anywhere">{task.title}</span>
            {!disabled && <Pencil size={14} className="mt-1.5 shrink-0 text-muted-foreground" aria-hidden="true" />}
          </button>
        )}
      </DialogTitle>
      {editing && (
        <form onSubmit={submit}
          onBlur={(event) => {
            if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) {
              void saveTitle(event.currentTarget, false);
            }
          }}
          onKeyDown={(event) => {
            if (event.key !== 'Escape' || disabled) return;
            event.stopPropagation();
            finishEditing(true);
          }}>
          <div className="flex items-center gap-1">
            <Input autoFocus name="title" aria-label="Tên đầu việc" className="h-9 flex-1" defaultValue={task.title}
              required pattern=".*\S.*" maxLength={255} disabled={disabled} />
            <Button type="submit" size="icon-sm" aria-label="Lưu tên đầu việc" disabled={disabled}><Check aria-hidden="true" /></Button>
            <Button type="button" size="icon-sm" variant="ghost" aria-label="Hủy sửa tên"
              disabled={disabled} onClick={() => finishEditing(true)}><X aria-hidden="true" /></Button>
          </div>
          {failed && <p role="alert" className="mt-1 text-xs text-destructive">Không lưu được tên đầu việc.</p>}
        </form>
      )}
      {skill && <p className="px-1.5 text-xs wrap-anywhere text-muted-foreground">{skill}</p>}
    </div>
  );
}
