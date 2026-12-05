'use client';

import { useCallback, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { hrAiRuns, type AiRun, type AiRunKind } from '@/services/hrAiRuns';
import {
  AiQuestionResults,
  AiSkillExtractionResults,
  AiSkillGapResults,
  type OpenDocFn,
} from './AiRunResults';
import { LoadingPanel, RequestError, selectClass } from './Present';
import review from './case-review.module.css';

export type AiStageViewMode = 'extraction' | 'gap' | 'questions';

const statuses: Record<string, string> = {
  PENDING: 'Đang chờ',
  RUNNING: 'Đang phân tích',
  SUCCEEDED: 'Đã hoàn tất',
  FAILED: 'Gặp lỗi',
  IN_PROGRESS: 'Đang phỏng vấn',
  COMPLETED: 'Đã hoàn tất',
  STOPPED_EARLY: 'Đã dừng sớm',
  CANCELLED: 'Đã hủy',
};
const dateTime = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short' });

function runLabel(run: AiRun) {
  return [
    run.attemptNumber == null ? 'Lượt ' + run.id.slice(0, 8) : 'Phiên ' + run.attemptNumber,
    run.startedAt && dateTime.format(new Date(run.startedAt)),
    statuses[run.status] ?? run.status,
  ].filter(Boolean).join(' · ');
}

function RunResult({
  profileId,
  mode,
  run,
  onOpenDoc,
}: {
  profileId: string;
  mode: AiStageViewMode;
  run: AiRun;
  onOpenDoc?: OpenDocFn;
}) {
  const kind: AiRunKind = mode === 'questions' ? 'INTERVIEW' : 'ANALYSIS';
  const load = useCallback(
    (signal: AbortSignal) => hrAiRuns.result(profileId, run.id, kind, signal),
    [profileId, run.id, kind],
  );
  const { state, retry } = usePracticeRequest(load);
  if (state.status === 'loading') return <LoadingPanel>Đang tải kết quả AI…</LoadingPanel>;
  if (state.status === 'error') return <RequestError title={state.message} retry={retry} />;
  return (
    <div className={review.runResult}>
      {mode === 'extraction' && state.data.analysis && (
        <AiSkillExtractionResults analysis={state.data.analysis} onOpenDoc={onOpenDoc} />
      )}
      {mode === 'gap' && state.data.analysis && (
        <AiSkillGapResults analysis={state.data.analysis} onOpenDoc={onOpenDoc} />
      )}
      {mode === 'questions' && state.data.questions && (
        <AiQuestionResults questions={state.data.questions} />
      )}
    </div>
  );
}

function RunPicker({
  profileId,
  mode,
  page,
  changePage,
  onOpenDoc,
}: {
  profileId: string;
  mode: AiStageViewMode;
  page: number;
  changePage: (page: number) => void;
  onOpenDoc?: OpenDocFn;
}) {
  const kind: AiRunKind = mode === 'questions' ? 'INTERVIEW' : 'ANALYSIS';
  const [selected, setSelected] = useState('');
  const load = useCallback(
    (signal: AbortSignal) => hrAiRuns.list(profileId, kind, page, signal),
    [profileId, kind, page],
  );
  const { state, retry } = usePracticeRequest(load);
  if (state.status === 'loading') return <LoadingPanel>Đang tải lịch sử AI…</LoadingPanel>;
  if (state.status === 'error') return <RequestError title={state.message} retry={retry} />;
  const run = state.data.items.find((item) => item.id === selected) ?? state.data.items[0];
  return (
    <div className={review.runResult}>
      <div className={review.runToolbar}>
        {state.data.items.length > 0 ? (
          <label className={review.runField}>
            <span className="shrink-0 text-xs font-medium text-muted-foreground">
              {kind === 'ANALYSIS' ? 'Lượt phân tích:' : 'Phiên phỏng vấn:'}
            </span>
            <select
              className={selectClass + ' h-8! min-h-8! py-1! text-xs!'}
              value={run?.id ?? ''}
              onChange={(event) => setSelected(event.target.value)}
            >
              {state.data.items.map((item) => (
                <option key={item.id} value={item.id}>
                  {runLabel(item)}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <p className={review.empty + ' py-0!'}>Chưa có lượt nào cho mục này.</p>
        )}
        {run?.finishedAt && (
          <span className="text-[11px] text-muted-foreground">
            Hoàn tất <time dateTime={run.finishedAt}>{dateTime.format(new Date(run.finishedAt))}</time>
          </span>
        )}
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-8 gap-1.5 text-xs"
          aria-label="Làm mới lịch sử AI"
          onClick={retry}
        >
          <RefreshCw size={13} aria-hidden="true" />
          <span>Làm mới</span>
        </Button>
      </div>
      {(page > 0 || state.data.hasMore) && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Button type="button" variant="outline" size="sm" disabled={page === 0} onClick={() => changePage(page - 1)}>
            Trang trước
          </Button>
          <span>Trang {page + 1}</span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={!state.data.hasMore}
            onClick={() => changePage(page + 1)}
          >
            Trang sau
          </Button>
        </div>
      )}
      {run && <RunResult key={run.id} profileId={profileId} mode={mode} run={run} onOpenDoc={onOpenDoc} />}
    </div>
  );
}

export function CaseAiStagePanel({
  profileId,
  mode,
  onOpenDoc,
}: {
  profileId: string;
  mode: AiStageViewMode;
  onOpenDoc?: OpenDocFn;
}) {
  const [page, setPage] = useState(0);
  return (
    <RunPicker
      key={`${mode}:${page}`}
      profileId={profileId}
      mode={mode}
      page={page}
      changePage={setPage}
      onOpenDoc={onOpenDoc}
    />
  );
}
