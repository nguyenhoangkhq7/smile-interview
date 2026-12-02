'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { isAxiosError } from 'axios';
import { BookOpen, GitCompareArrows, Radio } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { hrCases, type HrDetail } from '@/services/hrCases';
import { interviewError } from '@/services/evidenceInterview';
import { CaseSkillReview } from './CaseSkillReview';
import { CaseDecision } from './CaseDecision';
import { InterviewMarks, MatchingScore } from './CaseScoring';
import { AnalysisBadge, initials, LoadingPanel, RequestError } from './Present';
import styles from '../hr-workspace.module.css';

type Mutation = () => Promise<HrDetail>;

function ReviewBody({ initial }: { initial: HrDetail }) {
  const [detail, setDetail] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; message: string }>();
  const [unavailable, setUnavailable] = useState(false);
  const id = detail.item.id;
  const analysis = detail.item.analysis.status;
  useEffect(() => {
    if (analysis === 'READY' || unavailable || busy) return;
    const request = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const next = await hrCases.detail(id, request.signal);
        if (!request.signal.aborted) setDetail(next);
      } catch (error) {
        if (!request.signal.aborted && isAxiosError(error) && error.response?.status === 404) {
          setUnavailable(true);
          return;
        }
      }
      if (!request.signal.aborted) timer = setTimeout(refresh, 4_000);
    }
    timer = setTimeout(refresh, 4_000);
    return () => { request.abort(); clearTimeout(timer); };
  }, [id, analysis, busy, unavailable]);

  async function commit(mutation: Mutation, success: string) {
    setBusy(true);
    setStatus(undefined);
    try { setDetail(await mutation()); setStatus({ ok: true, message: success }); }
    catch (error) { setStatus({ ok: false, message: interviewError(error) }); }
    finally { setBusy(false); }
  }

  if (unavailable) return <p role="alert" className={styles.message}>Hồ sơ không còn trong hàng đợi HR.</p>;
  return <div className="space-y-4">
    <header className={styles.profile + ' space-y-3'}>
      <div className="flex flex-wrap items-center gap-3">
        <span className={styles.identity + ' size-11! text-sm!'} aria-hidden="true">{initials(detail.item.candidate)}</span>
        <div className="min-w-0">
          <h2 className="text-xl font-semibold tracking-tight break-words">{detail.item.candidate}</h2>
          <p className={styles.muted + ' text-sm break-words'}>{detail.item.position}{detail.item.company && ' · ' + detail.item.company}</p>
        </div>
        <span className="sm:ml-auto"><AnalysisBadge analysis={detail.item.analysis} /></span>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button render={<Link href={{ pathname: '/hr/reviews', query: { candidate: id, view: 'interview' } }} />} nativeButton={false}>
          <Radio aria-hidden="true" />Theo dõi phỏng vấn
        </Button>
        <Button variant="outline" render={<Link href={{ pathname: '/hr/compare-criteria', query: { candidate: id } }} />} nativeButton={false}>
          <GitCompareArrows aria-hidden="true" />So sánh tiêu chí
        </Button>
        <Button variant="outline" render={<Link href={{ pathname: '/hr/scoring-guide', query: { candidate: id } }} />} nativeButton={false}>
          <BookOpen aria-hidden="true" />Xem cách tính điểm
        </Button>
      </div>
    </header>
    <div className={styles.reviewGrid}>
      <div className="min-w-0 space-y-4">
        <MatchingScore detail={detail} />
        <CaseSkillReview detail={detail} busy={busy || analysis !== 'READY'} save={(skillId, finding) =>
          commit(() => hrCases.update(id, 'findings', { skillId, finding }), 'Đã lưu kết quả duyệt kỹ năng.')} />
        <InterviewMarks interview={detail.interview} />
      </div>
      <CaseDecision detail={detail} busy={busy}
        assign={reviewerId => commit(() => hrCases.update(id, 'assignment', { reviewerId }), 'Đã lưu phân công.')}
        decide={(decision, reason) => commit(() => hrCases.update(id, 'decision', { decision, reason }), 'Đã lưu quyết định.')} />
    </div>
    <div className="sticky bottom-0 z-10" aria-live="polite">
      {status && <p role={status.ok ? 'status' : 'alert'} className={styles.message}>{status.message}</p>}
    </div>
  </div>;
}

export function CaseReview({ id }: { id: string }) {
  const load = useCallback((signal: AbortSignal) => hrCases.detail(id, signal), [id]);
  const request = usePracticeRequest(load);
  if (request.state.status === 'loading') return <LoadingPanel>Đang tải hồ sơ…</LoadingPanel>;
  if (request.state.status === 'error') return <RequestError title={request.state.message} retry={request.retry} />;
  return <ReviewBody key={id} initial={request.state.data} />;
}
