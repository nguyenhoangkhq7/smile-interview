'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { pair } from '@/lib/interviewAxes';
import { ArrowLeft, CalendarDays } from 'lucide-react';
import { formatProfileDate } from '@/components/features/applications/applicationUi';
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
          {session.report.target_seniority && <span>Cấp mục tiêu · {session.report.target_seniority === 'UNKNOWN'
            ? 'Chưa xác định' : session.report.target_seniority}</span>}
        </div>
        {session.config.session_purpose === 'PRACTICE' && (
          <p className="text-sm text-muted-foreground">Lượt luyện tập · Không tính vào hồ sơ năng lực</p>
        )}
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

  if (session.pending_evaluations) {
    return <main className={cn(styles.container, 'space-y-5 py-10')}>
      <h1 className="text-2xl font-semibold">Đã kết thúc phỏng vấn</h1>
      <div role="status" className="space-y-2 rounded-xl border bg-muted/20 p-5">
        <p>Đã lưu {session.turns.length} câu trả lời. Còn {session.pending_evaluations} câu đang chờ chấm.</p>
        <p>Bạn có thể đóng trang này và xem kết quả trong lịch sử khi hệ thống chấm xong.</p>
      </div>
      <Link href="/history" className="inline-flex items-center gap-2 text-sm font-medium underline">
        <ArrowLeft size={16} aria-hidden="true" /> Về lịch sử phỏng vấn
      </Link>
    </main>;
  }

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
        {session.report.calibration_version === 'v1' && (
          <section className="space-y-2 rounded-xl border bg-card p-4 text-sm leading-relaxed" aria-label="Cách đọc kết quả">
            <h2 className="font-semibold">Cách đọc kết quả</h2>
            <p>Độ sâu L1–L4 mô tả cấp độ tư duy, từ giải thích đến thiết kế. Độ phức tạp D1–D3 (Cơ bản · Chuẩn thực tế · Nâng cao) phản ánh số quy tắc và ràng buộc tương tác trong tình huống.</p>
            <p className="text-muted-foreground">Để đạt mục tiêu, bạn cần trả lời độc lập ở đúng cả hai mức. Câu chẩn đoán giúp xác định phần đã làm được. Câu mở rộng kiểm tra khả năng vượt chuẩn.</p>
            {data.unchecked.length > 0 && <details>
              <summary className="cursor-pointer font-medium">Mục tiêu chưa kiểm tra ({data.unchecked.length})</summary>
              <ul className="mt-2 list-disc space-y-1 pl-5">{data.unchecked.map(o => (
                <li key={o.objective_id}>{[o.claim, pair(o.target_depth, o.target_difficulty)].filter(Boolean).join(' · ')}</li>
              ))}</ul>
            </details>}
          </section>
        )}
        {data.skills.length > 0 && <ResultSkills skills={data.skills} />}
        <ResultQuestions questions={data.questions} />
        <ResultStudy data={data} studyHref={studyHref} profileId={profileId} busy={busy} error={error} onRetry={retryInterview} />
      </div>
    </div>
  );
}
