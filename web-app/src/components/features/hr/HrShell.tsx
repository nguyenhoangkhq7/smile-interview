'use client';

import { useState, type ReactNode } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { BookOpen, BriefcaseBusiness, ChevronRight, ClipboardCheck, GitCompareArrows, ListChecks, Menu } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { WorkspaceSidebar } from '@/components/layout/WorkspaceSidebar';
import styles from './hr-workspace.module.css';

const items = [
  { href: '/hr', label: 'Tuyển dụng', icon: BriefcaseBusiness },
  { href: '/hr/reviews', label: 'Duyệt hồ sơ', icon: ClipboardCheck },
  { href: '/hr/compare-criteria', label: 'So sánh tiêu chí', icon: GitCompareArrows },
  { href: '/hr/interview-presets', label: 'Mẫu vòng phỏng vấn', icon: ListChecks },
  { href: '/hr/study-drills', label: 'Quản lý Luyện ngay', icon: ListChecks },
  { href: '/hr/scoring-guide', label: 'Cách AI đánh giá', icon: BookOpen },
];

export function HrShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const active = items.find(item => item.href === pathname) ?? items[0];
  const [drawer, setDrawer] = useState<string | null>(null);
  const close = () => setDrawer(null);
  return <div className={styles.shell}>
    <WorkspaceSidebar title="Không gian HR" label="Điều hướng HR" mobileOpen={drawer === pathname} onCloseMobile={close}>
      {items.map(({ href, label, icon: Icon }) => <Link key={href} href={href}
        aria-current={active.href === href ? (pathname === href ? 'page' : 'location') : undefined}
        onClick={close} className={styles.navItem}>
        <Icon className="size-[1.125rem] shrink-0" aria-hidden="true" />{label}
      </Link>)}
    </WorkspaceSidebar>
    <div className={styles.content}>
      <div className={styles.bar}>
        <div className={styles.barInner}>
          <Button variant="outline" size="icon" className="lg:hidden" aria-label="Mở menu HR" onClick={() => setDrawer(pathname)}><Menu /></Button>
          <span className={styles.muted}>HR</span><ChevronRight size={14} className={styles.muted} aria-hidden="true" />
          <span className="font-medium">{active.label}</span>
        </div>
      </div>
      <div className={styles.container}>{children}</div>
    </div>
  </div>;
}
