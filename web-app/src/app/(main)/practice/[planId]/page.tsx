import ProtectedRoute from '@/components/auth/ProtectedRoute';
import { PracticePlanDetail } from '@/components/features/practice/PracticeProfileContent';
import styles from '@/components/features/practice/practice.module.css';

export default async function PracticePlanPage({ params }: { params: Promise<{ planId: string }> }) {
  const { planId: profileId } = await params;

  return (
    <ProtectedRoute>
      <div className={`${styles.surface} ${styles.planDetail} min-h-[calc(100dvh-var(--site-navbar-min-height))] px-3 py-3 sm:px-5 lg:px-6`}>
        <PracticePlanDetail key={profileId} profileId={profileId} />
      </div>
    </ProtectedRoute>
  );
}
