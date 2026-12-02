import type { Metadata } from 'next';
import { RoundSettings } from '@/components/features/hr/presets/RoundSettings';
import { HrPageHeading } from '@/components/features/hr/HrPageHeading';
import styles from '@/components/features/hr/hr-workspace.module.css';

export const metadata: Metadata = { title: 'Mẫu vòng phỏng vấn' };

export default function InterviewPresetsPage() {
  return <div className={styles.page}>
    <HrPageHeading title="Mẫu vòng phỏng vấn" description="Cấu hình 5 mẫu dùng chung trên màn chuẩn bị phỏng vấn." />
    <RoundSettings />
  </div>;
}
