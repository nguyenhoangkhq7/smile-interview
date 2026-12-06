import { Ban, CircleCheck, Users } from 'lucide-react';
import type { UsersOverviewStats } from './types';

const numbers = new Intl.NumberFormat('vi-VN');
const percents = new Intl.NumberFormat('vi-VN', { style: 'percent', maximumFractionDigits: 1 });

export default function UsersStatsBento({ stats }: { stats: UsersOverviewStats }) {
  const previousTotal = stats.totalUsers - stats.registeredLast30Days;
  const entries = [
    { label: 'Tổng người dùng', value: stats.totalUsers, icon: Users, color: 'text-status-info' },
    { label: 'Đang hoạt động', value: stats.activeUsers, icon: CircleCheck, color: 'text-emerald-soft-text' },
    { label: 'Đang bị khóa', value: stats.lockedUsers, icon: Ban, color: 'text-destructive' },
  ];

  return (
    <div className="grid gap-4 sm:grid-cols-3">
      {entries.map(({ label, value, icon: Icon, color }) => (
        <div key={label} className="rounded-xl bg-surface p-4 shadow-card-nested">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-text-secondary">{label}</h2>
            <span className={'grid size-9 place-items-center rounded-lg bg-recessed ' + color}><Icon className="size-4" /></span>
          </div>
          <div className="mt-2 flex items-center gap-2">
            <strong className={'text-2xl tabular-nums ' + color}>{numbers.format(value)}</strong>
            {label === 'Tổng người dùng' && previousTotal > 0 && (
              <span className="text-xs font-semibold text-emerald-soft-text" title="Tăng trưởng tổng tài khoản trong 30 ngày gần nhất">
                +{percents.format(stats.registeredLast30Days / previousTotal)}
              </span>
            )}
            {label === 'Đang hoạt động' && stats.totalUsers > 0 && (
              <span className="rounded-full bg-recessed px-2 py-1 text-xs text-emerald-soft-text">
                {percents.format(stats.activeUsers / stats.totalUsers)}
              </span>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}
