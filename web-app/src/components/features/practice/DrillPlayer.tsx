'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { DrillMaterial } from './DrillMaterial';
import { cn } from '@/lib/utils';
import { type DrillAttempt, kindNames } from '@/services/studyDrills';

interface Props {
  attempt: DrillAttempt;
  busy: boolean;
  submit: (choices: number[], reflection: string | null) => void;
}
export function DrillPlayer({ attempt, busy, submit }: Props) {
  const [choices, setChoices] = useState(attempt.questions.map(q => q.selected ?? -1));
  const [reflection, setReflection] = useState(attempt.reflection ?? '');
  const done = Boolean(attempt.submittedAt);
  const withdrawn = attempt.review === 'REJECTED';
  const guided = attempt.kind === 'GUIDED';
  const [answerView, setAnswerView] = useState(Boolean(attempt.submittedAt));
  const answerLabel = done ? 'Kết quả' : 'Bài làm';
  return <article className="space-y-5">
    <header className="space-y-1.5 border-b pb-4">
      <p className="text-xs font-medium text-muted-foreground">{kindNames[attempt.kind]} · {guided ? 'Tự đối chiếu' : 'Chấm tự động'}</p>
      <h2 className="text-xl font-semibold tracking-tight sm:text-2xl">{attempt.objective}</h2>
    </header>
    <div className="sticky top-0 z-10 flex gap-2 bg-card py-2 md:hidden" role="group" aria-label="Nội dung bài luyện">
      <Button type="button" size="sm" aria-pressed={!answerView} variant={answerView?'outline':'default'} onClick={()=>setAnswerView(false)}>Đề bài</Button>
      <Button type="button" size="sm" aria-pressed={answerView} variant={answerView?'default':'outline'} onClick={()=>setAnswerView(true)}>{answerLabel}</Button>
    </div>
    <div className="grid items-start gap-6 md:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
      <div className={cn('min-w-0', answerView && 'hidden md:block')}>
        <DrillMaterial attempt={attempt} />
        <Button type="button" className="mt-5 md:hidden" onClick={()=>setAnswerView(true)}>{done?'Xem kết quả':'Sang bài làm'}</Button>
      </div>
      <form className={cn('min-w-0 space-y-4 rounded-xl border bg-muted/25 p-4 sm:p-5', !answerView && 'hidden md:block')} onSubmit={event => {
    event.preventDefault();
    submit(choices, guided ? reflection.trim() : null);
  }}>
    <h3 className="text-base font-semibold">{answerLabel}</h3>
    {guided && <>
      <label className="grid gap-1 text-sm font-medium">Nội dung bài làm
        <textarea className="rounded-lg border bg-background p-2" rows={7} maxLength={4000} required
          disabled={busy || done || withdrawn} value={reflection} onChange={e=>setReflection(e.target.value)} /></label>
      {!!attempt.checklist.length && <details className="border-y py-3 text-sm">
        <summary className="cursor-pointer font-medium">Tiêu chí tự đối chiếu ({attempt.checklist.length})</summary>
        <ul className="mt-2 list-disc space-y-2 pl-5 leading-6">{attempt.checklist.map((line,i) => <li key={i}>{line}</li>)}</ul>
      </details>}
    </>}
    {attempt.questions.map((q,i)=><fieldset key={i} disabled={busy || done || withdrawn} className="space-y-1.5">
      <legend className="mb-2 text-sm font-semibold">{i+1}. {q.prompt}</legend>
      {q.choices.map((value,j)=><label key={j} className="flex items-start gap-2 rounded-lg border p-2 text-sm">
        <input type="radio" className="mt-1" required name={attempt.id+'-'+i} checked={choices[i]===j}
          onChange={()=>setChoices(old=>old.map((v,n)=>n===i?j:v))} />{value}</label>)}
      {done && !withdrawn && <p className="text-sm">{q.selected===q.correct?'Đúng.':'Cần ôn lại.'} {q.explanation}</p>}
    </fieldset>)}
    {withdrawn ? <p role="status">Bài đã thu hồi sau đánh giá chất lượng.</p> : done ?
      <p role="status" className="font-semibold">{guided ? 'Đã lưu bài tự luyện' : `Kết quả: ${attempt.score}/${attempt.questions.length}`}</p> :
      <Button type="submit" disabled={busy || (guided ? !reflection.trim() : choices.some(v=>v<0))}>
        {busy?'Đang lưu…':guided?'Lưu bài tự luyện':'Nộp bài'}</Button>}
      </form>
    </div>
  </article>;
}
