'use client';

import { useState, type ReactNode } from 'react';
import { ChevronDown } from 'lucide-react';
import { pair, taskLabel } from '@/lib/interviewAxes';
import { MarkdownContent } from '@/components/common/MarkdownContent';
import { skillLabel } from '@/components/features/applications/applicationUi';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { EvidenceTurn, TurnReview } from '@/services/evidenceInterview';
import { ResultFilter } from './ResultControls';
import { looksLikeRawCode, modeDisplayLabels, normalizeSameText, skillStatuses, uniqueFindings, type ResultData } from './resultData';
import styles from './interview-result.module.css';

type Question = ResultData['questions'][number];
type QuestionFilter = 'all' | Question['badge']['key'];

const questionPageSize = 5;
const verdictLabels: Record<QuestionFilter, string> = {
  all: 'Tất cả',
  strong: 'Đạt yêu cầu',
  diagnostic: 'Đúng ở lượt chẩn đoán',
  extension: 'Mở rộng',
  review: 'Cần đối chiếu',
  assisted: 'Chưa độc lập',
  unverified: 'Chưa xác nhận độ khó',
  weak: 'Cần cải thiện',
  clarified: 'Hỏi làm rõ tiếp',
  partial: 'Chưa kết luận',
  retry: 'Làm lại sau góp ý',
};

const pointLabels = {
  PRESENT: 'Đã thể hiện',
  INCORRECT: 'Cần sửa',
  MISSING: 'Chưa thể hiện',
  NOT_ASKED: 'Câu này chưa hỏi',
};

function CodeBlock({ content }: { content: string }) {
  return <pre className="max-w-full overflow-x-auto rounded-lg border bg-muted p-3 font-mono text-sm leading-relaxed whitespace-pre text-foreground"><code>{content.trimEnd()}</code></pre>;
}

function AnswerContent({ content, mode }: { content: string; mode: EvidenceTurn['mode'] }) {
  return looksLikeRawCode(content, mode)
    ? <CodeBlock content={content} />
    : <MarkdownContent className={styles.markdown} content={content} />;
}

function DetailNote({ label, children }: { label: string; children: ReactNode }) {
  return (
    <details className="rounded-lg border bg-card px-3">
      <summary className="cursor-pointer rounded-sm py-2 text-sm font-semibold text-(--result-link) focus-visible:outline-2">{label}</summary>
      <div className="space-y-2 pb-3">{children}</div>
    </details>
  );
}

function QuestionPrompt({ turn }: { turn: EvidenceTurn }) {
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold">Đề bài</h3>
      <MarkdownContent className={styles.markdown} content={turn.question} />
      {!!turn.clarifications?.length && (
        <DetailNote label={`Trao đổi và gợi ý (${turn.clarifications.length})`}>
          {turn.clarifications.map((item, index) => (
            <div key={index} className="space-y-1 rounded-md bg-secondary p-2.5">
              <p className="font-medium">{item.kind === 'HINT' ? 'Gợi ý đã xin' : item.question}</p>
              <p className="text-muted-foreground">{item.answer}</p>
            </div>
          ))}
        </DetailNote>
      )}
    </div>
  );
}

