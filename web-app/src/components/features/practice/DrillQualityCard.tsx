'use client';

import { Button } from '@/components/ui/button';
import { kindNames, reviewNames, type DrillReview, type Verdict } from '@/services/studyDrills';

export function DrillQualityCard({row,busy,save}:{row:DrillReview;busy:boolean;save:(verdict:Exclude<Verdict,'PENDING'>,note:string)=>void}) {
  const a=row.attempt;
  return <details className="rounded-xl border bg-card p-4">
    <summary className="cursor-pointer font-medium">{a.skill} · {a.objective} · {reviewNames[a.review]}</summary>
    <div className="mt-3 space-y-3 text-sm">
      <p>{kindNames[a.kind]} · {row.model} {row.revision && `· Phiên bản mẫu ${row.revision}`}</p>
      <blockquote className="border-l-2 pl-3 text-sm text-muted-foreground">Yêu cầu từ JD · {a.source}</blockquote>
      <pre className="whitespace-pre-wrap rounded-lg bg-muted p-3">{a.material}</pre>
      {a.questions.map(q=><div key={q.prompt}><strong>{q.prompt}</strong><ul className="pl-4">
        {q.choices.map((c,i)=><li key={i}>{i===q.correct?'✓ ': '· '}{c}</li>)}</ul><p>{q.explanation}</p></div>)}
      {a.checklist.map((c,i)=><p key={i}>• {c}</p>)}
      {row.note && <p>Nhận xét đã lưu · {row.note}</p>}
      {a.review!=='REJECTED' && <form className="grid gap-2" onSubmit={e=>{
        e.preventDefault();const data=new FormData(e.currentTarget);
        save(data.get('verdict') as Exclude<Verdict,'PENDING'>, String(data.get('note')).trim());
      }}>
        <label>Kết luận<select name="verdict" className="ml-2 rounded-md border bg-background p-2">
          <option value="APPROVED">Duyệt bài</option><option value="REJECTED">Thu hồi bài</option></select></label>
        <label>Nhận xét chất lượng<textarea name="note" rows={2} required maxLength={1000} defaultValue={row.note}
          placeholder="Đề có bám mục tiêu, đủ dữ kiện và đáp án đúng không?" className="block w-full rounded-md border bg-background p-2" /></label>
        <Button className="w-fit" disabled={busy}>Lưu đánh giá</Button></form>}
    </div>
  </details>;
}
