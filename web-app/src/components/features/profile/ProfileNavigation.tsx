'use client';

import { useSyncExternalStore } from 'react';
import { ChevronRight, FileText, Shield, UserRound } from 'lucide-react';
import { cn } from '@/lib/utils';

const sections = [
  { id: 'personal-info', label: 'Thông tin cá nhân', shortLabel: 'Cá nhân', icon: UserRound },
  { id: 'cv-library', label: 'Thư viện CV', shortLabel: 'Thư viện CV', icon: FileText },
  { id: 'security', label: 'Bảo mật', shortLabel: 'Bảo mật', icon: Shield },
] as const;

type ProfileSection = (typeof sections)[number]['id'];
const defaultSection = 'personal-info';

function subscribe(onChange: () => void) {
  window.addEventListener('hashchange', onChange);
  return () => window.removeEventListener('hashchange', onChange);
}

function getSection(): ProfileSection {
  const hash = window.location.hash.slice(1);
  return sections.find(({ id }) => id === hash)?.id ?? defaultSection;
}

export function useProfileSection() {
  return useSyncExternalStore<ProfileSection>(subscribe, getSection, () => defaultSection);
}

export function ProfileNavigation({ section }: { section: ProfileSection }) {
  return (
    <nav aria-label="Các mục hồ sơ" className="grid grid-cols-3 gap-1 rounded-xl border bg-card p-1.5 md:grid-cols-1">
      {sections.map(({ id, label, shortLabel, icon: Icon }) => (
        <a
          key={id}
          href={`#${id}`}
          aria-label={label}
          aria-current={section === id ? 'location' : undefined}
          onClick={(event) => { if (section === id) event.preventDefault(); }}
          className={cn(
            'flex min-h-11 min-w-0 items-center justify-center gap-1.5 rounded-lg px-1.5 py-2 text-center text-xs font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring sm:text-sm md:justify-start md:gap-2.5 md:px-3 md:text-left',
            section === id ? 'bg-brand-green-light font-semibold text-brand-green' : 'text-muted-foreground hover:bg-muted hover:text-foreground'
          )}
        >
          <Icon className="size-4 shrink-0" aria-hidden="true" />
          <span className="md:hidden">{shortLabel}</span>
          <span className="hidden flex-1 md:block">{label}</span>
          {section === id && <ChevronRight className="hidden size-4 shrink-0 md:block" aria-hidden="true" />}
        </a>
      ))}
    </nav>
  );
}
