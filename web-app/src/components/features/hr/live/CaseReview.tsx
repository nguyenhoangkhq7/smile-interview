'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { isAxiosError } from 'axios';
import { BookOpen, ClipboardList, GitCompareArrows, ListChecks, Radio, Sparkles, TriangleAlert } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { hrCases, type HrDetail } from '@/services/hrCases';
import { interviewError } from '@/services/evidenceInterview';
import { CaseSkillReview } from './CaseSkillReview';
import { CaseAiRuns } from './CaseAiRuns';
import { InterviewMarks } from './CaseScoring';
import { AnalysisBadge, initials, LoadingPanel, percent, RequestError } from './Present';
import review from './case-review.module.css';
import styles from '../hr-workspace.module.css';

type Mutation = () => Promise<HrDetail>;

function CaseOverview({ detail }: { detail: HrDetail }) {
  const { id, candidate, position, company, analysis, matchingScore } = detail.item;
  const { score } = detail;
  return <header className={review.overview}>
    <div className={review.profileMain}>
      <div className={review.identityRow}>
        <span className={review.avatar} aria-hidden="true">{initials(candidate)}</span>
        <div className={review.identityText}>
          <h2>{candidate}</h2>
          <p>{[position, company].filter(Boolean).join(' · ')}</p>
        </div>
        <AnalysisBadge analysis={analysis} />
      </div>
      <div className={review.profileActions}>
        <Button size="sm" render={<Link href={{ pathname: '/hr/reviews', query: { candidate: id, view: 'interview' } }} />} nativeButton={false}>
          <Radio aria-hidden="true" />Theo dõi phỏng vấn
        </Button>
        <Button size="sm" variant="outline" render={<Link href={{ pathname: '/hr/compare-criteria', query: { candidate: id } }} />} nativeButton={false}>
          <GitCompareArrows aria-hidden="true" />So sánh tiêu chí
        </Button>
        <Button size="sm" variant="ghost" render={<Link href={{ pathname: '/hr/scoring-guide', query: { candidate: id } }} />} nativeButton={false}>
          <BookOpen aria-hidden="true" />Cách tính điểm
        </Button>
      </div>
    </div>
    <div className={review.match} aria-label="Điểm phù hợp CV/JD">
      <span className={review.matchLabel}>Điểm phù hợp CV/JD</span>
      <strong className={review.matchScore}>{percent(matchingScore)}</strong>
      {score.degraded && <span className={review.quality}><TriangleAlert aria-hidden="true" />Cảnh báo chất lượng dữ liệu</span>}
    </div>
  </header>;
}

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
  return <div className={review.layout}>
    <CaseOverview detail={detail} />
    <Tabs defaultValue="ai" className={review.workspace}>
      <TabsList variant="line" aria-label="Chi tiết hồ sơ" className={review.workspaceTabs + ' h-auto! w-full'}>
        <TabsTrigger value="ai" className={review.workspaceTab}><Sparkles aria-hidden="true" />Kết quả AI</TabsTrigger>
        <TabsTrigger value="skills" className={review.workspaceTab}><ListChecks aria-hidden="true" />Duyệt kỹ năng</TabsTrigger>
        <TabsTrigger value="interview" className={review.workspaceTab}><ClipboardList aria-hidden="true" />Đánh giá phỏng vấn</TabsTrigger>
      </TabsList>
      <TabsContent value="ai" id="ket-qua-ai" keepMounted><CaseAiRuns profileId={id} /></TabsContent>
      <TabsContent value="skills" keepMounted>
        <CaseSkillReview detail={detail} busy={busy || analysis !== 'READY'} save={(skillId, finding) =>
          commit(() => hrCases.update(id, 'findings', { skillId, finding }), 'Đã lưu kết quả duyệt kỹ năng.')} />
      </TabsContent>
      <TabsContent value="interview" keepMounted>
        <InterviewMarks interview={detail.interview} />
      </TabsContent>
    </Tabs>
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
