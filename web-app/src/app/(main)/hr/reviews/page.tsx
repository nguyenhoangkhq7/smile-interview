import type { Metadata } from 'next';
import { CaseQueue } from '@/components/features/hr/live/CaseQueue';
import { CaseReview } from '@/components/features/hr/live/CaseReview';
import { InterviewMonitor } from '@/components/features/hr/interview-monitor/InterviewMonitor';
import { HrPageHeading } from '@/components/features/hr/HrPageHeading';
import styles from '@/components/features/hr/hr-workspace.module.css';

export const metadata: Metadata = { title: 'Kiểm tra hồ sơ & AI — Hiệu chỉnh HR' };

export default async function ReviewsPage({ searchParams }: { searchParams: Promise<{ candidate?: string; view?: string }> }) {
  const { candidate, view } = await searchParams;
  if (candidate && view === 'interview') return <div className={styles.page}>
    <HrPageHeading title="Theo dõi phiên phỏng vấn AI"
      back={{ href: { pathname: '/hr/reviews', query: { candidate } }, label: 'Về hồ sơ' }} />
    <InterviewMonitor key={candidate} profileId={candidate} />
  </div>;
  return <div className={styles.page}>
    <HrPageHeading
      title={candidate ? 'Đánh giá 4 giai đoạn AI của hồ sơ' : 'Kiểm tra hồ sơ & Kết quả AI'}
      back={candidate ? { href: '/hr', label: 'Về danh sách hồ sơ' } : undefined}
    />
    {candidate ? <CaseReview key={candidate} id={candidate} /> : <CaseQueue />}
  </div>;
}
