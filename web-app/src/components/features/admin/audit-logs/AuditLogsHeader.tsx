'use client';

import React from 'react';
import { Download } from 'lucide-react';
import type { AuditStats } from './types';

interface AuditLogsHeaderProps {
  stats?: AuditStats;
  exporting: boolean;
  canExport: boolean;
  onExportCsv: () => void;
}

export default function AuditLogsHeader({
  stats,
  exporting,
  canExport,
  onExportCsv,
}: AuditLogsHeaderProps) {
  return (
    <div className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold leading-8 tracking-tight text-text-primary">
          Nhật ký quản trị
        </h1>
        <p className="max-w-2xl text-sm leading-5 text-text-secondary">
          Theo dõi và tra cứu lịch sử thao tác cấu hình, điều phối hàng đợi và quản lý tài khoản
          của quản trị viên.
        </p>
      </div>

      {/* Right Summary Pills & CSV Action */}
      <div className="flex flex-wrap items-center gap-2.5 self-start md:self-auto">
        <div className="flex items-center gap-3 rounded-xl bg-surface px-3.5 py-2 text-xs shadow-card-nested">
          <span className="text-text-secondary">
            Tổng ghi: <strong className="font-semibold text-text-primary">{stats?.total.toLocaleString('vi-VN') ?? '—'}</strong>
          </span>
          <span className="size-1 rounded-full bg-orange-soft" />
          <span className="text-text-secondary">
            Hôm nay: <strong className="font-semibold text-orange-soft-text">{stats?.today.toLocaleString('vi-VN') ?? '—'}</strong>
          </span>
          <span className="size-1 rounded-full bg-orange-soft" />
          <span className="text-text-secondary">
            Admin đã thao tác: <strong className="font-semibold text-status-info">{stats?.admins.toLocaleString('vi-VN') ?? '—'}</strong>
          </span>
        </div>

        <button
          type="button"
          onClick={onExportCsv}
          disabled={!canExport || exporting}
          className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow-card-nested transition-all hover:bg-primary-hover active:bg-primary-pressed disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Download className="size-4" />
          <span>{exporting ? 'Đang xuất…' : 'Xuất CSV'}</span>
        </button>
      </div>
    </div>
  );
}
