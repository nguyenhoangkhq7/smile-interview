import type { Metadata } from 'next';
import { CaseComparison } from '@/components/features/hr/live/CaseComparison';
import { CaseQueue } from '@/components/features/hr/live/CaseQueue';
import { HrPageHeading } from '@/components/features/hr/HrPageHeading';
import styles from '@/components/features/hr/hr-workspace.module.css';

export const metadata: Metadata = { title: 'So sánh tiêu chí' };

export default async function CompareCriteriaPage({ searchParams }: { searchParams: Promise<{ candidate?: string }> }) {
  const { candidate } = await searchParams;
  return <div className={styles.page}>
    <HrPageHeading title="So sánh tiêu chí" description="Đối chiếu bản nháp với bản áp dụng trên cùng hồ sơ CV/JD đã phân tích."
      back={candidate ? { href: { pathname: '/hr/reviews', query: { candidate } }, label: 'Về hồ sơ' } : undefined} />
    {candidate ? <CaseComparison key={candidate} id={candidate} /> : <CaseQueue target="/hr/compare-criteria" />}
  </div>;
}
