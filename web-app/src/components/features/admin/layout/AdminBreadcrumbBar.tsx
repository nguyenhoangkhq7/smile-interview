'use client';

import { ChevronRight, Menu } from 'lucide-react';
import { AdminSectionKey } from '../types';

interface AdminBreadcrumbBarProps {
  activeSection: AdminSectionKey;
  onNavigateHome?: () => void;
  onOpenMobileSidebar: () => void;
}

const SECTION_BREADCRUMB_TITLES: Record<AdminSectionKey, string> = {
  'tong-quan': 'Tổng quan hệ thống',
  'bao-cao-thong-ke': 'Báo cáo & Thống kê',
  'nguoi-dung': 'Quản lý người dùng',
  'phien-phong-van': 'Giám sát phiên phỏng vấn',
  'hang-doi-va-luu-tru': 'Hàng đợi & Lưu trữ',
  'ai-va-chinh-sach': 'AI & Chính sách',
  'ket-qua-hr': 'Kết quả hiệu chỉnh từ HR',
  'nhat-ky-quan-tri': 'Nhật ký quản trị',
  'quan-ly-luyen-ngay': 'Quản lý Luyện ngay',
};

export default function AdminBreadcrumbBar({
  activeSection,
  onNavigateHome,
  onOpenMobileSidebar,
}: AdminBreadcrumbBarProps) {
  const currentBreadcrumbTitle =
    SECTION_BREADCRUMB_TITLES[activeSection] || 'Tổng quan hệ thống';

  return (
    <div className="border-b border-[#e0e8ff] dark:border-border bg-white/90 dark:bg-card/90 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-3 sm:px-8">
        <button
          type="button"
          onClick={onOpenMobileSidebar}
          aria-label="Mở menu quản trị"
          className="inline-flex items-center justify-center rounded-lg border border-[#e0e8ff] dark:border-border bg-[#f1f3ff] dark:bg-muted p-2 text-[#141b2c] dark:text-foreground transition-colors hover:bg-[#e0e8ff] dark:hover:bg-secondary lg:hidden"
        >
          <Menu className="size-4" />
        </button>

        <nav
          aria-label="Breadcrumb"
          className="flex flex-wrap items-center gap-1.5 text-[13px] font-medium text-[#5c4039] dark:text-muted-foreground"
        >
          {onNavigateHome && activeSection !== 'tong-quan' ? (
            <button
              type="button"
              onClick={onNavigateHome}
              className="transition-colors hover:text-[#141b2c] dark:hover:text-foreground cursor-pointer"
            >
              Bảng điều phối Admin
            </button>
          ) : (
            <span>Bảng điều phối Admin</span>
          )}
          <ChevronRight className="size-3.5 text-[#907067] dark:text-muted-foreground" />
          <span className="font-semibold text-[#141b2c] dark:text-foreground">{currentBreadcrumbTitle}</span>
        </nav>
      </div>
    </div>
  );
}
