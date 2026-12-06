'use client';

import { useEffect, type ReactNode } from 'react';
import { X } from 'lucide-react';
import { Dialog, DialogClose, DialogContent, DialogTitle } from '@/components/ui/dialog';
import { cn } from '@/lib/utils';

export function workspaceNavClass(active: boolean) {
  return cn(
    'flex min-h-11 w-full cursor-pointer items-center gap-2.5 rounded-lg border px-4 py-2.5 text-left transition-colors focus-visible:outline-2 focus-visible:outline-ring',
    active ? 'border-emerald-soft-border bg-emerald-soft text-[15px] font-semibold text-emerald-soft-text'
      : 'border-transparent text-[13px] font-medium text-text-secondary hover:bg-control-hover hover:text-text-primary',
  );
}

interface Props {
  label: string;
  title: string;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  children: ReactNode;
}

export function WorkspaceSidebar({ label, title, mobileOpen, onCloseMobile, children }: Props) {
  useEffect(() => {
    if (!mobileOpen) return;
    const desktop = window.matchMedia('(min-width: 64rem)');
    function closeOnDesktop() { if (desktop.matches) onCloseMobile(); }
    desktop.addEventListener('change', closeOnDesktop);
    return () => desktop.removeEventListener('change', closeOnDesktop);
  }, [mobileOpen, onCloseMobile]);

  const nav = <nav aria-label={label} className="space-y-1 overflow-y-auto px-4 pb-6">{children}</nav>;

  return <>
    <aside className="hidden w-64 shrink-0 border-r border-border-subtle bg-surface lg:block">
      <div className="sticky top-[4.25rem] flex h-[calc(100dvh-4.25rem)] flex-col">
        <p className="px-6 pb-3 pt-5 text-xs font-semibold text-text-muted">{title}</p>
        {nav}
      </div>
    </aside>
    <Dialog open={mobileOpen} onOpenChange={open => { if (!open) onCloseMobile(); }}>
      <DialogContent className="top-0 left-0 flex h-dvh w-64 max-w-[calc(100%-2rem)] translate-x-0 translate-y-0 flex-col gap-0 rounded-none border-y-0 border-l-0 border-r border-border-subtle bg-surface p-0 sm:max-w-64 lg:hidden"
        overlayClassName="lg:hidden" showCloseButton={false}>
        <div className="flex items-center justify-between gap-2 px-6 pb-3 pt-5">
          <DialogTitle className="text-xs font-semibold text-text-muted">{title}</DialogTitle>
          <DialogClose aria-label="Đóng thanh điều hướng" className="rounded-md p-1.5 hover:bg-control-hover"><X size={16} /></DialogClose>
        </div>
        {nav}
      </DialogContent>
    </Dialog>
  </>;
}
