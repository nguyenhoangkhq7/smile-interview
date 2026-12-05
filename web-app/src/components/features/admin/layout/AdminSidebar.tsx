'use client';

import { BarChart3, BookOpenCheck, BrainCircuit, ClipboardCheck, Layers, LayoutDashboard, ScrollText, Users, Video } from 'lucide-react';
import { WorkspaceSidebar, workspaceNavClass } from '@/components/layout/WorkspaceSidebar';
import { ADMIN_NAV_ITEMS } from '../data/dashboardOptions';
import type { AdminSectionKey } from '../types';

interface AdminSidebarProps {
  activeSection: AdminSectionKey;
  onSelectSection: (section: AdminSectionKey) => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const icons = {
  'tong-quan': LayoutDashboard,
  'bao-cao-thong-ke': BarChart3,
  'nguoi-dung': Users,
  'phien-phong-van': Video,
  'hang-doi-va-luu-tru': Layers,
  'ai-va-chinh-sach': BrainCircuit,
  'ket-qua-hr': ClipboardCheck,
  'nhat-ky-quan-tri': ScrollText,
  'quan-ly-luyen-ngay': BookOpenCheck,
};

export default function AdminSidebar({ activeSection, onSelectSection, mobileOpen, onCloseMobile }: AdminSidebarProps) {
  return <WorkspaceSidebar title="Hệ thống điều hành" label="Điều hướng quản trị" mobileOpen={mobileOpen} onCloseMobile={onCloseMobile}>
    {ADMIN_NAV_ITEMS.map(item => {
      const active = item.key === activeSection;
      const Icon = icons[item.key];
      return <button key={item.key} type="button" aria-current={active ? 'page' : undefined}
        onClick={() => { onSelectSection(item.key); onCloseMobile(); }} className={workspaceNavClass(active)}>
        <Icon className="size-5 shrink-0" aria-hidden="true" /><span className="truncate">{item.label}</span>
      </button>;
    })}
  </WorkspaceSidebar>;
}
