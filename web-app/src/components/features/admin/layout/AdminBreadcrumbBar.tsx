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
  'kiem-dinh-ai': 'Kiểm định chất lượng AI',
  'hang-doi-va-luu-tru': 'Hàng đợi & Lưu trữ',
  'ai-va-chinh-sach': 'AI, Chính sách & Mẫu vòng',
  'nhat-ky-quan-tri': 'Nhật ký quản trị',
};

export default function AdminBreadcrumbBar({
  activeSection,
  onNavigateHome,
  onOpenMobileSidebar,
}: AdminBreadcrumbBarProps) {
  const currentBreadcrumbTitle =
    SECTION_BREADCRUMB_TITLES[activeSection] || 'Tổng quan hệ thống';

  return (
    <div className="border-b border-border-subtle bg-surface/90 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-3 sm:px-8">
        <button
          type="button"
          onClick={onOpenMobileSidebar}
          aria-label="Mở menu quản trị"
          className="inline-flex items-center justify-center rounded-lg border border-border-subtle bg-recessed p-2 text-text-primary transition-colors hover:bg-control-hover lg:hidden"
        >
          <Menu className="size-4" />
        </button>

        <nav
          aria-label="Breadcrumb"
          className="flex flex-wrap items-center gap-1.5 text-[13px] font-medium text-text-secondary"
        >
          {onNavigateHome && activeSection !== 'tong-quan' ? (
            <button
              type="button"
              onClick={onNavigateHome}
              className="transition-colors hover:text-text-primary cursor-pointer"
            >
              Bảng điều phối Admin
            </button>
          ) : (
            <span>Bảng điều phối Admin</span>
          )}
          <ChevronRight className="size-3.5 text-text-muted" />
          <span className="font-semibold text-text-primary">{currentBreadcrumbTitle}</span>
        </nav>
      </div>
    </div>
  );
}
