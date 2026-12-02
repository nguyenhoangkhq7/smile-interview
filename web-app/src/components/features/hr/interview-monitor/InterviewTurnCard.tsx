import { ChevronDown } from 'lucide-react';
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
  WAITING_FOR_ANSWER: 'neutral', GRADING: 'progress', GRADED: 'success', GRADING_FAILED: 'error', UNASSESSED: 'neutral',
};
const modeLabels: Record<string, string> = {
  CODING: 'Lập trình', DEBUGGING: 'Gỡ lỗi', DESIGN: 'Thiết kế',
  TECHNICAL_EXPLANATION: 'Giải thích kỹ thuật', BEHAVIORAL: 'Hành vi',
};
const performanceLabels: Record<string, string> = {
  AT_TARGET: 'Đạt yêu cầu', ABOVE: 'Vượt yêu cầu', BELOW: 'Dưới yêu cầu', UNDETERMINED: 'Chưa đủ căn cứ',
};

function EvidenceItem({ item }: { item: InterviewTurnEvidence }) {
  const outcome = item.observation === 'NO_EVIDENCE' ? 'Thiếu bằng chứng' : performanceLabels[item.performance];
  return <li className="space-y-2 rounded-lg border bg-card p-3">
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
      <p className="min-w-0 font-medium break-words">{item.criterion}</p>
      {outcome && <span className="shrink-0 text-xs font-medium text-muted-foreground">{outcome}</span>}
    </div>
    {item.excerpt && <blockquote className={styles.quote + ' whitespace-pre-wrap'}>{item.excerpt}</blockquote>}
    {item.rationale && <p className="text-muted-foreground break-words">{item.rationale}</p>}
  </li>;
}

function GradingResult({ turn }: { turn: InterviewTurn }) {
  if (turn.status !== 'GRADED') return null;
  return <section className={styles.inset + ' space-y-2.5'}>
    <h4 className="font-semibold">Kết quả chấm</h4>
    {turn.feedback && <p className="whitespace-pre-wrap break-words">{turn.feedback}</p>}
    {turn.codeChecks && <p className="text-muted-foreground">
      Bài kiểm tra mã đạt <strong className="text-foreground">{turn.codeChecks.passed}/{turn.codeChecks.total}</strong>
    </p>}
    {turn.evidence.length > 0 && <details className={styles.disclosure + ' group'}>
      <summary className={styles.link + ' flex list-none items-center gap-1 [&::-webkit-details-marker]:hidden'}>
        Bằng chứng theo tiêu chí ({turn.evidence.length})<ChevronDown className="size-4 group-open:rotate-180" aria-hidden="true" />
      </summary>
      <ul className="mt-3 space-y-2">{turn.evidence.map((item, index) =>
        <EvidenceItem key={item.criterion + '-' + index} item={item} />)}</ul>
    </details>}
    {!turn.feedback && !turn.codeChecks && turn.evidence.length === 0 &&
      <p className="text-muted-foreground">Lượt này chưa có nhận xét chi tiết.</p>}
  </section>;
}

export function InterviewTurnCard({ turn }: { turn: InterviewTurn }) {
  return <article className={styles.turn + ' space-y-3 text-sm'} data-state={turn.status}>
    <div className="flex flex-wrap items-center gap-2">
      <h3 className="font-semibold">Câu {turn.number}</h3>
      {turn.mode && modeLabels[turn.mode] && <span className="text-muted-foreground">· {modeLabels[turn.mode]}</span>}
      <span data-tone={statusTones[turn.status]} className={styles.badge + ' ml-auto'}>
        {statusLabels[turn.status]}
      </span>
    </div>
    <p className="whitespace-pre-wrap break-words text-base font-medium">{turn.question}</p>
    {(turn.answer || turn.submittedCode) && <section className="space-y-2 border-t pt-3">
      <h4 className="font-semibold">Câu trả lời</h4>
      {turn.answer && <p className="whitespace-pre-wrap break-words">{turn.answer}</p>}
      {turn.submittedCode && <details className={styles.disclosure}>
        <summary className={styles.link}>Xem mã đã nộp</summary>
        <pre className="mt-2 max-h-80 overflow-auto rounded-lg border bg-muted/40 p-3 text-xs">{turn.submittedCode}</pre>
      </details>}
    </section>}
    <GradingResult turn={turn} />
  </article>;
}
