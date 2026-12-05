'use client';

import { useCallback, useEffect, useState } from 'react';
import { DrillManagement } from '@/components/features/practice/DrillManagement';
import AiPolicyView from '../ai-policy/AiPolicyView';
import AuditLogsView from '../audit-logs/AuditLogsView';
import { ADMIN_NAV_ITEMS } from '../data/dashboardOptions';
import AdminHrResultsView from '../hr-results/AdminHrResultsView';
import AdminBreadcrumbBar from '../layout/AdminBreadcrumbBar';
import AdminSidebar from '../layout/AdminSidebar';
import QueueStorageView from '../queue-storage/QueueStorageView';
import AdminReportsView from '../reports/AdminReportsView';
import SessionInspectorView from '../sessions/SessionInspectorView';
import type { AdminSectionKey, TimeRangeKey } from '../types';
import UserManagementView from '../users/UserManagementView';
import AdminOverviewPanel from './AdminOverviewPanel';

const VALID_SECTIONS = new Set<AdminSectionKey>(ADMIN_NAV_ITEMS.map((item) => item.key));

function readSectionFromUrl(fallback: AdminSectionKey): AdminSectionKey {
  if (typeof window === 'undefined') return fallback;
  if (window.location.pathname === '/admin/study-drills') return 'quan-ly-luyen-ngay';
  const param = new URLSearchParams(window.location.search).get('section') as AdminSectionKey | null;
  return param && VALID_SECTIONS.has(param) ? param : fallback;
}

interface AdminDashboardViewProps {
  initialSection?: AdminSectionKey;
}

export default function AdminDashboardView({
  initialSection = 'tong-quan',
}: AdminDashboardViewProps) {
  const [activeSection, setActiveSection] = useState<AdminSectionKey>(() =>
    readSectionFromUrl(initialSection),
  );
  const [selectedRange, setSelectedRange] = useState<TimeRangeKey>('30d');
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

  const handleSelectSection = useCallback((section: AdminSectionKey) => {
    setActiveSection(section);
    if (typeof window !== 'undefined') {
      const targetUrl = section === 'tong-quan' ? '/admin' : `/admin?section=${section}`;
      if (window.location.pathname + window.location.search !== targetUrl) {
        window.history.pushState({ section }, '', targetUrl);
      }
    }
  }, []);

  useEffect(() => {
    const onPopState = () => {
      setActiveSection(readSectionFromUrl('tong-quan'));
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  return (
    <div className="flex min-h-[calc(100vh-4.25rem)] w-full bg-[#f9f9ff] dark:bg-background text-[#141b2c] dark:text-foreground antialiased">
      <AdminSidebar
        activeSection={activeSection}
        onSelectSection={handleSelectSection}
        mobileOpen={mobileSidebarOpen}
        onCloseMobile={() => setMobileSidebarOpen(false)}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <AdminBreadcrumbBar
          activeSection={activeSection}
          onNavigateHome={() => handleSelectSection('tong-quan')}
          onOpenMobileSidebar={() => setMobileSidebarOpen(true)}
        />
        <div className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-8">
          {activeSection === 'tong-quan' && (
            <AdminOverviewPanel range={selectedRange} onSelectRange={setSelectedRange} />
          )}
          {activeSection === 'bao-cao-thong-ke' && (
            <AdminReportsView range={selectedRange} onSelectRange={setSelectedRange} />
          )}
          {activeSection === 'nguoi-dung' && <UserManagementView />}
          {activeSection === 'phien-phong-van' && <SessionInspectorView />}
          {activeSection === 'hang-doi-va-luu-tru' && <QueueStorageView />}
          {activeSection === 'ai-va-chinh-sach' && <AiPolicyView />}
          {activeSection === 'ket-qua-hr' && (
            <AdminHrResultsView
              onNavigateToDrills={() => handleSelectSection('quan-ly-luyen-ngay')}
            />
          )}
          {activeSection === 'nhat-ky-quan-tri' && <AuditLogsView />}
          {activeSection === 'quan-ly-luyen-ngay' && <DrillManagement scope="admin" />}
        </div>
      </div>
    </div>
  );
}
