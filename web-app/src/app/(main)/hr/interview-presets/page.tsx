import type { Metadata } from 'next';
import { RoundSettings } from '@/components/features/hr/presets/RoundSettings';
import { HrPageHeading } from '@/components/features/hr/HrPageHeading';
import styles from '@/components/features/hr/hr-workspace.module.css';

export const metadata: Metadata = { title: 'Cấu hình phỏng vấn' };

export default function InterviewPresetsPage() {
  return <div className={styles.page}>
    <HrPageHeading
      title="Cấu hình phỏng vấn"
      description="Chỉnh sửa 5 mẫu phỏng vấn mặc định và tạo thêm mẫu tùy chỉnh dùng chung trên màn chuẩn bị phỏng vấn."
    />
    <RoundSettings />
  </div>;
}
