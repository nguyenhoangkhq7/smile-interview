'use client';

import Link from 'next/link';
import { BookOpen, BriefcaseBusiness, FileText, History } from 'lucide-react';
import { Skeleton } from '@/components/ui/skeleton';
import type { ProfileWorkspaceSummary } from '@/services/profileService';

interface ProfileWorkspaceStatsProps {
  summary: ProfileWorkspaceSummary | null;
  resumesCount: number;
  hasDefaultResume: boolean;
  loading: boolean;
}

export function ProfileWorkspaceStats({
  summary,
  resumesCount,
  hasDefaultResume,
  loading,
}: ProfileWorkspaceStatsProps) {
  if (loading && !summary) {
    return (
      <section aria-label="Tổng quan hoạt động" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[0, 1, 2, 3].map((idx) => (
          <Skeleton key={idx} className="h-24 rounded-xl border" />
        ))}
      </section>
    );
  }

  const cards = [
    {
      href: '/applications',
      label: 'Hồ sơ ứng tuyển',
      value: `${summary?.profilesCount ?? 0} hồ sơ`,
      hint: 'Theo dõi năng lực theo từng JD',
      icon: BriefcaseBusiness,
      tone: 'bg-brand-orange/10 text-brand-orange',
    },
    {
      href: '/history',
      label: 'Phiên phỏng vấn',
      value: `${summary?.sessionsCount ?? 0} phiên`,
      hint:
        summary && summary.completedSessionsCount > 0
          ? `${summary.completedSessionsCount} phiên đã hoàn thành`
          : 'Xem lại phản hồi chi tiết',
      icon: History,
      tone: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
    },
    {
      href: '#cv-library',
      label: 'Thư viện CV',
      value: `${resumesCount} CV`,
      hint: hasDefaultResume ? 'Đã chọn CV mặc định' : 'Chưa đặt CV mặc định',
      icon: FileText,
      tone: 'bg-sky-500/10 text-sky-700 dark:text-sky-300',
    },
    {
      href: '/practice',
      label: 'Kế hoạch ôn tập',
      value:
        summary && summary.studyTotal > 0
          ? `${summary.studyDone}/${summary.studyTotal} nhiệm vụ`
          : 'Chưa có nhiệm vụ',
      hint: 'Lộ trình bổ sung lỗ hổng kỹ năng',
      icon: BookOpen,
      tone: 'bg-amber-500/10 text-amber-700 dark:text-amber-300',
    },
  ];

  return (
    <section aria-label="Tổng quan hoạt động" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {cards.map((card) => {
        const Icon = card.icon;
        return (
          <Link
            key={card.label}
            href={card.href}
            className="group flex min-w-0 flex-col justify-between gap-2 rounded-xl border bg-card p-4 shadow-2xs transition hover:border-brand-orange/40 hover:shadow-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-orange"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="truncate text-xs font-medium text-muted-foreground">{card.label}</span>
              <span className={`grid size-8 shrink-0 place-items-center rounded-lg ${card.tone}`}>
                <Icon size={15} aria-hidden="true" />
              </span>
            </div>
            <div className="min-w-0">
              <p className="truncate text-lg font-bold tracking-tight text-foreground group-hover:text-brand-orange transition-colors">
                {card.value}
              </p>
              <p className="mt-0.5 truncate text-xs text-muted-foreground">{card.hint}</p>
            </div>
          </Link>
        );
      })}
    </section>
  );
}