function CodingChecks({ checks }: { checks: NonNullable<EvidenceTurn['coding_checks']> }) {
  return (
    <DetailNote label={`Kiểm thử tự động · Đạt ${checks.passed}/${checks.total} ca`}>
      {checks.compile_error && <pre className="max-h-32 overflow-auto rounded-md bg-destructive/10 p-2 font-mono text-xs whitespace-pre-wrap text-destructive">{checks.compile_error}</pre>}
      {!!checks.sample_results?.length && (
        <ul className="space-y-2">
          {checks.sample_results.map((sample, index) => (
            <li key={index} className="space-y-1 rounded-md bg-secondary p-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">{sample.name}</span>
                <span className={cn('rounded-full border px-2 py-0.5 font-semibold', sample.passed ? skillStatuses.strong.tone : skillStatuses.weak.tone)}>
                  {sample.passed ? 'Đạt' : 'Chưa đạt'}
                </span>
              </div>
              {sample.error ? <p className="font-mono text-destructive">{sample.error}</p> : !sample.passed && (
                <p className="font-mono text-muted-foreground">Thực tế {sample.actual_output || '(rỗng)'} · Kỳ vọng {sample.expected_output}</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </DetailNote>
  );
}

function QuestionAnswer({ turn }: { turn: EvidenceTurn }) {
  return (
    <div className="space-y-2 rounded-xl border bg-card p-3 sm:p-4">
      <h3 className="text-sm font-semibold">Câu trả lời của bạn</h3>
      {turn.submitted_code ? <>
        <CodeBlock content={turn.submitted_code} />
        {turn.transcript && <MarkdownContent className={styles.markdown} content={turn.transcript} />}
      </> : <AnswerContent content={turn.answer || 'Chưa có câu trả lời.'} mode={turn.mode} />}
      {turn.coding_checks && <CodingChecks checks={turn.coding_checks} />}
    </div>
  );
}

function ReviewFeedback({ review }: { review: TurnReview }) {
  return (
    <div className="space-y-2">
      {review.reason && <MarkdownContent className={styles.markdown} content={review.reason} />}
      {review.excerpt && <blockquote className="border-l-2 pl-3 whitespace-pre-wrap text-muted-foreground">{review.excerpt}</blockquote>}
      {review.answer_points?.length ? (
        <ul className="list-disc space-y-2 pl-5">
          {review.answer_points.map((point, index) => (
            <li key={index}>
              <strong className="font-semibold">{pointLabels[point.status]}</strong> · {point.check}
              {point.excerpt && <blockquote className="border-l-2 pl-3 text-muted-foreground">{point.excerpt}</blockquote>}
            </li>
          ))}
        </ul>
      ) : !!review.gaps?.length && <p>Phần cần làm rõ · {review.gaps.join(' · ')}</p>}
      {review.follow_up_status === 'NOT_ASKED' && <p className="text-muted-foreground">Phiên đã kết thúc trước khi có câu trả lời bổ sung cho tiêu chí này.</p>}
      {!!review.delivery_notes?.length && (
        <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
          {review.delivery_notes.map((note, index) => <li key={index}>{note}</li>)}
        </ul>
      )}
      {review.next_step && <MarkdownContent className={styles.markdown} content={review.next_step} />}
      {review.reference_answer && <DetailNote label="Gợi ý trả lời"><MarkdownContent className={styles.markdown} content={review.reference_answer} /></DetailNote>}
      {review.level_up_tip && <DetailNote label="Gợi ý nâng cao"><MarkdownContent className={styles.markdown} content={review.level_up_tip} /></DetailNote>}
    </div>
  );
}

function QuestionFeedback({ question }: { question: Question }) {
  const { turn, reviews, evidence, clarifiedLater } = question;
  const feedback = turn.feedback?.trim();
  const rationales = uniqueFindings(evidence.map(item => item.rationale)).filter(item => !feedback || !normalizeSameText(item, feedback));
  const excerpts = uniqueFindings(evidence.map(item => item.response_excerpt ?? '')).filter(item => !normalizeSameText(item, turn.answer || ''));

  return (
    <div className="space-y-2 rounded-xl border bg-card p-3 sm:p-4">
      <h3 className="text-sm font-semibold text-(--result-info)">Nhận xét câu trả lời</h3>
      {reviews.length > 0 ? reviews.map((review, index) => <ReviewFeedback key={index} review={review} />) : (
        <>
          {feedback && <MarkdownContent className={styles.markdown} content={feedback} />}
          {rationales.map(item => <MarkdownContent className={styles.markdown} key={item} content={item} />)}
          {excerpts.length > 0 && (
            <DetailNote label="Đoạn trả lời được ghi nhận">
              {excerpts.map(item => <AnswerContent key={item} content={item} mode={turn.mode} />)}
            </DetailNote>
          )}
          {!feedback && !rationales.length && !excerpts.length && (
            <p className="text-muted-foreground">{clarifiedLater ? 'Người phỏng vấn đã hỏi tiếp để làm rõ.' : 'Chưa có nhận xét cho câu trả lời này.'}</p>
          )}
        </>
      )}
    </div>
  );
}

function QuestionCard({ question }: { question: Question }) {
  const { turn, skillId, badge, index } = question;
  const observed = taskLabel({ questionDepth: turn.question_depth, questionDifficulty: turn.question_difficulty,
    evidenceRole: turn.evidence_role });
  const target = pair(question.target?.target_depth, question.target?.target_difficulty);
  const mode = modeDisplayLabels[turn.mode] ?? turn.mode;

  return (
    <details className={cn(styles.panel, 'group/question')}>
      <summary className={cn(styles.disclosure, 'flex items-start gap-3 rounded-2xl p-3.5 hover:bg-secondary sm:p-4')}>
        <span aria-label={`Câu ${index + 1}`} className="grid size-8 shrink-0 place-items-center rounded-lg bg-secondary text-sm font-semibold text-muted-foreground tabular-nums">
          {String(index + 1).padStart(2, '0')}
        </span>
        <span className="min-w-0 flex-1 space-y-1.5">
          {(skillId || mode) && <span className="block text-xs leading-5 text-muted-foreground">{[skillId && skillLabel(skillId), mode].filter(Boolean).join(' · ')}</span>}
          <span className="line-clamp-2 text-sm leading-relaxed font-semibold wrap-anywhere">{turn.question}</span>
          {observed && !question.inconsistent && (
            <span className="block text-xs font-medium text-muted-foreground">
              {question.reviews.some(review => review.difficulty_unverified) && 'Theo kế hoạch '}
              {observed}{target && ` · Mục tiêu ${target}`}
              {turn.action === 'CLARIFY' && ' · Làm rõ'}
              {turn.practice_step === 'TRANSFER' && ' · Vận dụng độc lập'}
            </span>
          )}
          <span className={cn('inline-block max-w-full rounded-full border px-2.5 py-0.5 text-xs font-semibold leading-5', badge.tone)}>{badge.label}</span>
        </span>
        <ChevronDown size={17} aria-hidden="true" className="mt-1 shrink-0 text-muted-foreground group-open/question:rotate-180" />
      </summary>
      <div className="space-y-4 rounded-b-2xl border-t bg-secondary p-3.5 text-sm leading-relaxed wrap-anywhere sm:p-4">
        <QuestionPrompt turn={turn} />
        <QuestionAnswer turn={turn} />
        <QuestionFeedback question={question} />
      </div>
    </details>
  );
}

export function ResultQuestions({ questions }: { questions: ResultData['questions'] }) {
  const [mode, setMode] = useState('all');
  const [verdict, setVerdict] = useState<QuestionFilter>('all');
  const [limit, setLimit] = useState(questionPageSize);
  const modes = [...new Set(questions.map(item => item.turn.mode).filter(Boolean))];
  const byMode = mode === 'all' ? questions : questions.filter(item => item.turn.mode === mode);
  const verdicts = [...new Set(byMode.map(item => item.badge.key))];
  const filtered = verdict === 'all' ? byMode : byMode.filter(item => item.badge.key === verdict);

  return (
    <section id="questions" aria-labelledby="result-questions-title" className={cn(styles.section, 'space-y-3')}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="result-questions-title" className="text-xl font-bold tracking-tight sm:text-2xl">
          Câu hỏi và trả lời <span className="ml-1 text-sm font-medium text-muted-foreground">({questions.length})</span>
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          {modes.length > 1 && <ResultFilter value={mode} label="Dạng câu"
            options={[{ id: 'all', label: 'Tất cả' }, ...modes.map(id => ({ id, label: modeDisplayLabels[id] ?? id }))]}
            onChange={value => { setMode(value); setVerdict('all'); setLimit(questionPageSize); }} />}
          {verdicts.length > 1 && <ResultFilter value={verdict} label="Kết quả câu hỏi"
            options={(['all', ...verdicts] as const).map(id => ({ id, label: verdictLabels[id] }))}
            onChange={value => { setVerdict(value); setLimit(questionPageSize); }} />}
        </div>
      </div>
      <div className="space-y-2">
        {filtered.slice(0, limit).map(question => <QuestionCard key={question.turn.turn_id} question={question} />)}
      </div>
      {filtered.length > limit && <Button variant="outline" className="h-10 bg-card" onClick={() => setLimit(limit + questionPageSize)}>Xem thêm {filtered.length - limit} câu</Button>}
    </section>
  );
}
