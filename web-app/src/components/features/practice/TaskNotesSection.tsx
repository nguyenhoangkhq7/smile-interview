'use client';

import { useRef, useState, type FormEvent } from 'react';
import { Pencil, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import type { StudyTask, StudyTaskUpdate } from './studyPlan';

export function TaskNotesSection({ task, disabled, onUpdate }: {
  task: StudyTask;
  disabled: boolean;
  onUpdate: (update: StudyTaskUpdate) => Promise<boolean>;
}) {
  const [notesDraft, setNotesDraft] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const editRef = useRef<HTMLButtonElement>(null);
  const savedNotes = task.notes?.trim() ?? '';
  const isDirty = notesDraft !== null && notesDraft.trim() !== savedNotes;

  function finishEditing() {
    setNotesDraft(null);
    requestAnimationFrame(() => editRef.current?.focus());
  }

  async function saveNotes(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled || !isDirty || notesDraft === null) return;
    setFailed(false);
    if (await onUpdate({ notes: notesDraft.trim() || null })) finishEditing();
    else setFailed(true);
  }

  return (
    <section className="grid gap-1.5">
      <div className="flex min-h-7 items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">Ghi chú</h3>
        {notesDraft === null && (
          <Button ref={editRef} type="button" variant="ghost" size="sm" disabled={disabled}
            onClick={() => { setFailed(false); setNotesDraft(savedNotes); }}>
            {savedNotes ? <><Pencil aria-hidden="true" /> Sửa</> : <><Plus aria-hidden="true" /> Thêm ghi chú</>}
          </Button>
        )}
      </div>

      {notesDraft !== null ? (
        <form className="grid gap-2" onSubmit={saveNotes}>
          <Textarea autoFocus aria-label="Ghi chú ôn tập" disabled={disabled} rows={3} maxLength={10000}
            value={notesDraft} onChange={(event) => setNotesDraft(event.target.value)}
            onKeyDown={(event) => {
              if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              } else if (event.key === 'Escape' && !disabled) {
                event.stopPropagation();
                finishEditing();
              }
            }}
            className="min-h-20 max-h-56 resize-y field-sizing-fixed leading-relaxed"
          />
          {failed && <p role="alert" className="text-xs text-destructive">Không lưu được ghi chú.</p>}
          <div className="flex justify-end gap-2">
            <Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={finishEditing}>Hủy</Button>
            <Button type="submit" size="sm" disabled={disabled || !isDirty}>Lưu ghi chú</Button>
          </div>
        </form>
      ) : savedNotes && (
        <p className="text-sm leading-relaxed whitespace-pre-wrap wrap-anywhere">{task.notes}</p>
      )}
    </section>
  );
}

