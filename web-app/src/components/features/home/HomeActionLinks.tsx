'use client';

import { useSyncExternalStore } from 'react';
import Link from 'next/link';
import { ArrowDown, ArrowRight, FolderKanban } from 'lucide-react';
import { useAuthStore } from '@/store/authStore';

const subscribe = () => () => undefined;
const browserSnapshot = () => true;
const serverSnapshot = () => false;

function useClientAuthState() {
  const hydrated = useSyncExternalStore(subscribe, browserSnapshot, serverSnapshot);
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const role = useAuthStore((state) => state.user?.role);

  return {
    isAuthenticated: hydrated && isAuthenticated,
    isAdmin: hydrated && isAuthenticated && role === 'ADMIN',
  };
}

export function HeroCtaButtons() {
  const { isAuthenticated, isAdmin } = useClientAuthState();

  if (isAdmin) {
    return (
      <div className="mt-8 flex flex-col gap-3 sm:flex-row">
        <Link
          href="/admin"
          className="group inline-flex items-center justify-center gap-2 rounded-md bg-[#294b3c] px-6 py-3.5 text-sm font-semibold text-white shadow-sm transition duration-200 hover:-translate-y-0.5 hover:bg-[#113426] hover:shadow-lg"
        >
          Mở bảng điều khiển quản trị
          <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
        </Link>
        <a
          href="#quy-trinh"
          className="inline-flex items-center justify-center gap-2 rounded-md bg-[#f3ede2] dark:bg-secondary px-5 py-3.5 text-sm font-medium text-[#233b30] dark:text-foreground transition-colors hover:bg-[#e9e2d5] dark:hover:bg-muted"
        >
          Xem quy trình hệ thống <ArrowDown size={15} />
        </a>
      </div>
    );
  }

  return (
    <div className="mt-8 flex flex-col gap-3 sm:flex-row">
      <Link
        href="/interview/new"
        className="group inline-flex items-center justify-center gap-2 rounded-md bg-[#294b3c] px-6 py-3.5 text-sm font-semibold text-white shadow-sm transition duration-200 hover:-translate-y-0.5 hover:bg-[#113426] hover:shadow-lg"
      >
        {isAuthenticated ? 'Tạo hồ sơ ứng tuyển mới' : 'Bắt đầu phân tích CV & JD'}
        <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
      </Link>
      {isAuthenticated ? (
        <Link
          href="/applications"
          className="inline-flex items-center justify-center gap-2 rounded-md bg-[#f3ede2] dark:bg-secondary px-5 py-3.5 text-sm font-medium text-[#233b30] dark:text-foreground transition-colors hover:bg-[#e9e2d5] dark:hover:bg-muted"
        >
          <FolderKanban size={15} />
          Hồ sơ ứng tuyển của bạn
        </Link>
      ) : (
        <a
          href="#quy-trinh"
          className="inline-flex items-center justify-center gap-2 rounded-md bg-[#f3ede2] dark:bg-secondary px-5 py-3.5 text-sm font-medium text-[#233b30] dark:text-foreground transition-colors hover:bg-[#e9e2d5] dark:hover:bg-muted"
        >
          Khám phá quy trình 4 bước <ArrowDown size={15} />
        </a>
      )}
    </div>
  );
}

export function BottomCtaButtons() {
  const { isAuthenticated, isAdmin } = useClientAuthState();

  const primaryHref = isAdmin ? '/admin' : isAuthenticated ? '/interview/new' : '/register';
  const primaryLabel = isAdmin
    ? 'Vào trang quản trị'
    : isAuthenticated
      ? 'Tạo hồ sơ phỏng vấn mới'
      : 'Đăng ký tài khoản miễn phí';

  const secondaryHref = isAdmin ? '/' : isAuthenticated ? '/practice' : '/login';
  const secondaryLabel = isAdmin ? 'Xem quy trình hệ thống' : isAuthenticated ? 'Mở kế hoạch ôn tập' : 'Đã có tài khoản? Đăng nhập';

  return (
    <div className="mt-7 flex flex-col items-center justify-center gap-3 sm:flex-row">
      <Link
        href={primaryHref}
        className="group inline-flex items-center gap-2 rounded-md bg-[#fef9ee] px-6 py-3.5 text-sm font-semibold text-[#244533] transition duration-200 hover:-translate-y-0.5 hover:bg-white hover:shadow-lg dark:bg-brand-green dark:text-background dark:hover:bg-brand-green/85"
      >
        {primaryLabel}
        <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
      </Link>
      {!isAdmin && (
        <Link
          href={secondaryHref}
          className="inline-flex items-center gap-2 rounded-md border border-white/25 px-5 py-3.5 text-sm font-medium text-white/90 transition-colors hover:bg-white/10 dark:border-foreground/20 dark:text-foreground dark:hover:bg-foreground/10"
        >
          {secondaryLabel}
        </Link>
      )}
    </div>
  );
}
