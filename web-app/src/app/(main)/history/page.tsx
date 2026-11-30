'use client';

import { ChevronLeft, ChevronRight, History, RotateCcw } from 'lucide-react';
import ProtectedRoute from '@/components/auth/ProtectedRoute';
import { Skeleton } from '@/components/ui/skeleton';
import { Button } from '@/components/ui/button';
import { useHistoryFilter } from '@/hooks/useHistoryFilter';
import { HistoryFilters } from '@/components/features/history/HistoryFilters';
import { HistoryItemCard } from '@/components/features/history/HistoryItemCard';
import { EmptyHistory } from '@/components/features/history/EmptyHistory';

function HistoryContent() {
  const history = useHistoryFilter();
  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 sm:py-9">
      <header className="mb-5 flex items-center gap-3">
        <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-brand-orange/10 text-brand-orange">
          <History size={22} aria-hidden="true" />
        </span>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Lịch sử phỏng vấn</h1>
          <p className="mt-0.5 text-sm text-muted-foreground">Tiếp tục phiên luyện tập hoặc xem lại báo cáo đánh giá.</p>
        </div>
      </header>
      <section aria-label="Các phiên phỏng vấn" className="overflow-hidden rounded-xl border bg-card shadow-sm">
        <HistoryFilters criteria={history.criteria} onChange={history.updateCriteria} />
        <div className="flex min-h-11 items-center justify-between gap-2 border-b bg-muted/35 px-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            Các phiên phỏng vấn
            {!history.loading && !history.error && <span aria-live="polite" aria-atomic="true" className="rounded-md border bg-card px-1.5 py-0.5 text-xs font-medium tabular-nums">{history.total}<span className="sr-only"> phiên</span></span>}
          </h2>
          {history.hasCriteria && <Button size="sm" variant="ghost" onClick={history.reset}><RotateCcw size={13} />Xóa bộ lọc</Button>}
        </div>
        {history.loading ? (
          <div role="status" className="space-y-2 p-4"><span className="sr-only">Đang tải lịch sử</span>
            {[1, 2, 3].map(i => <Skeleton key={i} className="h-12 rounded-md" />)}
          </div>
        ) : history.error ? (
          <div role="alert" className="space-y-2 p-5 text-sm"><p>{history.error}</p>
            <Button variant="outline" size="sm" onClick={history.retry}>Thử lại</Button>
          </div>
        ) : history.total === 0 ? <EmptyHistory filtered={history.hasCriteria} /> : (
          <ul className="divide-y">{history.items.map(item => <HistoryItemCard key={item.id} item={item} />)}</ul>
        )}
        {history.pages > 1 && (
          <nav aria-label="Phân trang lịch sử" className="flex items-center justify-end gap-2 border-t px-4 py-2">
            <span aria-live="polite" className="mr-auto text-xs text-muted-foreground">Trang {history.page} / {history.pages}</span>
            <Button size="sm" variant="outline" aria-label="Trang trước" disabled={history.page === 1} onClick={() => history.setPage(history.page - 1)}><ChevronLeft size={15} /></Button>
            <Button size="sm" variant="outline" aria-label="Trang sau" disabled={history.page === history.pages} onClick={() => history.setPage(history.page + 1)}><ChevronRight size={15} /></Button>
          </nav>
        )}
      </section>
    </div>
  );
}

export default function HistoryPage() {
  return <ProtectedRoute><HistoryContent /></ProtectedRoute>;
}
