import type { Metadata } from 'next';
import ProtectedRoute from '@/components/auth/ProtectedRoute';
import { ProfileView } from '@/components/features/profile/ProfileView';

export const metadata: Metadata = {
  title: 'Hồ sơ cá nhân',
};

export default function ProfilePage() {
  return (
    <div className="min-h-page">
      <ProtectedRoute>
        <ProfileView />
      </ProtectedRoute>
    </div>
  );
}
