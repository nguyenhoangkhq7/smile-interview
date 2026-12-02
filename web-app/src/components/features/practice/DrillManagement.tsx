'use client';

import { useState } from 'react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { useDrillManagement } from '@/hooks/useDrillManagement';
import { drills, kindNames, type DrillTemplate, type Scope } from '@/services/studyDrills';
import { DrillTemplateEditor } from './DrillTemplateEditor';
import { DrillTemplatePreview } from './DrillTemplatePreview';
import { DrillQualityCard } from './DrillQualityCard';

export function DrillManagement({scope}:{scope:Scope}) {
  const state=useDrillManagement(scope);
  const [tab,setTab]=useState<'templates'|'quality'>('templates');
  const [editor,setEditor]=useState<DrillTemplate|'new'|null>(null);
  const item=editor && editor!=='new'?editor:undefined;
  return <main className="mx-auto max-w-5xl space-y-5 px-4 py-6">
    {scope==='admin' && <Link href="/admin" className="text-sm underline">Quay lại quản trị</Link>}
    <h1 className="text-2xl font-bold">Quản lý Luyện ngay</h1>
    <div className="flex gap-2">{(['templates','quality'] as const).map(t=><Button key={t} aria-pressed={tab===t}
      variant={tab===t?'default':'outline'} onClick={()=>setTab(t)}>{t==='templates'?'Cấu hình bài luyện':'Đánh giá chất lượng'}</Button>)}</div>
    {state.error && <p role="alert" className="text-destructive">{state.error} <button onClick={state.reload} className="underline">Tải lại</button></p>}
    {state.notice && <p role="status">{state.notice}</p>}
    {state.loading && <p>Đang tải…</p>}
    {tab==='templates' && <section className="space-y-3">
      <Button variant="outline" onClick={()=>setEditor('new')}>Tạo mẫu</Button>
      {editor && <DrillTemplateEditor key={item?.id??'new'} item={item} busy={state.busy} cancel={()=>setEditor(null)}
        save={async data=>{if(await state.run(()=>drills.save(scope,data,item?.id))) setEditor(null);}} />}
      {state.templates.map(t=><article className="flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-card p-4" key={t.id}>
        <div><h2 className="font-semibold">{t.objective}</h2><p className="text-sm text-muted-foreground">
          {t.skill} · {kindNames[t.kind]} · {t.published?'Đã phát hành':'Bản nháp'} · Phiên bản {t.revision}</p>
          {t.rejectedGenerations>0 && <p className="text-sm">Lượt sinh đề không đạt kiểm tra: {t.rejectedGenerations}</p>}</div>
        {t.editable && <Button variant="outline" onClick={()=>setEditor(t)}>Chỉnh sửa</Button>}
        {t.editable && <DrillTemplatePreview key={t.revision} scope={scope} id={t.id} />}</article>)}
      {!state.loading && !state.templates.length && <p>Chưa có mẫu luyện tập.</p>}</section>}
    {tab==='quality' && <section className="space-y-3">
      {state.quality && <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {Object.entries({ 'Đề đã tạo':state.quality.generated, 'Chờ đánh giá':state.quality.pending,
          'Đã duyệt':state.quality.approved, 'Đã thu hồi':state.quality.rejected }).map(([label,count])=>
          <div key={label} className="rounded-lg border bg-card p-3"><dt className="text-sm text-muted-foreground">{label}</dt><dd className="text-xl font-semibold">{count}</dd></div>)}
      </dl>}
      {state.reviews.map(row=><DrillQualityCard key={row.attempt.id+(row.reviewedAt??'')} row={row} busy={state.busy}
        save={(v,n)=>state.run(()=>drills.review(scope,row,v,n))} />)}
      {!state.loading && !state.reviews.length && <p>Chưa có bài luyện trên trang này.</p>}
      <div className="flex items-center gap-3"><Button variant="outline" disabled={state.busy || state.page===0}
        onClick={()=>state.setPage(state.page-1)}>Trang trước</Button><span>Trang {state.page+1}</span>
        <Button variant="outline" disabled={state.busy || state.reviews.length<30} onClick={()=>state.setPage(state.page+1)}>Trang sau</Button></div></section>}
  </main>;
}
