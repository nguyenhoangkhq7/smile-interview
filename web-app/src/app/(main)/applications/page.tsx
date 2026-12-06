'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowRight, BriefcaseBusiness, Plus, SlidersHorizontal, Trash2 } from 'lucide-react';
import ProtectedRoute from '@/components/auth/ProtectedRoute';
import { Button, buttonVariants } from '@/components/ui/button';
import { ListPageFilters, ListPageHeader, ListPageLayout } from '@/components/ui/list-page';
import { EmptyState } from '@/components/ui/empty-state';
import { Skeleton } from '@/components/ui/skeleton';
import { ApplicationProfile, applicationProfiles } from '@/services/applicationProfiles';
import { interviewError } from '@/services/evidenceInterview';
import { activeAttempt, finishedAttempt, searchText } from '@/components/features/applications/applicationUi';
import { ApplicationFolderCard } from '@/components/features/applications/ApplicationFolderCard';

type Filter = 'all' | 'active' | 'ready' | 'results';
const filters: { value: Filter; label: string }[] = [
  { value: 'all', label: 'Tất cả' }, { value: 'active', label: 'Đang phỏng vấn' },
  { value: 'ready', label: 'Chưa bắt đầu' }, { value: 'results', label: 'Đã có kết quả' },
];

function Profiles() {
  const [profiles, setProfiles] = useState<ApplicationProfile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const load = useCallback(async () => {
    setLoading(true); setError('');
    try { setProfiles(await applicationProfiles.list()); }
    catch (cause) { setError(interviewError(cause)); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  const filtered = profiles.filter(profile => {
    const active = activeAttempt(profile.attempts);
    const matches = filter === 'all' || (filter === 'active' && active?.status === 'In progress')
      || (filter === 'ready' && active?.status === 'Not started')
      || (filter === 'results' && profile.attempts.some(a => finishedAttempt(a) && a.answeredCount > 0));
    return matches && searchText([profile.title, profile.company, profile.roleTitle].filter(Boolean).join(' ')).includes(searchText(query.trim()));
  });

  return <ListPageLayout>
    <ListPageHeader
      title="Hồ sơ ứng tuyển"
      description="Chuẩn bị cho từng vị trí. Phỏng vấn nhiều lượt và theo dõi kết quả trong cùng một hồ sơ."
      actions={<>
        <Link className={buttonVariants({ variant: 'outline' })} href="/applications/trash"><Trash2 size={15} />Thùng rác</Link>
        <Link className={buttonVariants({ variant: profiles.length > 0 ? 'default' : 'outline' })} href="/interview/new"><Plus size={16} />Tạo hồ sơ ứng tuyển</Link>
      </>}
    />

    {error && <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-destructive/20 bg-destructive/5 p-4 text-sm"><p>{error}</p><Button variant="outline" onClick={() => void load()}>Thử lại</Button></div>}

    {profiles.length > 0 && <ListPageFilters
      label="Tìm và lọc hồ sơ"
      resultCount={`${filtered.length} hồ sơ`}
      search={{ label: 'Tìm hồ sơ ứng tuyển', value: query, onChange: setQuery }}
      filter={{ label: 'Lọc trạng thái hồ sơ', value: filter, options: filters, onChange: setFilter }}
    />}

    {loading && !profiles.length && <div role="status" aria-label="Đang tải hồ sơ" className="grid gap-4 md:grid-cols-2">{[0, 1, 2, 3].map(item => <div key={item} className="h-56 rounded-2xl border border-border-subtle bg-surface p-6"><Skeleton className="mb-5 h-5 w-2/3" /><Skeleton className="mb-3 h-3 w-1/2" /><Skeleton className="h-3 w-4/5" /></div>)}</div>}

    {!loading && !error && !profiles.length && <EmptyState className="rounded-2xl bg-surface px-6 py-14 sm:py-20">
      <div className="mx-auto mb-5 flex size-14 items-center justify-center rounded-2xl bg-brand-orange/8 text-brand-orange"><BriefcaseBusiness size={26} /></div>
      <h2 className="text-xl font-semibold text-text-primary">Bạn đang chuẩn bị ứng tuyển ở đâu?</h2>
      <p className="mx-auto mt-3 max-w-md text-sm leading-6 text-muted-foreground">Bắt đầu với CV và mô tả công việc. Mỗi hồ sơ sẽ lưu bản phân tích và các lượt phỏng vấn của bạn.</p>
      <Link className={`${buttonVariants()} mt-6`} href="/interview/new">Tạo hồ sơ đầu tiên<ArrowRight size={16} /></Link>
      <div className="mx-auto mt-10 grid max-w-lg gap-4 border-t pt-6 text-left text-sm sm:grid-cols-3">{['Chọn CV & JD', 'Phỏng vấn', 'Xem kết quả'].map((label, index) => <p className="flex items-center gap-2 text-muted-foreground" key={label}><span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold text-foreground">{index + 1}</span>{label}</p>)}</div>
    </EmptyState>}

    {profiles.length > 0 && !filtered.length && <EmptyState className="rounded-2xl py-14"><SlidersHorizontal className="mx-auto mb-3 text-muted-foreground" size={24} /><h2 className="font-semibold text-text-primary">Không tìm thấy hồ sơ phù hợp</h2><p className="mt-2 text-sm text-muted-foreground">Thử tên vị trí khác hoặc bỏ bộ lọc.</p><Button variant="outline" className="mt-5" onClick={() => { setQuery(''); setFilter('all'); }}>Xóa bộ lọc</Button></EmptyState>}

    <div className="grid gap-5 md:grid-cols-2">{filtered.map((profile, index) => (
      <ApplicationFolderCard key={profile.id} profile={profile} index={index} />
    ))}</div>
  </ListPageLayout>;
}

export default function ApplicationsPage() {
  return (
    <div className="min-h-page">
      <ProtectedRoute>
        <Profiles />
      </ProtectedRoute>
    </div>
  );
}
