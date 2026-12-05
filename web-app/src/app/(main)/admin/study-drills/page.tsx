import type { Metadata } from 'next';
import ProtectedRoute from '@/components/auth/ProtectedRoute';
import { AdminDashboardView } from '@/components/features/admin';

export const metadata: Metadata = {
  title: 'Quản lý Luyện ngay — Bảng Điều Phối Admin',
  description:
    'Ngân hàng câu hỏi trắc nghiệm ngắn theo kỹ năng JD cho ứng viên ôn tập nhanh trên Smile Interview.',
};

export default function AdminStudyDrills() {
  return (
    <ProtectedRoute requiredRole="ADMIN">
      <AdminDashboardView initialSection="quan-ly-luyen-ngay" />
    </ProtectedRoute>
  );
}
