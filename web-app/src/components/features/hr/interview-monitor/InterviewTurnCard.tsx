import { Bot, CheckCircle2, ChevronDown, Code2, User } from 'lucide-react';
import type { InterviewTurn, InterviewTurnEvidence } from '@/services/hrInterview';
import styles from '../hr-workspace.module.css';

const statusLabels: Record<InterviewTurn['status'], string> = {
  WAITING_FOR_ANSWER: 'Chờ trả lời',
  GRADING: 'Đang chấm',
  GRADED: 'Đã chấm',
  GRADING_FAILED: 'Chấm gặp lỗi',
  UNASSESSED: 'Chưa chấm',
};
const statusTones: Record<InterviewTurn['status'], string> = {
  WAITING_FOR_ANSWER: 'neutral',
  GRADING: 'progress',
  GRADED: 'success',
  GRADING_FAILED: 'error',
  UNASSESSED: 'neutral',
};
const modeLabels: Record<string, string> = {
  CODING: 'Lập trình',
  DEBUGGING: 'Gỡ lỗi',
  DESIGN: 'Thiết kế',
  TECHNICAL_EXPLANATION: 'Giải thích kỹ thuật',
  BEHAVIORAL: 'Hành vi',
};
const performanceLabels: Record<string, string> = {
  AT_TARGET: 'Đạt yêu cầu',
  ABOVE: 'Vượt yêu cầu',
  BELOW: 'Dưới yêu cầu',
  UNDETERMINED: 'Chưa đủ căn cứ',
};

function performanceTone(item: InterviewTurnEvidence): string {
  if (item.observation === 'NO_EVIDENCE' || item.performance === 'BELOW') {
    return 'bg-red-500/10 text-red-700 dark:text-red-300';
  }
  if (item.performance === 'ABOVE' || item.performance === 'AT_TARGET') {
    return 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300';
  }
  return 'bg-muted text-muted-foreground';
}

function EvidenceItem({ item }: { item: InterviewTurnEvidence }) {
  const outcome = item.observation === 'NO_EVIDENCE' ? 'Thiếu bằng chứng' : performanceLabels[item.performance];
  return (
    <li className="space-y-1.5 rounded-lg border border-border/80 bg-card p-2.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 font-medium text-foreground break-words">{item.criterion}</p>
        {outcome && (
          <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold ${performanceTone(item)}`}>
            {outcome}
          </span>
        )}
      </div>
      {item.excerpt && <blockquote className={styles.quote + ' whitespace-pre-wrap text-[11px]'}>{item.excerpt}</blockquote>}
      {item.rationale && <p className="text-[11px] text-muted-foreground break-words">{item.rationale}</p>}
    </li>
  );
}

function GradingResult({ turn }: { turn: InterviewTurn }) {
  if (turn.status !== 'GRADED') return null;
  return (
    <section className="rounded-lg border border-emerald-500/20 bg-emerald-500/5 p-2.5 space-y-2 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="inline-flex items-center gap-1.5 font-semibold text-emerald-800 dark:text-emerald-300">
          <CheckCircle2 size={13} aria-hidden="true" />
          Nhận xét & chấm điểm AI
        </h4>
        {turn.codeChecks && (
          <span className="rounded-md bg-card px-2 py-0.5 text-[11px] font-semibold text-foreground border border-border">
            Test code: {turn.codeChecks.passed}/{turn.codeChecks.total}
          </span>
        )}
      </div>
      {turn.feedback && (
        <p className="whitespace-pre-wrap break-words leading-relaxed text-foreground/90">{turn.feedback}</p>
      )}
      {turn.evidence.length > 0 && (
        <details className={styles.disclosure + ' group'} open={turn.evidence.length <= 2}>
          <summary className={styles.link + ' flex list-none items-center gap-1 text-xs [&::-webkit-details-marker]:hidden'}>
            Bằng chứng theo tiêu chí ({turn.evidence.length})
            <ChevronDown className="size-3.5 group-open:rotate-180" aria-hidden="true" />
          </summary>
          <ul className="mt-2 space-y-1.5">
            {turn.evidence.map((item, index) => (
              <EvidenceItem key={item.criterion + '-' + index} item={item} />
            ))}
          </ul>
        </details>
      )}
      {!turn.feedback && !turn.codeChecks && turn.evidence.length === 0 && (
        <p className="text-muted-foreground">Lượt này chưa có nhận xét chi tiết.</p>
      )}
    </section>
  );
}

export function InterviewTurnCard({ turn }: { turn: InterviewTurn }) {
  return (
    <article className={styles.turn + ' space-y-2.5 p-3.5! text-xs'} data-state={turn.status}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-md bg-primary/12 px-2 py-0.5 text-xs font-bold text-primary">
          Lượt {turn.number}
        </span>
        {turn.mode && modeLabels[turn.mode] && (
          <span className="rounded-md bg-muted px-2 py-0.5 font-medium text-foreground">
            {modeLabels[turn.mode]}
          </span>
        )}
        <span data-tone={statusTones[turn.status]} className={styles.badge + ' ml-auto text-[11px]!'}>
          {statusLabels[turn.status]}
        </span>
      </div>

      {/* AI Question */}
      <div className="rounded-lg bg-muted/50 px-3 py-2 space-y-1">
        <p className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-muted-foreground">
          <Bot size={13} className="text-primary" aria-hidden="true" />
          Câu hỏi của AI
        </p>
        <p className="whitespace-pre-wrap break-words text-[13px] font-medium leading-relaxed text-foreground">
          {turn.question}
        </p>
      </div>

      {/* Candidate Answer */}
      {(turn.answer || turn.submittedCode) && (
        <div className="rounded-lg border border-border/75 bg-background px-3 py-2 space-y-1.5">
          <p className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-muted-foreground">
            <User size={13} aria-hidden="true" />
            Trả lời của ứng viên
          </p>
          {turn.answer && (
            <p className="whitespace-pre-wrap break-words text-[13px] leading-relaxed text-foreground/90">
              {turn.answer}
            </p>
          )}
          {turn.submittedCode && (
            <details className={styles.disclosure}>
              <summary className={styles.link + ' inline-flex items-center gap-1 text-xs'}>
                <Code2 size={13} aria-hidden="true" />
                Xem mã nguồn đã nộp
              </summary>
              <pre className="mt-1.5 max-h-72 overflow-auto rounded-lg border bg-muted/40 p-2.5 text-[11px] leading-relaxed">
                {turn.submittedCode}
              </pre>
            </details>
          )}
        </div>
      )}

      <GradingResult turn={turn} />
    </article>
  );
}
