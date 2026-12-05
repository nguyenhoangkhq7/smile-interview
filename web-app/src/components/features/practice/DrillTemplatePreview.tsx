'use client';

import { useState } from 'react';
import { drillError, drills, type DrillPreview, type Scope } from '@/services/studyDrills';

export function DrillTemplatePreview({ scope, id }: { scope: Scope; id: number }) {
  const [preview, setPreview] = useState<DrillPreview>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  return (
    <details className="text-sm">
      <summary className="cursor-pointer select-none text-xs font-semibold text-[#5c4039] dark:text-muted-foreground hover:text-[#141b2c] dark:hover:text-foreground">
        Thử mẫu với JD
      </summary>
      <form
        className="mt-3 grid gap-2.5"
        onSubmit={async (event) => {
          event.preventDefault();
          const source = String(new FormData(event.currentTarget).get('source')).trim();
          setBusy(true);
          setError('');
          setPreview(undefined);
          try {
            setPreview(await drills.preview(scope, id, source));
          } catch (e) {
            setError(drillError(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <label className="block text-xs font-semibold text-[#5c4039] dark:text-muted-foreground">
          Yêu cầu mẫu trích từ JD
          <textarea
            className="mt-1.5 block w-full rounded-lg border border-[#dbe2f9] dark:border-border bg-[#f9f9ff] dark:bg-background p-2.5 text-sm text-[#141b2c] dark:text-foreground focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
            name="source"
            required
            maxLength={1600}
            rows={2}
          />
        </label>
        <button
          type="submit"
          disabled={busy}
          className="w-fit rounded-lg border border-[#dbe2f9] dark:border-border bg-white dark:bg-card px-3.5 py-1.5 text-xs font-semibold text-[#141b2c] dark:text-foreground shadow-xs transition-colors hover:bg-[#f1f3ff] dark:hover:bg-muted disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
        >
          {busy ? 'Đang kiểm tra…' : 'Sinh đề thử'}
        </button>
      </form>

      {error && (
        <p role="alert" className="mt-2.5 text-xs font-medium text-[#ba1a1a] dark:text-red-300">
          {error}
        </p>
      )}

      {preview && (
        <div className="mt-3 space-y-2.5 rounded-xl border border-[#eef0ff] dark:border-border bg-[#f9f9ff] dark:bg-muted/40 p-4">
          <p className="text-xs font-semibold text-[#186392] dark:text-sky-300">
            Đề thử · {preview.model}
          </p>
          <pre className="whitespace-pre-wrap rounded-lg bg-white dark:bg-card p-3 text-xs leading-relaxed text-[#141b2c] dark:text-foreground border border-[#eef0ff] dark:border-border">
            {preview.material}
          </pre>
          {preview.questions.map((q) => (
            <div key={q.prompt} className="space-y-1 text-xs">
              <strong className="text-[#141b2c] dark:text-foreground">{q.prompt}</strong>
              <p className="font-medium text-[#006b2f] dark:text-emerald-300">
                Đáp án: {q.correct === null ? '' : q.choices[q.correct]}
              </p>
              <p className="text-[#5c4039] dark:text-muted-foreground">{q.explanation}</p>
            </div>
          ))}
          {preview.checklist.map((line, i) => (
            <p key={i} className="text-xs text-[#5c4039] dark:text-muted-foreground">
              • {line}
            </p>
          ))}
        </div>
      )}
    </details>
  );
}
