import Link from 'next/link';
import { ArrowUpRight, ChevronDown } from 'lucide-react';
import type { CriterionAttempt } from '@/services/studyPlans';
import { assessmentLabels } from './result/resultData';
import { pair, taskLabel } from '@/lib/interviewAxes';

export function RecheckAttemptEvidence({ attempt, label, empty, collapsibleTurns = false }: {
  attempt: CriterionAttempt | null;
  label?: string;
  empty: string;
  collapsibleTurns?: boolean;
}) {
  return (
    <section className="flex min-w-0 flex-col overflow-hidden rounded-lg border bg-card">
      {label && <div className="border-b bg-muted/25 px-3 py-2">
        <h4 className="text-xs font-medium text-muted-foreground">{label}</h4>
        {attempt && <p className="mt-0.5 text-sm leading-snug font-semibold">{assessmentLabels[attempt.assessment]}</p>}
      </div>}
      {attempt && pair(attempt.targetDepth, attempt.targetDifficulty) && (
        <p className="px-3 pt-2 text-xs font-medium">Mục tiêu · {pair(attempt.targetDepth, attempt.targetDifficulty)}</p>
      )}
      {attempt?.turns.length ? (
        <ol className="divide-y px-3 text-xs leading-relaxed">
          {attempt.turns.map((turn, index) => {
            const answer = turn.transcript || turn.answer;
            const response = <>
              {turn.code && <pre className="overflow-auto rounded bg-muted p-2">{turn.code}</pre>}
              {answer && <p className="rounded-md bg-muted/45 px-2 py-1.5 whitespace-pre-wrap"><strong>Trả lời</strong><br />{answer}</p>}
            </>;
            return (
              <li key={index} className="space-y-1.5 py-2.5 wrap-anywhere">
                {taskLabel(turn) && <p className="font-medium text-muted-foreground">{taskLabel(turn)}</p>}
                {collapsibleTurns ? (
                  <details className="group/question">
                    <summary className="flex cursor-pointer list-none items-start gap-2 rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
                      <span className="min-w-0 flex-1">
                        <span className="block font-semibold text-text-secondary">Câu {index + 1}</span>
                        <span className="line-clamp-2 group-open/question:line-clamp-none">{turn.question}</span>
                      </span>
                      <ChevronDown size={14} aria-hidden="true" className="mt-0.5 shrink-0 text-muted-foreground group-open/question:rotate-180" />
                    </summary>
                    <div className="space-y-1.5 pt-2">
                      {response}
                      {!turn.code && !answer && <p className="text-muted-foreground">Chưa ghi nhận câu trả lời.</p>}
                    </div>
                  </details>
                ) : <>
                  <p><strong>Câu hỏi</strong><br />{turn.question}</p>
                  {response}
                </>}
              </li>
            );
          })}
        </ol>
      ) : <p className="px-3 py-2.5 text-xs leading-relaxed text-muted-foreground">{empty}</p>}
      {attempt && <div className="mt-auto border-t px-3 py-2">
        <Link className="inline-flex items-center gap-1 text-xs font-medium text-brand-green hover:underline"
          href={`/interview/session/${encodeURIComponent(attempt.sessionId)}/result`}>
          Xem báo cáo lượt này <ArrowUpRight size={12} aria-hidden="true" />
        </Link>
      </div>}
    </section>
  );
}
