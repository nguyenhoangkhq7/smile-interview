'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { drillError, drills, type DrillPreview, type Scope } from '@/services/studyDrills';

export function DrillTemplatePreview({scope,id}:{scope:Scope; id:number}) {
  const [preview,setPreview]=useState<DrillPreview>();
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  return <details className="basis-full text-sm">
    <summary className="cursor-pointer font-medium">Thử mẫu với JD</summary>
    <form className="mt-3 grid gap-2" onSubmit={async event=>{
      event.preventDefault();
      const source=String(new FormData(event.currentTarget).get('source')).trim();
      setBusy(true);setError('');setPreview(undefined);
      try {setPreview(await drills.preview(scope,id,source));}
      catch(e){setError(drillError(e));} finally{setBusy(false);}
    }}>
      <label>Yêu cầu mẫu trích từ JD<textarea className="block w-full rounded-md border bg-background p-2"
        name="source" required maxLength={1600} rows={2} /></label>
      <Button type="submit" variant="outline" disabled={busy} className="w-fit">{busy?'Đang kiểm tra…':'Sinh đề thử'}</Button>
    </form>
    {error && <p role="alert" className="mt-2 text-destructive">{error}</p>}
    {preview && <div className="mt-3 space-y-2 rounded-lg bg-muted/50 p-3">
      <p className="font-medium">Đề thử · {preview.model}</p><pre className="whitespace-pre-wrap">{preview.material}</pre>
      {preview.questions.map(q=><div key={q.prompt}><strong>{q.prompt}</strong>
        <p>Đáp án: {q.correct===null?'':q.choices[q.correct]}</p><p>{q.explanation}</p></div>)}
      {preview.checklist.map((line,i)=><p key={i}>{line}</p>)}
    </div>}
  </details>;
}
