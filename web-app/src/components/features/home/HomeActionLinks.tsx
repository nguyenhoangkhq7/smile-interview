'use client';

import { useSyncExternalStore } from 'react';
import Link from 'next/link';
import { ArrowDown, ArrowRight, FolderKanban } from 'lucide-react';
import { buttonVariants } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { useAuthStore } from '@/store/authStore';

const actionSize = 'h-auto min-h-11 px-5 py-3 text-center whitespace-normal';
const primaryAction = cn(buttonVariants(), actionSize, 'group px-6');
const secondaryAction = cn(buttonVariants({ variant: 'secondary' }), actionSize);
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
          className={primaryAction}
        >
          Mở bảng điều khiển quản trị
          <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
        </Link>
        <a
          href="#quy-trinh"
          className={secondaryAction}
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
        className={primaryAction}
      >
        {isAuthenticated ? 'Tạo hồ sơ ứng tuyển mới' : 'Bắt đầu phân tích CV & JD'}
        <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
      </Link>
      {isAuthenticated ? (
        <Link
          href="/applications"
          className={secondaryAction}
        >
          <FolderKanban size={15} />
          Hồ sơ ứng tuyển của bạn
        </Link>
      ) : (
        <a
          href="#quy-trinh"
          className={secondaryAction}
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
        className={cn(secondaryAction, 'group')}
      >
        {primaryLabel}
        <ArrowRight size={16} className="transition-transform group-hover:translate-x-1" />
      </Link>
      {!isAdmin && (
        <Link
          href={secondaryHref}
          className={cn(buttonVariants({ variant: 'outline' }), actionSize)}
        >
          {secondaryLabel}
        </Link>
      )}
    </div>
  );
}
