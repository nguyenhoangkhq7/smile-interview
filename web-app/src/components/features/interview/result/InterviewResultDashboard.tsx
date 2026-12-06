'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ArrowLeft, CalendarDays, Download, Printer } from 'lucide-react';
import { formatProfileDate } from '@/components/features/applications/applicationUi';
import { Button } from '@/components/ui/button';
import { exportEvidenceSessionMarkdown } from '@/lib/exportUtils';
import { finishedRecheckHref } from '@/lib/studyRecheck';
import { cn } from '@/lib/utils';
import { applicationProfiles } from '@/services/applicationProfiles';
import { interviewError, type EvidenceSession } from '@/services/evidenceInterview';
import type { SessionHistoryItem } from '@/services/historyService';
import { InterviewSubmissionStatus } from '../InterviewSubmissionStatus';
import { ResultSkills, ResultStudy } from './ResultBreakdown';
import { ResultNavigation } from './ResultNavigation';
import { ResultOverview } from './ResultOverview';
import { ResultQuestions } from './ResultQuestions';
import { buildResult } from './resultData';
import styles from './interview-result.module.css';

function ResultHeader({ session, metadata, data }: {
  session: EvidenceSession;
  metadata: SessionHistoryItem | null;
  data: ReturnType<typeof buildResult>;
}) {
  const profileId = metadata?.applicationProfileId;
  const returnHref = finishedRecheckHref(session, profileId);
  const backHref = returnHref ?? (profileId ? `/applications/${encodeURIComponent(profileId)}#competency` : '/history');
  const title = metadata?.applicationProfileTitle || metadata?.roleTitle;

  return (
    <header className={cn(styles.container, 'space-y-4 pt-6 pb-5 sm:pt-8 sm:pb-7')}>
      <Link href={backHref} className="inline-flex min-h-8 items-center gap-2 rounded-sm text-sm font-medium text-muted-foreground underline-offset-4 hover:text-foreground hover:underline focus-visible:outline-2">
        <ArrowLeft size={16} aria-hidden="true" />
        {returnHref ? 'Về checklist' : profileId ? 'Về hồ sơ ứng tuyển' : 'Về lịch sử phỏng vấn'}
      </Link>
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
        <div className="min-w-0 space-y-2">
          <h1 className="text-[1.875rem] leading-tight font-bold tracking-tight sm:text-4xl">Kết quả phỏng vấn</h1>
          {title && <p className="text-base font-semibold wrap-anywhere sm:text-lg">{title}</p>}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-sm text-muted-foreground">
            {metadata?.attemptNumber && <span>Lượt {metadata.attemptNumber}</span>}
            {metadata?.date && (
              <span className="inline-flex items-center gap-1.5">
                <CalendarDays size={15} aria-hidden="true" /> {formatProfileDate(metadata.date, true)}
              </span>
            )}
            <span>{data.questions.length} câu trả lời</span>
          </div>
          {session.config.session_purpose === 'PRACTICE' && (
            <p className="text-sm text-muted-foreground">Lượt luyện tập · Không tính vào hồ sơ năng lực</p>
          )}
        </div>
        <div className="flex flex-wrap gap-2 print:hidden">
          <Button type="button" variant="outline" className="h-10 bg-card px-3"
            onClick={() => exportEvidenceSessionMarkdown(session, data, title || 'Phỏng vấn')}>
            <Download size={16} aria-hidden="true" /> Tải tài liệu ôn tập
          </Button>
          <Button type="button" variant="outline" size="icon" className="size-10 bg-card"
            onClick={() => window.print()} title="In kết quả" aria-label="In kết quả">
            <Printer size={16} aria-hidden="true" />
          </Button>
        </div>
      </div>
    </header>
  );
}

export function InterviewResultDashboard({ session, metadata, hasNavbar = false }: {
  session: EvidenceSession;
  metadata: SessionHistoryItem | null;
  hasNavbar?: boolean;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const data = buildResult(session);
  const profileId = metadata?.applicationProfileId;
  const studyHref = profileId ? `/practice/${encodeURIComponent(profileId)}` : '/practice';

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
    <div className={styles.result}>
      <ResultHeader session={session} metadata={metadata} data={data} />
      <ResultNavigation hasNavbar={hasNavbar} showSkills={data.skills.length > 0} />
      <div className={cn(styles.container, 'space-y-8 pt-5 pb-12 sm:space-y-10 sm:pt-7 sm:pb-16')}>
        {session.submission?.status === 'UNASSESSED' && <InterviewSubmissionStatus submission={session.submission} />}
        <ResultOverview data={data} report={session.report} />
        {data.skills.length > 0 && <ResultSkills skills={data.skills} />}
        <ResultQuestions questions={data.questions} />
        <ResultStudy data={data} studyHref={studyHref} profileId={profileId} busy={busy} error={error} onRetry={retryInterview} />
      </div>
    </div>
  );
}
