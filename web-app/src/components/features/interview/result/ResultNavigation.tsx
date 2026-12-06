'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { cn } from '@/lib/utils';
import styles from './interview-result.module.css';

const reportSections = [
  { id: 'overview', label: 'Tổng quan' },
  { id: 'skills', label: 'Kỹ năng' },
  { id: 'questions', label: 'Câu hỏi' },
  { id: 'study', label: 'Ôn tập' },
] as const;

export function ResultNavigation({ showSkills, hasNavbar }: { showSkills: boolean; hasNavbar: boolean }) {
  const nav = useRef<HTMLElement>(null);
  const [active, setActive] = useState<(typeof reportSections)[number]['id']>('overview');
  const [stickyTop, setStickyTop] = useState(0);
  const sections = useMemo(() => reportSections.filter(section => showSkills || section.id !== 'skills'), [showSkills]);

  useEffect(() => {
    const navbar = hasNavbar ? document.querySelector<HTMLElement>('[data-site-navbar]') : null;

    const syncStickyOffsets = () => {
      const top = navbar ? Math.ceil(navbar.getBoundingClientRect().height) : 0;
      setStickyTop(top);
      const navHeight = nav.current ? Math.ceil(nav.current.getBoundingClientRect().height) : 45;
      nav.current?.parentElement?.style.setProperty('--result-scroll-mt', `${top + navHeight + 16}px`);
    };

    const update = () => {
      const threshold = Math.max(48, (nav.current?.getBoundingClientRect().bottom ?? 0) + 20);
      const current = sections.findLast(({ id }) => {
        const section = document.getElementById(id);
        return section && section.getBoundingClientRect().top <= threshold;
      });
      setActive(current?.id ?? 'overview');
    };

    const onLayoutChange = () => {
      syncStickyOffsets();
      update();
    };

    onLayoutChange();

    const observer = typeof ResizeObserver !== 'undefined'
      ? new ResizeObserver(onLayoutChange)
      : null;
    if (navbar) observer?.observe(navbar);
    if (nav.current) observer?.observe(nav.current);

    window.addEventListener('scroll', update, { passive: true });
    window.addEventListener('resize', onLayoutChange);
    return () => {
      observer?.disconnect();
      window.removeEventListener('scroll', update);
      window.removeEventListener('resize', onLayoutChange);
    };
  }, [hasNavbar, sections]);

  return (
    <nav
      ref={nav}
      aria-label="Các phần của báo cáo"
      style={{ top: stickyTop }}
      className="sticky z-20 border-y bg-card/95 backdrop-blur print:hidden"
    >
      <div className={cn(styles.container, 'flex items-center gap-3 overflow-x-auto sm:gap-6')}>
        {sections.map(({ id, label }) => (
          <a key={id} href={`#${id}`} aria-current={active === id ? 'location' : undefined} onClick={() => setActive(id)}
            className={cn(styles.sectionLink, 'inline-flex shrink-0 items-center px-0.5 py-2 text-sm font-semibold whitespace-nowrap sm:py-3')}>
            {label}
          </a>
        ))}
      </div>
    </nav>
  );
}
