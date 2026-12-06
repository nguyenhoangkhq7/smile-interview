import { CircleAlert, CircleCheck, Hourglass, RefreshCw } from 'lucide-react';
import type { QueueKpiStats } from './types';

export default function QueueKpiBento({ stats }: { stats: QueueKpiStats }) {
  const tiles = [
    ['Đang chờ', stats.pendingCount, Hourglass, 'bg-recessed text-text-secondary'],
    ['Đang chạy', stats.runningCount, RefreshCw, 'bg-status-info/10 text-status-info'],
    ['Thành công', stats.succeededCount, CircleCheck, 'bg-emerald-soft text-emerald-soft-text'],
    ['Thất bại', stats.failedCount, CircleAlert, 'bg-destructive-soft text-destructive'],
  ] as const;
  return (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      {tiles.map(([title, count, Icon, color]) => (
        <div key={title} className="flex items-center justify-between gap-2 rounded-xl bg-surface p-4 shadow-card-nested">
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wide text-text-secondary">{title}</h2>
            <strong className="mt-1 block text-2xl tabular-nums text-text-primary">{count.toLocaleString('vi-VN')}</strong>
          </div>
          <span className={'grid size-10 shrink-0 place-items-center rounded-xl ' + color}><Icon className="size-5" /></span>
        </div>
      ))}
    </div>
  );
}
