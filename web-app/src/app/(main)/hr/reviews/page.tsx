import type { Metadata } from 'next';
import { CaseQueue } from '@/components/features/hr/live/CaseQueue';
import { CaseReview } from '@/components/features/hr/live/CaseReview';
import { InterviewMonitor } from '@/components/features/hr/interview-monitor/InterviewMonitor';
import { HrPageHeading } from '@/components/features/hr/HrPageHeading';
import styles from '@/components/features/hr/hr-workspace.module.css';

export const metadata: Metadata = { title: 'Duyệt hồ sơ' };

export default async function ReviewsPage({ searchParams }: { searchParams: Promise<{ candidate?: string; view?: string }> }) {
  const { candidate, view } = await searchParams;
  if (candidate && view === 'interview') return <div className={styles.page}>
    <HrPageHeading title="Theo dõi phỏng vấn"
      back={{ href: { pathname: '/hr/reviews', query: { candidate } }, label: 'Về hồ sơ' }} />
    <InterviewMonitor key={candidate} profileId={candidate} />
  </div>;
  return <div className={styles.page}>
    <HrPageHeading title="Duyệt hồ sơ" back={candidate ? { href: '/hr/reviews', label: 'Về hàng đợi' } : undefined} />
    {candidate ? <CaseReview key={candidate} id={candidate} /> : <CaseQueue />}
  </div>;
}
