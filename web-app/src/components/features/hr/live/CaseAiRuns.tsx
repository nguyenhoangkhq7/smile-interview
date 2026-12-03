'use client';

import { useCallback, useState } from 'react';
import { FileSearch, MessageSquareText, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { hrAiRuns, type AiRun, type AiRunKind } from '@/services/hrAiRuns';
import { AiAnalysisResults, AiQuestionResults } from './AiRunResults';
import { LoadingPanel, RequestError, selectClass } from './Present';
import review from './case-review.module.css';

const statuses: Record<string, string> = {
  PENDING: 'Đang chờ', RUNNING: 'Đang phân tích', SUCCEEDED: 'Đã hoàn tất', FAILED: 'Gặp lỗi',
  IN_PROGRESS: 'Đang phỏng vấn', COMPLETED: 'Đã hoàn tất', STOPPED_EARLY: 'Đã dừng sớm', CANCELLED: 'Đã hủy',
};
const dateTime = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short' });

function runLabel(run: AiRun) {
  return [
    run.attemptNumber == null ? 'Lượt ' + run.id.slice(0, 8) : 'Phiên ' + run.attemptNumber,
    run.startedAt && dateTime.format(new Date(run.startedAt)),
    statuses[run.status] ?? run.status,
  ].filter(Boolean).join(' · ');
}

function RunResult({ profileId, kind, run }: { profileId: string; kind: AiRunKind; run: AiRun }) {
  const load = useCallback((signal: AbortSignal) => hrAiRuns.result(profileId, run.id, kind, signal), [profileId, run.id, kind]);
  const { state, retry } = usePracticeRequest(load);
  if (state.status === 'loading') return <LoadingPanel>Đang tải kết quả AI…</LoadingPanel>;
  if (state.status === 'error') return <RequestError title={state.message} retry={retry} />;
  return <div className={review.runResult}>
    {run.finishedAt && <p className={review.finished}>Kết thúc <time dateTime={run.finishedAt}>{dateTime.format(new Date(run.finishedAt))}</time></p>}
    {state.data.analysis && <AiAnalysisResults analysis={state.data.analysis} />}
    {state.data.questions && <AiQuestionResults questions={state.data.questions} />}
  </div>;
}

function RunPicker({ profileId, kind, page, changePage }: {
  profileId: string; kind: AiRunKind; page: number; changePage: (page: number) => void;
}) {
  const [selected, setSelected] = useState('');
  const load = useCallback((signal: AbortSignal) => hrAiRuns.list(profileId, kind, page, signal), [profileId, kind, page]);
  const { state, retry } = usePracticeRequest(load);
  if (state.status === 'loading') return <LoadingPanel>Đang tải lịch sử AI…</LoadingPanel>;
  if (state.status === 'error') return <RequestError title={state.message} retry={retry} />;
  const run = state.data.items.find(item => item.id === selected) ?? state.data.items[0];
  return <div className={review.runResult}>
    <div className={review.runToolbar}>
      {state.data.items.length > 0 ? <label className={review.runField}>
        {kind === 'ANALYSIS' ? 'Lượt phân tích' : 'Phiên phỏng vấn'}
        <select className={selectClass} value={run?.id ?? ''} onChange={event => setSelected(event.target.value)}>
          {state.data.items.map(item => <option key={item.id} value={item.id}>{runLabel(item)}</option>)}
        </select>
      </label> : <p className={review.empty}>Chưa có lượt nào trên trang này.</p>}
      <Button type="button" variant="outline" className={review.refresh} aria-label="Làm mới lịch sử AI" onClick={retry}>
        <RefreshCw size={16} aria-hidden="true" /><span>Làm mới</span>
      </Button>
    </div>
    {(page > 0 || state.data.hasMore) && <div className="flex flex-wrap items-center gap-2">
      <Button type="button" variant="outline" size="sm" disabled={page === 0} onClick={() => changePage(page - 1)}>Trang trước</Button>
      <span>Trang {page + 1}</span>
      <Button type="button" variant="outline" size="sm" disabled={!state.data.hasMore} onClick={() => changePage(page + 1)}>Trang sau</Button>
    </div>}
    {run && <RunResult key={run.id} profileId={profileId} kind={kind} run={run} />}
  </div>;
}

function RunHistory({ profileId, kind }: { profileId: string; kind: AiRunKind }) {
  const [page, setPage] = useState(0);
  return <RunPicker key={page} profileId={profileId} kind={kind} page={page} changePage={setPage} />;
}

export function CaseAiRuns({ profileId }: { profileId: string }) {
  return <Tabs defaultValue="analysis" className={review.aiRuns}>
    <TabsList aria-label="Loại kết quả AI" className={review.aiTabs + ' h-auto!'}>
      <TabsTrigger value="analysis"><FileSearch aria-hidden="true" />Phân tích CV/JD</TabsTrigger>
      <TabsTrigger value="questions"><MessageSquareText aria-hidden="true" />Tạo câu hỏi</TabsTrigger>
    </TabsList>
    <TabsContent value="analysis"><RunHistory profileId={profileId} kind="ANALYSIS" /></TabsContent>
    <TabsContent value="questions"><RunHistory profileId={profileId} kind="INTERVIEW" /></TabsContent>
  </Tabs>;
}
