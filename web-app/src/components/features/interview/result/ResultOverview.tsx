import { CircleCheck, ClipboardCheck, Target, TriangleAlert } from 'lucide-react';
import { MarkdownContent } from '@/components/common/MarkdownContent';
import { cn } from '@/lib/utils';
import type { EvidenceSession } from '@/services/evidenceInterview';
import { FindingList } from './ResultControls';
import { assessmentLabels, assessmentStatus, resultReasons, skillStatuses, uniqueFindings, type ResultData } from './resultData';
import styles from './interview-result.module.css';

function ReadinessSummary({ data }: { data: ResultData }) {
  const { weightedReadiness, readinessDisplay, plannedObjectives, hiringSignal, coverage } = data;
  const { conclusiveCount, interviewedTotal, coreTotal, coreMet, hintedStrongCount } = weightedReadiness;
  const score = readinessDisplay.showPercent ? readinessDisplay.candidatePercent : null;
  const scoreLabel = readinessDisplay.hasHiddenRisk ? 'Tỷ lệ đạt sau khi tính cả mục tiêu có dấu hiệu yếu'
    : readinessDisplay.hasConclusiveWeighted ? 'Tỷ lệ đạt có trọng số theo mục tiêu cốt lõi'
      : 'Tỷ lệ đạt trong các mục tiêu đã có kết luận';

  return (
    <div className={cn(styles.panel, styles.highlight, 'space-y-4 p-4 sm:p-5')}>
      <h3 className="flex items-center gap-2 text-sm font-semibold text-(--result-link)">
        <Target size={18} aria-hidden="true" /> Mức độ sẵn sàng
      </h3>
      {score !== null && (
        <div className="space-y-2">
          <p className="text-5xl leading-none font-bold tracking-tight tabular-nums">{score}%</p>
          <p className="text-sm text-(--result-highlight-text)">{scoreLabel}</p>
          <div aria-hidden="true" className="h-1.5 overflow-hidden rounded-full bg-(--result-highlight-border)">
            <div className="h-full rounded-full bg-(--result-fill)" style={{ width: `${score}%` }} />
          </div>
        </div>
      )}
      <div className="space-y-1">
        <p className="text-lg leading-snug font-semibold">{hiringSignal.label}</p>
        <p className="text-sm leading-relaxed text-(--result-highlight-text)">{hiringSignal.description}</p>
      </div>
      <dl className="grid grid-cols-2 gap-3 border-t border-(--result-highlight-border) pt-3 text-sm">
        <div>
          <dt className="text-(--result-highlight-text)">Mục tiêu đã hỏi</dt>
          <dd className="font-semibold tabular-nums">{interviewedTotal}/{plannedObjectives}</dd>
        </div>
        <div>
          <dt className="text-(--result-highlight-text)">Mục tiêu có kết luận</dt>
          <dd className="font-semibold tabular-nums">{conclusiveCount}</dd>
        </div>
      </dl>
      {(coreTotal > 0 || coverage?.total || hintedStrongCount > 0) ? (
        <details className="group border-t border-(--result-highlight-border) pt-2">
          <summary className="cursor-pointer rounded-sm text-sm font-medium text-(--result-link) focus-visible:outline-2">Chi tiết đánh giá</summary>
          <ul className="mt-2 space-y-1 text-sm leading-relaxed text-(--result-highlight-text)">
            {coreTotal > 0 && <li>Đạt {coreMet}/{coreTotal} mục tiêu cốt lõi đã có kết luận.</li>}
            {Boolean(coverage?.total) && coverage && <li>Đã kiểm tra {coverage.checked}/{coverage.total} tiêu chí bắt buộc, đạt {coverage.passed}.</li>}
            {hintedStrongCount > 0 && <li>{hintedStrongCount} mục tiêu đạt với gợi ý.</li>}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

function RecheckSummary({ criterion }: { criterion: NonNullable<EvidenceSession['report']['recheck_criterion']> }) {
  return (
    <div className={cn(styles.panel, styles.highlight, 'space-y-3 p-4 sm:p-5')}>
      <h3 className="flex items-center gap-2 text-sm font-semibold text-(--result-link)">
        <ClipboardCheck size={18} aria-hidden="true" /> Tiêu chí kiểm chứng
      </h3>
      <p className="text-base leading-relaxed font-medium wrap-anywhere">{criterion.at_target ?? criterion.description}</p>
      <p className={cn('inline-block rounded-full border px-2.5 py-1 text-xs font-semibold', skillStatuses[assessmentStatus(criterion.assessment)].tone)}>
        {assessmentLabels[criterion.assessment]}
      </p>
    </div>
  );
}

function SessionFeedback({ data }: { data: ResultData }) {
  const { coaching } = data;
  const strengths = uniqueFindings([...(coaching?.top_strengths ?? []), ...data.strengths]);
  const improvements = uniqueFindings([...(coaching?.priority_gaps ?? []), ...data.weaknesses]);
  if (!coaching?.overall_summary && !coaching?.introduction_feedback && !strengths.length && !improvements.length) return null;

  return (
    <div className={cn(styles.panel, 'space-y-4 p-4 sm:p-5')}>
      <div className="space-y-2">
        <h3 className="text-lg font-semibold tracking-tight">Nhận xét</h3>
        {coaching?.overall_summary && <MarkdownContent className={styles.markdown} content={coaching.overall_summary} />}
      </div>
      {strengths.length > 0 && (
        <div className="space-y-2 border-t pt-3">
          <h4 className="flex items-center gap-2 text-sm font-semibold text-(--result-positive)">
            <CircleCheck size={17} aria-hidden="true" /> Điểm làm tốt
          </h4>
          <FindingList items={strengths} preview={2} />
        </div>
      )}
      {improvements.length > 0 && (
        <div className="space-y-2 border-t pt-3">
          <h4 className="flex items-center gap-2 text-sm font-semibold text-(--result-caution)">
            <TriangleAlert size={17} aria-hidden="true" /> Cần cải thiện
          </h4>
          <FindingList items={improvements} preview={2} />
        </div>
      )}
      {coaching?.introduction_feedback && (
        <details className="border-t pt-3">
          <summary className="cursor-pointer rounded-sm text-sm font-medium text-(--result-link) focus-visible:outline-2">Nhận xét phần tự giới thiệu</summary>
          <MarkdownContent className={cn(styles.markdown, 'mt-2')} content={coaching.introduction_feedback} />
        </details>
      )}
    </div>
  );
}

export function ResultOverview({ data, report }: { data: ResultData; report: EvidenceSession['report'] }) {
  const reason = report.termination_reason;

  return (
    <section id="overview" aria-labelledby="result-overview-title" className={cn(styles.section, 'space-y-3')}>
      <h2 id="result-overview-title" className="text-xl font-bold tracking-tight sm:text-2xl">Tổng quan</h2>
      <div className="grid items-start gap-3 md:has-[>div+div]:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        {report.recheck_criterion ? <RecheckSummary criterion={report.recheck_criterion} /> : <ReadinessSummary data={data} />}
        <SessionFeedback data={data} />
      </div>
      {(reason === 'USER_STOP' || reason === 'TIME_BUDGET') && <p className="text-sm text-muted-foreground">{resultReasons[reason]}.</p>}
    </section>
  );
}
