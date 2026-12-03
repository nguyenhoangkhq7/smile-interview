'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ArrowLeft, CalendarDays, CheckCircle2, Download } from 'lucide-react';
import { formatProfileDate } from '@/components/features/applications/applicationUi';
import { Button } from '@/components/ui/button';
import { exportEvidenceSessionMarkdown } from '@/lib/exportUtils';
import { cn } from '@/lib/utils';
import { finishedRecheckHref } from '@/lib/studyRecheck';
import { applicationProfiles } from '@/services/applicationProfiles';
import { interviewError, type EvidenceSession } from '@/services/evidenceInterview';
import type { SessionHistoryItem } from '@/services/historyService';
import { ResultCoachingSummary, ResultFeedback, ResultModeBreakdown, ResultQuestions, ResultSkills, ResultStudy, resultPanel } from './ResultBreakdown';
import { assessmentLabels, buildResult, resultReasons } from './resultData';
import { ResultNavigation } from './ResultNavigation';
import { InterviewSubmissionStatus } from '../InterviewSubmissionStatus';

function SkillSummaryCard({ data, reason }: { data: ReturnType<typeof buildResult>; reason: string | null }) {
  const totalSkills = data.skills.length;
  const { weightedReadiness: wr, hiringSignal } = data;
  const { allConclusive, hasHiddenRisk, isLowCoverage, hasConclusiveWeighted, showPercent,
    candidatePercent: displayPercent } = data.readinessDisplay;
  const ringPercent = displayPercent !== null
    ? displayPercent
    : totalSkills > 0 ? Math.round((data.strongSkillCount / totalSkills) * 100) : 0;
  const ringColor = hasHiddenRisk || isLowCoverage || hiringSignal.key === 'BORDERLINE'
    ? 'light-dark(#d97706, #e7bc72)'
    : hiringSignal.key === 'NEEDS_PREP'
      ? 'light-dark(#ea580c, var(--brand-orange))'
      : hiringSignal.key === 'INCOMPLETE'
        ? 'light-dark(#64748b, var(--muted-foreground))'
        : 'light-dark(#059669, var(--brand-green))';

  return (
    <div className="flex flex-col justify-between gap-4 rounded-xl border border-slate-200/70 dark:border-border/70 bg-slate-50/70 p-4 dark:bg-secondary">
      <div className="flex items-center gap-4">
        <div className="grid size-24 shrink-0 place-items-center rounded-full"
          style={{ background: `conic-gradient(${ringColor} ${ringPercent}%, light-dark(#e2e8f0, var(--border)) 0)` }}>
          <div className="grid size-19 place-items-center rounded-full bg-white dark:bg-card text-center">
            {showPercent ? (
              <span className="text-xl font-extrabold tabular-nums text-slate-900 dark:text-foreground">
                {displayPercent === null ? '—' : `${displayPercent}%`}
              </span>
            ) : (
              <span className="text-xl font-extrabold tabular-nums text-slate-900 dark:text-foreground">{wr.conclusiveCount ? `${data.strongSkillCount}/${totalSkills}` : '—'}</span>
            )}
          </div>
        </div>
        <div className="min-w-0 space-y-1.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className={cn('rounded-full border px-2.5 py-0.5 text-[11px] font-bold', hiringSignal.tone)}>
              {hiringSignal.label}
            </span>
          </div>
          <p className="text-sm font-bold text-slate-900 dark:text-foreground">
            {!wr.conclusiveCount ? 'Chưa đủ bằng chứng để tính mức sẵn sàng' : hasHiddenRisk
              ? 'Mức độ sẵn sàng bảo thủ (tính cả mục tiêu có dấu hiệu yếu)'
              : hasConclusiveWeighted
                ? (wr.inconclusiveCount > 0
                  ? 'Tỷ lệ đạt phiên này (phần đã kết luận)'
                  : 'Mức độ sẵn sàng phiên này (trọng số Core)')
                : allConclusive ? 'Tỷ lệ nội dung đạt yêu cầu' : 'Kỹ năng đạt yêu cầu'}
          </p>
          <p className="text-xs leading-relaxed text-slate-600 dark:text-muted-foreground">{hiringSignal.description}</p>
          <p className="text-xs">Đã hỏi {wr.interviewedTotal}/{data.plannedObjectives} mục tiêu · Đủ bằng chứng kết luận {wr.conclusiveCount}</p>
          {wr.coreTotal > 0 && (
            <p className="text-xs font-medium text-slate-700 dark:text-muted-foreground">
              Kỹ năng cốt lõi đạt: <strong className="text-foreground">{wr.coreMet}/{wr.coreTotal}</strong>
              {wr.inconclusiveCount > 0 && (
                <span>
                  {' '}· {wr.inconclusiveCount} nội dung chưa đủ lượt kết luận
                  {wr.inconclusiveWithRiskCount > 0 ? ` (${wr.inconclusiveWithRiskCount} có dấu hiệu yếu)` : ''}
                </span>
              )}
            </p>
          )}
          {wr.hintedStrongCount > 0 && (
            <p className="text-xs text-teal-800 dark:text-teal-300">
              Lưu ý: {wr.hintedStrongCount} mục tiêu đạt sau khi dùng gợi ý — nên luyện lại độc lập.
            </p>
          )}
          {data.coverage && <p className="text-xs text-slate-700 dark:text-muted-foreground">
            Độ phủ phiên: đã kiểm tra {data.coverage.checked}/{data.coverage.total} tiêu chí bắt buộc
            {data.coverage.checked > 0 && ` · Đạt ${data.coverage.passed}/${data.coverage.checked}`}
          </p>}
          <div className="flex flex-wrap gap-1.5 text-xs">
            <span className="rounded-full bg-emerald-100/80 px-2.5 py-0.5 font-semibold text-emerald-900 dark:bg-brand-green-light dark:text-brand-green">
              Đạt: {data.strongSkillCount}
            </span>
            {data.weakSkillCount > 0 && (
              <span className="rounded-full bg-orange-100/80 px-2.5 py-0.5 font-semibold text-orange-900 dark:bg-accent dark:text-accent-foreground">
                Cần cải thiện: {data.weakSkillCount}
              </span>
            )}
            {data.partialSkillCount > 0 && (
              <span className="rounded-full bg-amber-100/80 px-2.5 py-0.5 font-semibold text-amber-900 dark:bg-amber-300/12 dark:text-amber-200">
                Chưa đủ cơ sở: {data.partialSkillCount}
              </span>
            )}
          </div>
        </div>
      </div>
      <p className="flex items-center gap-1.5 border-t border-slate-200/70 dark:border-border/70 pt-2.5 text-xs text-slate-600 dark:text-muted-foreground">
        <CheckCircle2 size={14} className="shrink-0 text-slate-500 dark:text-muted-foreground" />
        <span>{reason ? resultReasons[reason] ?? 'Lượt phỏng vấn đã kết thúc.' : 'Lượt phỏng vấn đã kết thúc.'}</span>
      </p>
    </div>
  );
}

