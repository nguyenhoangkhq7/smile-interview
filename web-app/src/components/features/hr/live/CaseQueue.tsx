'use client';

import { useEffect, useId, useMemo, useState } from 'react';
import Link from 'next/link';
import { ChevronLeft, ChevronRight, FolderOpen, RefreshCw, Search } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { hrApiError, hrCases, type HrCaseItem } from '@/services/hrCases';
import { AnalysisBadge, initials, percent, RequestError, LoadingPanel, selectClass } from './Present';
import styles from '../hr-workspace.module.css';

const PAGE_SIZE = 25;
type AnalysisFilter = 'ALL' | 'READY' | 'IN_PROGRESS' | 'FAILED';

function matchesAnalysis(item: HrCaseItem, filter: AnalysisFilter): boolean {
  if (filter === 'ALL') return true;
  if (filter === 'READY') return item.analysis.status === 'READY';
  if (filter === 'FAILED') return item.analysis.status === 'FAILED';
  return item.analysis.status === 'WAITING' || item.analysis.status === 'PENDING' || item.analysis.status === 'RUNNING';
}

function CaseRow({ item, target }: { item: HrCaseItem; target: string }) {
  return (
    <li>
      <Link
        href={{ pathname: target, query: { candidate: item.id } }}
        className={styles.queueRow + ' grid grid-cols-[minmax(0,1fr)_auto_auto_auto] items-center gap-3 px-4 py-3'}
      >
        <span className="flex min-w-0 items-center gap-2.5">
          <span className={styles.identity} aria-hidden="true">
            {initials(item.candidate)}
          </span>
          <span className="min-w-0">
            <strong className="block truncate text-sm">{item.position}</strong>
            <span className={styles.muted + ' block truncate text-xs'}>
              {item.candidate}
              {item.company ? ' · ' + item.company : ''}
            </span>
          </span>
        </span>
        <span>
          <AnalysisBadge analysis={item.analysis} />
        </span>
        <span
          className="min-w-14 text-right font-mono text-sm font-semibold tabular-nums"
          aria-label={'Độ khớp AI ' + percent(item.matchingScore)}
        >
          {percent(item.matchingScore)}
        </span>
        <ChevronRight size={16} className={styles.muted} aria-hidden="true" />
      </Link>
    </li>
  );
}

export function CaseQueue({ target = '/hr/reviews' }: { target?: string }) {
  const [analysisFilter, setAnalysisFilter] = useState<AnalysisFilter>('ALL');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const [data, setData] = useState<{ items: HrCaseItem[]; total: number }>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const title = useId();

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let active = true;

    async function load(initial: boolean) {
      if (initial) setLoading(true);
      try {
        const res = await hrCases.list('ALL', page, controller.signal);
        if (!active || controller.signal.aborted) return;
        setData(res);
        setError('');
      } catch (err) {
        if (!active || controller.signal.aborted) return;
        // Preserve already-loaded table on transient background poll failures
        if (initial) setError(hrApiError(err, 'Không tải được danh sách hồ sơ.'));
      } finally {
        if (active && !controller.signal.aborted) {
          if (initial) setLoading(false);
          timer = setTimeout(() => {
            if (!document.hidden) void load(false);
            else timer = setTimeout(() => void load(false), 10_000);
          }, 10_000);
        }
      }
    }

    void load(true);
    return () => {
      active = false;
      controller.abort();
      clearTimeout(timer);
    };
  }, [page, revision]);

  const filtered = useMemo(() => {
    const items = data?.items ?? [];
    const q = search.trim().toLowerCase();
    return items.filter((item) => {
      if (!matchesAnalysis(item, analysisFilter)) return false;
      if (q) {
        const hay = `${item.position} ${item.candidate} ${item.company ?? ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [data, analysisFilter, search]);

  const total = data?.total ?? 0;

  return (
    <section className={styles.surface} aria-labelledby={title}>
      <div className={styles.toolbar + ' flex-wrap gap-2'}>
        <h2 id={title} className={styles.sectionTitle}>
          Danh sách hồ sơ phân tích AI
        </h2>

        <div className="flex flex-wrap items-center gap-2">
          <label className="flex h-9 min-w-52 items-center gap-2 rounded-lg border border-border bg-card px-2.5 focus-within:outline-2 focus-within:outline-offset-1 focus-within:outline-ring">
            <span className="sr-only">Tìm theo vị trí hoặc ứng viên</span>
            <Search
              size={14}
              aria-hidden="true"
              className="shrink-0 text-muted-foreground"
            />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Tìm vị trí, ứng viên…"
              className="w-full min-w-0 bg-transparent text-[13px] text-foreground placeholder:text-muted-foreground focus:outline-none"
            />
          </label>

          <label className={styles.field}>
            <span className="sr-only">Trạng thái phân tích AI</span>
            <select
              className={selectClass}
              value={analysisFilter}
              onChange={(event) => setAnalysisFilter(event.target.value as AnalysisFilter)}
            >
              <option value="ALL">Tất cả trạng thái AI</option>
              <option value="READY">Đã có kết quả AI</option>
              <option value="IN_PROGRESS">Đang phân tích / Chờ</option>
              <option value="FAILED">Phân tích lỗi</option>
            </select>
          </label>

          <Button
            type="button"
            variant="outline"
            size="icon-sm"
            aria-label="Làm mới danh sách"
            onClick={() => setRevision((n) => n + 1)}
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : undefined} />
          </Button>
        </div>
      </div>

      {loading && !data ? (
        <div className="p-3">
          <LoadingPanel>Đang tải hồ sơ…</LoadingPanel>
        </div>
      ) : error && !data ? (
        <div className="p-3">
          <RequestError title={error} retry={() => setRevision((n) => n + 1)} />
        </div>
      ) : (
        <div>
          {filtered.length > 0 ? (
            <>
              <div
                className={
                  styles.queueHead +
                  ' grid grid-cols-[minmax(0,1fr)_auto_auto_auto] items-center gap-3 px-4 py-2 text-xs font-semibold'
                }
                aria-hidden="true"
              >
                <span>Vị trí & Hồ sơ</span>
                <span>Phân tích CV/JD</span>
                <span className="min-w-14 text-right">Độ khớp</span>
                <span className="w-4" />
              </div>
              <ul className="divide-y">
                {filtered.map((item) => (
                  <CaseRow key={item.id} item={item} target={target} />
                ))}
              </ul>
            </>
          ) : (
            <div className={styles.empty}>
              <FolderOpen size={23} aria-hidden="true" className="mx-auto mb-2" />
              {total === 0 ? 'Chưa có hồ sơ hoạt động nào để hiệu chỉnh.' : 'Không có hồ sơ phù hợp với bộ lọc hiện tại.'}
            </div>
          )}

          {total > 0 && (
            <div className={styles.queueFooter + ' flex flex-wrap items-center justify-between gap-2'}>
              <span>
                Hiển thị {filtered.length} / {total} hồ sơ
              </span>
              {(page > 0 || (page + 1) * PAGE_SIZE < total) && (
                <div className="flex items-center gap-2">
                  <Button
                    variant="outline"
                    size="icon-sm"
                    aria-label="Trang trước"
                    disabled={page === 0}
                    onClick={() => setPage((p) => p - 1)}
                  >
                    <ChevronLeft />
                  </Button>
                  <span>Trang {page + 1}</span>
                  <Button
                    variant="outline"
                    size="icon-sm"
                    aria-label="Trang sau"
                    disabled={(page + 1) * PAGE_SIZE >= total}
                    onClick={() => setPage((p) => p + 1)}
                  >
                    <ChevronRight />
                  </Button>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
