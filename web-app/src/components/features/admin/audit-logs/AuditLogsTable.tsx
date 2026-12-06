'use client';

import { EmptyState } from '@/components/ui/empty-state';
import React from 'react';
import { Copy, Eye } from 'lucide-react';
import type { AuditBadgeVariant, AuditRow } from './types';
import { displayAuditRow } from './auditDisplay';

interface AuditLogsTableProps {
  logs: AuditRow[];
  totalCount: number;
  page: number;
  size: number;
  onPage: (page: number) => void;
  selectedLogId: string | null;
  onSelectLog: (id: string) => void;
  onCopyCode: (code: string) => void;
}

const ACTION_BADGE_STYLES: Record<
  AuditBadgeVariant,
  { wrapper: string; dot: string }
> = {
  primary: {
    wrapper: 'bg-recessed text-orange-soft-text',
    dot: 'bg-orange-soft',
  },
  error: {
    wrapper: 'bg-destructive-soft text-destructive',
    dot: 'bg-destructive-soft',
  },
  secondary: {
    wrapper: 'bg-status-info/10 text-status-info',
    dot: 'bg-status-info/10',
  },
  neutral: {
    wrapper: 'bg-recessed text-text-primary',
    dot: 'bg-control-hover',
  },
};

export default function AuditLogsTable({
  logs,
  totalCount,
  page,
  size,
  onPage,
  selectedLogId,
  onSelectLog,
  onCopyCode,
}: AuditLogsTableProps) {
  const last = Math.max(1, Math.ceil(totalCount / size));
  const firstRow = logs.length ? (page - 1) * size + 1 : 0;
  const lastRow = logs.length ? firstRow + logs.length - 1 : 0;
  const pages = [...new Set([1, page - 1, page, page + 1, last])]
    .filter((value) => value >= 1 && value <= last)
    .sort((a, b) => a - b);
  return (
    <div className="overflow-hidden rounded-xl bg-surface shadow-card-nested">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="bg-recessed text-[11px] font-semibold uppercase tracking-wider text-text-secondary">
              <th className="px-4 py-3">Thời gian</th>
              <th className="px-4 py-3">Quản trị viên</th>
              <th className="px-4 py-3">Hành động</th>
              <th className="px-4 py-3">Đối tượng</th>
              <th className="px-4 py-3">Tóm tắt</th>
              <th className="px-4 py-3 text-right">Chi tiết</th>
            </tr>
          </thead>

          <tbody className="divide-y divide-border-strong text-xs text-text-primary">
            {logs.length === 0 ? (
              <tr>
                <td colSpan={6} className="p-4">
                  <EmptyState>Không tìm thấy bản ghi nhật ký khớp với bộ lọc hiện tại.</EmptyState>
                </td>
              </tr>
            ) : (
              logs.map((log) => {
                const isSelected = selectedLogId === log.id;
                const display = displayAuditRow(log);
                const badgeStyle = ACTION_BADGE_STYLES[display.badge];

                return (
                  <tr
                    key={log.id}
                    onClick={() => onSelectLog(log.id)}
                    className={`cursor-pointer transition-colors duration-150 ${
                      isSelected
                        ? 'bg-status-info/10 hover:bg-status-info/10'
                        : 'hover:bg-control-hover/70'
                    }`}
                  >
                    {/* Time */}
                    <td className="whitespace-nowrap px-4 py-3.5">
                      <div className="font-mono text-xs font-semibold text-text-primary">
                        {display.time}
                      </div>
                      <div className="text-[11px] text-text-secondary">{display.date}</div>
                    </td>

                    {/* Admin */}
                    <td className="whitespace-nowrap px-4 py-3.5">
                      <div className="flex items-center gap-2.5">
                        <div
                          className={`flex size-7 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold text-text-primary ${display.avatar}`}
                        >
                          {display.initials}
                        </div>
                        <span className="text-xs font-semibold text-text-primary">
                          {log.actorName}
                        </span>
                      </div>
                    </td>

                    {/* Action Badge */}
                    <td className="whitespace-nowrap px-4 py-3.5">
                      <span
                        title={log.action}
                        className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ${badgeStyle.wrapper}`}
                      >
                        <span className={`size-1.5 rounded-full ${badgeStyle.dot}`} />
                        {display.actionLabel}
                      </span>
                    </td>

                    {/* Merged Target Code & Type */}
                    <td className="whitespace-nowrap px-4 py-3.5">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onCopyCode(log.targetCode);
                          }}
                          className="inline-flex items-center gap-1 rounded bg-status-info/10 px-2 py-0.5 font-mono text-xs text-status-info transition-colors hover:text-orange-soft-text cursor-pointer"
                        >
                          <span className="max-w-28 truncate" title={log.targetCode}>{log.targetCode}</span>
                          <Copy className="size-3" />
                        </button>
                        <span className="text-[11px] text-text-secondary">{display.target}</span>
                      </div>
                    </td>

                    {/* Summary */}
                    <td className="max-w-md px-4 py-3.5">
                      <div className="truncate text-xs text-text-primary" title={log.summary}>
                        {log.summary}
                      </div>
                    </td>

                    {/* View Action */}
                    <td className="whitespace-nowrap px-4 py-3.5 text-right">
                      <button
                        type="button"
                        aria-label="Xem chi tiết nhật ký"
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectLog(log.id);
                        }}
                        className="rounded-lg p-1.5 text-text-secondary transition-colors hover:bg-control-hover hover:text-orange-soft-text cursor-pointer"
                      >
                        <Eye className="size-4.5" />
                      </button>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      <div className="flex flex-col items-center justify-between gap-2 bg-recessed px-6 py-3.5 text-xs text-text-secondary sm:flex-row">
        <p>
          Hiển thị <strong>{firstRow}–{lastRow}</strong> / <strong>{totalCount.toLocaleString('vi-VN')}</strong> bản ghi
        </p>
        {last > 1 && <nav aria-label="Phân trang nhật ký" className="flex items-center gap-1">
          <button type="button" disabled={page === 1} onClick={() => onPage(page - 1)}
            className="rounded bg-recessed px-2.5 py-1 disabled:opacity-50">Trước</button>
          {pages.map((value, index) => (
            <React.Fragment key={value}>
              {index > 0 && value - pages[index - 1] > 1 && <span aria-hidden="true" className="px-1">…</span>}
              <button type="button" aria-current={value === page ? 'page' : undefined}
                aria-label={'Trang ' + value} onClick={() => onPage(value)}
                className={value === page ? 'rounded bg-accent px-2.5 py-1 font-semibold text-accent-foreground' : 'rounded bg-recessed px-2.5 py-1'}>
                {value}
              </button>
            </React.Fragment>
          ))}
          <button type="button" disabled={page === last} onClick={() => onPage(page + 1)}
            className="rounded bg-recessed px-2.5 py-1 disabled:opacity-50">Sau</button>
        </nav>}
      </div>
    </div>
  );
}
