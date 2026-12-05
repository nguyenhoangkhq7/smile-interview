'use client';

import { kindNames, reviewNames, type DrillReview, type Verdict } from '@/services/studyDrills';

const REVIEW_BADGE_STYLES: Record<Verdict, string> = {
  PENDING: 'bg-[#f1f3ff] dark:bg-muted text-[#5c4039] dark:text-muted-foreground',
  APPROVED: 'bg-[#daf8e0] dark:bg-emerald-950 text-[#006b2f] dark:text-emerald-300',
  REJECTED: 'bg-[#ffebe8] dark:bg-red-950/55 text-[#ba1a1a] dark:text-red-300',
};

export function DrillQualityCard({
  row,
  busy,
  save,
}: {
  row: DrillReview;
  busy: boolean;
  save: (verdict: Exclude<Verdict, 'PENDING'>, note: string) => void;
}) {
  const a = row.attempt;

  return (
    <details className="rounded-xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-5 shadow-xs transition-shadow hover:shadow-sm">
      <summary className="flex cursor-pointer flex-wrap items-center justify-between gap-2 text-sm font-semibold text-[#141b2c] dark:text-foreground">
        <span className="flex flex-wrap items-center gap-2">
          <span className="rounded-md bg-[#f1f3ff] dark:bg-muted px-2 py-0.5 font-mono text-xs font-medium text-[#141b2c] dark:text-foreground">
            {a.skill}
          </span>
          <span>{a.objective}</span>
        </span>
        <span className={`rounded-md px-2.5 py-0.5 text-xs font-medium ${REVIEW_BADGE_STYLES[a.review]}`}>
          {reviewNames[a.review]}
        </span>
      </summary>

      <div className="mt-4 space-y-3 border-t border-[#eef0ff] dark:border-border pt-4 text-sm">
        <p className="text-xs font-medium text-[#5c4039] dark:text-muted-foreground">
          {kindNames[a.kind]} · {row.model} {row.revision && `· Phiên bản mẫu ${row.revision}`}
        </p>

        <blockquote className="rounded-r-lg border-l-2 border-primary/50 bg-[#f9f9ff] dark:bg-muted/40 py-2 pl-3 pr-3 text-xs text-[#5c4039] dark:text-muted-foreground">
          Yêu cầu từ JD · {a.source}
        </blockquote>

        <pre className="whitespace-pre-wrap rounded-lg border border-[#eef0ff] dark:border-border bg-[#f9f9ff] dark:bg-muted/50 p-3.5 text-xs leading-relaxed text-[#141b2c] dark:text-foreground">
          {a.material}
        </pre>

        {a.questions.map((q) => (
          <div key={q.prompt} className="space-y-1.5 text-xs">
            <strong className="text-[#141b2c] dark:text-foreground">{q.prompt}</strong>
            <ul className="space-y-0.5 pl-4 text-[#5c4039] dark:text-muted-foreground">
              {q.choices.map((c, i) => (
                <li
                  key={i}
                  className={i === q.correct ? 'font-semibold text-[#006b2f] dark:text-emerald-300' : undefined}
                >
                  {i === q.correct ? '✓ ' : '· '}
                  {c}
                </li>
              ))}
            </ul>
            <p className="text-[#5c4039] dark:text-muted-foreground">{q.explanation}</p>
          </div>
        ))}

        {a.checklist.map((c, i) => (
          <p key={i} className="text-xs text-[#5c4039] dark:text-muted-foreground">
            • {c}
          </p>
        ))}

        {row.note && (
          <p className="rounded-lg bg-[#f1f3ff] dark:bg-muted px-3 py-2 text-xs text-[#141b2c] dark:text-foreground">
            <strong>Nhận xét đã lưu:</strong> {row.note}
          </p>
        )}

        {a.review !== 'REJECTED' && (
          <form
            className="grid gap-3 border-t border-[#eef0ff] dark:border-border pt-3"
            onSubmit={(e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              save(
                data.get('verdict') as Exclude<Verdict, 'PENDING'>,
                String(data.get('note')).trim(),
              );
            }}
          >
            <label className="flex items-center gap-2 text-xs font-semibold text-[#5c4039] dark:text-muted-foreground">
              Kết luận
              <select
                name="verdict"
                className="rounded-lg border border-[#dbe2f9] dark:border-border bg-[#f9f9ff] dark:bg-background px-3 py-1.5 text-xs font-medium text-[#141b2c] dark:text-foreground"
              >
                <option value="APPROVED">Duyệt bài</option>
                <option value="REJECTED">Thu hồi bài</option>
              </select>
            </label>

            <label className="block text-xs font-semibold text-[#5c4039] dark:text-muted-foreground">
              Nhận xét chất lượng
              <textarea
                name="note"
                rows={2}
                required
                maxLength={1000}
                defaultValue={row.note}
                placeholder="Đề có bám mục tiêu, đủ dữ kiện và đáp án đúng không?"
                className="mt-1.5 block w-full rounded-lg border border-[#dbe2f9] dark:border-border bg-[#f9f9ff] dark:bg-background p-2.5 text-sm text-[#141b2c] dark:text-foreground focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
              />
            </label>

            <button
              type="submit"
              disabled={busy}
              className="w-fit rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow-xs transition-colors hover:bg-primary-hover active:bg-primary-pressed disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
            >
              Lưu đánh giá
            </button>
          </form>
        )}
      </div>
    </details>
  );
}
