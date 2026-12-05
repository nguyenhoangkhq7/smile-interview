'use client';

import { ChevronDown, FilterX, RotateCcw, Search } from 'lucide-react';
import { QueueJobStatus } from './types';

interface QueueFilterActionBarProps {
  jobSearch: string;
  onJobSearchChange: (value: string) => void;
  statusFilter: '' | QueueJobStatus;
  onStatusFilterChange: (value: '' | QueueJobStatus) => void;
  failedCount: number;
  busy: boolean;
  onRetryFailed: () => void;
  onResetFilters: () => void;
}

export default function QueueFilterActionBar({
  jobSearch,
  onJobSearchChange,
  statusFilter,
  onStatusFilterChange,
  failedCount,
  busy,
  onRetryFailed,
  onResetFilters,
}: QueueFilterActionBarProps) {
  const hasFilters = Boolean(jobSearch.trim() || statusFilter);
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl bg-white dark:bg-card p-4 shadow-xs">
      <div className="relative min-w-48 flex-1">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-[#5c4039] dark:text-muted-foreground" />
        <input
          type="text" maxLength={200}
          value={jobSearch}
          onChange={(e) => onJobSearchChange(e.target.value)}
          placeholder="Tìm mã Job, ứng viên..."
          className="w-full rounded-lg bg-[#f1f3ff] dark:bg-muted py-2 pl-9 pr-4 text-xs text-[#141b2c] dark:text-foreground placeholder:text-[#5c4039] dark:placeholder:text-muted-foreground outline-none transition-all focus:bg-white dark:focus:bg-card focus:ring-2 focus:ring-[#ad2c00]/20"
        />
      </div>

      <div className="relative">
        <select
          value={statusFilter}
          onChange={(e) => onStatusFilterChange(e.target.value as '' | QueueJobStatus)}
          aria-label="Lọc theo trạng thái job"
          className="cursor-pointer appearance-none rounded-lg bg-[#f1f3ff] dark:bg-muted py-2 pl-3 pr-8 text-xs font-medium text-[#141b2c] dark:text-foreground outline-none transition-colors hover:bg-[#e0e8ff] dark:hover:bg-secondary"
        >
          <option value="">Tất cả trạng thái</option>
          <option value="RUNNING">Đang chạy</option>
          <option value="FAILED">Thất bại</option>
          <option value="PENDING">Đang chờ</option>
          <option value="SUCCEEDED">Thành công</option>
        </select>
        <ChevronDown className="pointer-events-none absolute right-2 top-1/2 size-3.5 -translate-y-1/2 text-[#5c4039] dark:text-muted-foreground" />
      </div>

      {hasFilters && (
        <button
          type="button"
          onClick={onResetFilters}
          className="inline-flex items-center gap-1 rounded-lg px-3 py-2 text-xs font-medium text-[#186392] dark:text-sky-300 transition-colors hover:bg-[#e9edff] dark:hover:bg-secondary cursor-pointer"
        >
          <FilterX className="size-3.5" />
          <span>Xóa bộ lọc</span>
        </button>
      )}

      {failedCount > 0 && (
        <button
          type="button"
          disabled={busy}
          onClick={onRetryFailed}
          className="inline-flex items-center gap-1.5 rounded-lg bg-[#ad2c00] px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-[#8f2400] disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
        >
          <RotateCcw className="size-3.5" aria-hidden="true" />
          <span>Thử lại job lỗi ({failedCount.toLocaleString('vi-VN')})</span>
        </button>
      )}
    </div>
  );
}
