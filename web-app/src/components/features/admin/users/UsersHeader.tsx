'use client';

import { Download, UserPlus } from 'lucide-react';

interface UsersHeaderProps {
  busy?: boolean;
  onExportCsv: () => void;
  onOpenAddAdmin: () => void;
}

export default function UsersHeader({
  busy = false,
  onExportCsv,
  onOpenAddAdmin,
}: UsersHeaderProps) {
  return (
    <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold leading-8 tracking-tight text-[#141b2c] dark:text-foreground">
          Quản lý người dùng
        </h1>
        <p className="max-w-2xl text-sm leading-5 text-[#5c4039] dark:text-muted-foreground">
          Quản lý tài khoản ứng viên, HR, quản trị viên, phân quyền truy cập và lịch sử phỏng vấn trên nền
          tảng Smile AI.
        </p>
      </div>

      {/* Quick Action / Primary Buttons */}
      <div className="flex shrink-0 items-center gap-2.5">
        <button
          type="button"
          disabled={busy}
          onClick={onExportCsv}
          className="inline-flex items-center gap-2 rounded-lg bg-white dark:bg-card px-4 py-2.5 text-[13px] font-medium text-[#141b2c] dark:text-foreground shadow-xs transition-all hover:bg-[#f1f3ff] dark:hover:bg-muted hover:shadow-sm disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
        >
          <Download className="size-4 text-[#5c4039] dark:text-muted-foreground" />
          <span>Xuất dữ liệu CSV</span>
        </button>

        <button
          type="button"
          disabled={busy}
          onClick={onOpenAddAdmin}
          className="inline-flex items-center gap-2 rounded-lg bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground shadow-sm transition-all hover:bg-primary-hover active:bg-primary-pressed hover:shadow-md disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
        >
          <UserPlus className="size-4.5" />
          <span>Thêm Admin / HR</span>
        </button>
      </div>
    </div>
  );
}