export function InterviewResultDashboard({
  session,
  metadata,
  hasNavbar = false,
}: {
  session: EvidenceSession;
  metadata: SessionHistoryItem | null;
  hasNavbar?: boolean;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const data = buildResult(session);
  const profileId = metadata?.applicationProfileId;
  const encodedProfile = profileId && encodeURIComponent(profileId);
  const studyHref = encodedProfile ? `/practice/${encodedProfile}` : '/practice';
  const backHref = encodedProfile ? `/applications/${encodedProfile}#competency` : '/history';
  const returnHref = finishedRecheckHref(session, profileId);

  async function retryInterview() {
    if (!profileId || busy) return;
    setBusy(true);
    setError('');
    try {
      const attempt = await applicationProfiles.newAttempt(profileId);
      router.push(`/interview/session/${encodeURIComponent(attempt.id)}`);
    } catch (cause) {
      setError(interviewError(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-w-0 bg-[#f4f7fc] dark:bg-background text-slate-900 dark:text-foreground">
      <ResultNavigation studyHref={studyHref} hasNavbar={hasNavbar} />
      <div className="mx-auto max-w-5xl space-y-6 px-4 pt-5 pb-12 sm:px-6">
        <div className="space-y-1.5">
          <Link href={backHref} className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#a02707] dark:text-orange-300 hover:underline">
            <ArrowLeft size={15} aria-hidden="true" /> {profileId ? 'Về hồ sơ ứng tuyển' : 'Quay lại lịch sử'}
          </Link>
          {returnHref && <Link className="block font-medium text-brand-green" href={returnHref}>Về checklist</Link>}
          <div className="flex flex-wrap items-start justify-between gap-3">
            <h1 className="text-2xl font-extrabold tracking-tight wrap-anywhere sm:text-3xl">
              {metadata?.applicationProfileTitle || metadata?.roleTitle || 'Kết quả phỏng vấn'}
            </h1>
            {session.turns.length > 0 && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="shrink-0"
                onClick={() => exportEvidenceSessionMarkdown(
                  session,
                  data,
                  metadata?.applicationProfileTitle || metadata?.roleTitle || 'Phỏng vấn',
                )}
              >
                <Download size={14} aria-hidden="true" />
                Tải tài liệu ôn tập (.md)
              </Button>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600 dark:text-muted-foreground">
            {metadata?.attemptNumber && <span className="font-semibold text-slate-800 dark:text-foreground">Lượt {metadata.attemptNumber}</span>}
            {metadata?.date && (
              <span className="inline-flex items-center gap-1">
                <CalendarDays size={13} /> {formatProfileDate(metadata.date, true)}
              </span>
            )}
            <span>{session.turns.length} câu đã trả lời</span>
            <span>{data.skills.length} kỹ năng</span>
            {session.config.session_purpose === 'PRACTICE' && (
              <span className="rounded-full bg-brand-green/10 px-2 py-0.5 font-semibold text-brand-green">
                Chế độ Luyện tập (không ảnh hưởng hồ sơ năng lực chính thức)
              </span>
            )}
          </div>
        </div>

        {session.submission?.status === 'UNASSESSED' && <InterviewSubmissionStatus submission={session.submission} />}
        <section id="overview" className={cn(resultPanel, 'scroll-mt-(--result-scroll-mt,5rem) space-y-4')}>
          <div className={cn('grid gap-4', data.coaching?.overall_summary && 'lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.35fr)]')}>
            {session.report.recheck_criterion ? <div className="rounded-xl border p-4">
              <h2 className="text-sm font-semibold">Tiêu chí kiểm chứng</h2>
              <p className="my-2 text-lg">{session.report.recheck_criterion.description}</p>
              <p className="font-semibold">{assessmentLabels[session.report.recheck_criterion.assessment]}</p>
            </div> : <SkillSummaryCard data={data} reason={session.report.termination_reason} />}
            {data.coaching?.overall_summary && (
              <ResultCoachingSummary
                summary={data.coaching.overall_summary}
                introFeedback={data.coaching.introduction_feedback}
              />
            )}
          </div>
          <ResultModeBreakdown modes={data.modeBreakdown} />
          <ResultFeedback data={data} />
        </section>

        <ResultSkills skills={data.skills} />
        <ResultQuestions questions={data.questions} />
        <ResultStudy
          data={data}
          studyHref={studyHref}
          profileId={profileId}
          busy={busy}
          error={error}
          onRetry={() => void retryInterview()}
        />
      </div>
    </div>
  );
}
