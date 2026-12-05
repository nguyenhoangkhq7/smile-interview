import type { Metadata } from 'next';
import { CaseQueue } from '@/components/features/hr/live/CaseQueue';
import { HrPageHeading } from '@/components/features/hr/HrPageHeading';
import styles from '@/components/features/hr/hr-workspace.module.css';

export const metadata: Metadata = { title: 'Kiểm tra hồ sơ & AI — Hiệu chỉnh HR' };

export default function HrPage() {
  return (
    <div className={styles.page}>
      <HrPageHeading
        title="Kiểm tra hồ sơ & Kết quả AI"
        description="Chọn hồ sơ để kiểm tra và chấm điểm (1–5) kèm nhận xét cho 4 giai đoạn AI: Trích xuất skill, Skill Gap, Tạo câu hỏi và Phỏng vấn."
      />
      <CaseQueue />
    </div>
  );
}
