import type { Metadata } from 'next';
import { CaseQueue } from '@/components/features/hr/live/CaseQueue';
import { HrPageHeading } from '@/components/features/hr/HrPageHeading';
import styles from '@/components/features/hr/hr-workspace.module.css';

export const metadata: Metadata = { title: 'Không gian tuyển dụng' };

export default function HrPage() {
  return (
    <div className={styles.page}>
      <HrPageHeading title="Không gian tuyển dụng" />
      <CaseQueue />
    </div>
  );
}
