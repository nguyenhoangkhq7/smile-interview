import Link from 'next/link';
import { ArrowUpRight } from 'lucide-react';
import type { CriterionAttempt } from '@/services/studyPlans';
import { assessmentLabels } from './result/resultData';

export function RecheckAttemptEvidence({ attempt, label, empty }: {
  attempt: CriterionAttempt | null;
  label: string;
  empty: string;
}) {
  return (
    <section className="flex min-w-0 flex-col overflow-hidden rounded-lg border bg-card">
      <div className="border-b bg-muted/25 px-3 py-2">
        <h4 className="text-xs font-medium text-muted-foreground">{label}</h4>
        {attempt && <p className="mt-0.5 text-sm leading-snug font-semibold">{assessmentLabels[attempt.assessment]}</p>}
      </div>
      {attempt?.turns.length ? (
        <ol className="divide-y px-3 text-xs leading-relaxed">
          {attempt.turns.map((turn, index) => (
            <li key={index} className="space-y-1.5 py-2.5 wrap-anywhere">
              <p><strong>Câu hỏi</strong><br />{turn.question}</p>
              {turn.code && <pre className="overflow-auto rounded bg-muted p-2">{turn.code}</pre>}
              {(turn.transcript || turn.answer) && (
                <p className="rounded-md bg-muted/45 px-2 py-1.5 whitespace-pre-wrap"><strong>Trả lời</strong><br />{turn.transcript || turn.answer}</p>
              )}
            </li>
          ))}
        </ol>
      ) : <p className="px-3 py-2.5 text-xs leading-relaxed text-muted-foreground">{empty}</p>}
      {attempt && <div className="mt-auto border-t px-3 py-2">
        <Link className="inline-flex items-center gap-1 text-xs font-medium text-brand-green hover:underline dark:text-emerald-300"
          href={`/interview/session/${encodeURIComponent(attempt.sessionId)}/result`}>
          Xem báo cáo lượt này <ArrowUpRight size={12} aria-hidden="true" />
        </Link>
      </div>}
    </section>
  );
}
