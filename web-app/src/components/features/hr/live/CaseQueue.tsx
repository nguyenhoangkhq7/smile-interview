'use client';

import { useCallback, useId, useState } from 'react';
import Link from 'next/link';
import { ChevronLeft, ChevronRight, FolderOpen } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { hrCases, type HrCaseItem, type QueueFilter } from '@/services/hrCases';
import { AnalysisBadge, initials, decisionLabels, percent, RequestError, LoadingPanel, selectClass } from './Present';
import styles from '../hr-workspace.module.css';

const PAGE_SIZE = 25;

function CaseRow({ item, target }: { item: HrCaseItem; target: string }) {
  return <li>
    <Link href={{ pathname: target, query: { candidate: item.id } }} className={styles.queueGrid + ' ' + styles.queueRow}>
      <span className={styles.queueName + ' flex min-w-0 items-center gap-2.5'}>
        <span className={styles.identity} aria-hidden="true">{initials(item.candidate)}</span>
        <span className="min-w-0">
          <strong className="block text-sm">{item.candidate}</strong>
          <span className={styles.muted + ' block break-words'}>{item.position}{item.company && ' · ' + item.company}</span>
        </span>
      </span>
      <span className={styles.queueStatus}>
        <AnalysisBadge analysis={item.analysis} />
      </span>
      <span className={styles.queueOwner}>
        <span className="break-words font-medium">{item.assignee?.name ?? 'Chưa phân công'}</span>
        <span className={styles.muted}>{item.decision ? decisionLabels[item.decision] : 'Chờ quyết định'}</span>
      </span>
      <span className={styles.queueScore} aria-label={'Độ khớp ' + percent(item.matchingScore)}>{percent(item.matchingScore)}</span>
      <ChevronRight size={16} className={styles.queueArrow} aria-hidden="true" />
    </Link>
  </li>;
}

function QueuePage({ filter, page, onPage, target }: { filter: QueueFilter; page: number; onPage: (page: number) => void; target: string }) {
  const load = useCallback((signal: AbortSignal) => hrCases.list(filter, page, signal), [filter, page]);
  const request = usePracticeRequest(load, 10_000);
  if (request.state.status === 'loading') return <div className="p-3"><LoadingPanel>Đang tải hồ sơ…</LoadingPanel></div>;
  if (request.state.status === 'error') return <div className="p-3"><RequestError title={request.state.message} retry={request.retry} /></div>;
  const { items, total } = request.state.data;
  return <div>
    {items.length > 0 ? <>
      <div className={styles.queueGrid + ' ' + styles.queueHead} aria-hidden="true">
        <span>Ứng viên</span><span>Phân tích CV/JD</span><span>Phụ trách</span><span>Độ khớp</span>
      </div>
      <ul className="divide-y">{items.map(item => <CaseRow key={item.id} item={item} target={target} />)}</ul>
    </> : <div className={styles.empty}>
      <FolderOpen size={23} aria-hidden="true" className="mx-auto mb-2" />Chưa có hồ sơ trong nhóm này.
    </div>}
    {total > 0 && <div className={styles.queueFooter + ' flex flex-wrap items-center justify-between gap-2'}>
      <span>{items.length ? (page * PAGE_SIZE + 1) + '–' + (page * PAGE_SIZE + items.length) + ' / ' : ''}{total} hồ sơ</span>
      {(page > 0 || (page + 1) * PAGE_SIZE < total) && <div className="flex items-center gap-2">
        <Button variant="outline" size="icon-sm" aria-label="Trang trước" disabled={page === 0} onClick={() => onPage(page - 1)}><ChevronLeft /></Button>
        <span>Trang {page + 1}</span>
        <Button variant="outline" size="icon-sm" aria-label="Trang sau" disabled={(page + 1) * PAGE_SIZE >= total} onClick={() => onPage(page + 1)}><ChevronRight /></Button>
      </div>}
    </div>}
  </div>;
}

export function CaseQueue({ target = '/hr/reviews' }: { target?: string }) {
  const [filter, setFilter] = useState<QueueFilter>('ALL');
  const [page, setPage] = useState(0);
  const title = useId();
  return <section className={styles.surface} aria-labelledby={title}>
    <div className={styles.toolbar}>
      <h2 id={title} className={styles.sectionTitle}>Hồ sơ ứng viên</h2>
      <label className={styles.field}>
        <span className="sr-only">Trạng thái hồ sơ</span>
        <select className={selectClass} value={filter} onChange={event => { setFilter(event.target.value as QueueFilter); setPage(0); }}>
          <option value="ALL">Tất cả hồ sơ</option><option value="OPEN">Chưa có quyết định</option><option value="DECIDED">Đã có quyết định</option>
        </select>
      </label>
    </div>
    <QueuePage key={filter + page} filter={filter} page={page} onPage={setPage} target={target} />
  </section>;
}
