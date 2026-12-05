'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { useStudyDrill } from '@/hooks/useStudyDrill';
import { taskUrl } from '@/services/studyDrills';
import { DrillPlayer } from './DrillPlayer';

export function StudyDrillPanel({profileId,taskId,skill}:{profileId:string;taskId:number;skill?:string|null}) {
  const state = useStudyDrill(taskUrl(profileId,taskId),skill);
  const [template,setTemplate] = useState<string>();
  const selected = template ?? String(state.workspace?.templates[0]?.id ?? '');
  const active = state.current;
  return <section className="space-y-5 bg-card px-4 py-5 sm:px-6 sm:py-6" aria-label="Bài luyện">
    {!active && <h2 className="text-xl font-semibold">Bài luyện</h2>}
    {state.error && <p role="alert" className="text-sm text-destructive">{state.error} <button type="button" className="underline" onClick={state.reload}>Tải lại</button></p>}
    {!state.workspace && !state.error && <p role="status">Đang tải bài luyện…</p>}
    {active && <DrillPlayer key={active.id} attempt={active} submit={state.submit} busy={state.busy} />}
    {state.workspace && (!active || active.submittedAt || active.review==='REJECTED') && (skill ?
      <div className="flex flex-wrap items-end gap-2">
        {state.workspace.criterion ? <p className="min-w-0 flex-1 text-sm">{state.workspace.criterion}</p> :
        <label className="grid min-w-0 flex-1 gap-1 text-sm">Mục tiêu luyện tập
          <select className="w-full rounded-md border bg-background p-2" value={selected} disabled={state.busy} onChange={e=>setTemplate(e.target.value)}>
            {state.workspace.templates.map(t=><option key={t.id} value={t.id}>{t.objective}</option>)}
            <option value="">Tự luyện theo đầu việc · chưa chấm tự động</option>
          </select></label>}
        <Button type="button" disabled={state.busy} onClick={()=>state.start(selected && !state.workspace?.criterion ? Number(selected) : null)}>
          {state.busy?'Đang tạo và kiểm tra đề…':active?'Luyện tiếp':'Bắt đầu bài luyện'}</Button>
      </div> : <p className="text-sm text-muted-foreground">Chọn kỹ năng liên quan trong đầu việc để tạo bài theo JD.</p>)}
    {!!state.workspace?.attempts.length && <details><summary className="cursor-pointer text-sm font-medium">Lịch sử luyện tập ({state.workspace.attempts.length})</summary>
      <ul className="mt-2 space-y-1">{state.workspace.attempts.map(a=><li key={a.id}><button type="button" disabled={state.busy}
        className="text-left text-sm underline" onClick={()=>state.setCurrent(a)}>{a.objective} · {a.review==='REJECTED'?'Đã thu hồi':!a.submittedAt?'Đang làm':a.score===null?'Đã tự luyện':`${a.score}/${a.questions.length}`}</button></li>)}</ul></details>}
  </section>;
}
