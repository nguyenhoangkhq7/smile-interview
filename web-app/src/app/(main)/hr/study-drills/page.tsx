import type { Metadata } from 'next';
import { DrillManagement } from '@/components/features/practice/DrillManagement';

export const metadata: Metadata = {
  title: 'Ngân hàng Luyện ngay — Hiệu chỉnh HR',
  description: 'Biên soạn và hiệu chỉnh câu hỏi ôn tập thực tế theo kỹ năng JD.',
};

export default function HrStudyDrills() {
  return <DrillManagement scope="hr" />;
}
