import type { Metadata } from 'next';
import ProtectedRoute from '@/components/auth/ProtectedRoute';
import { PracticeHeading } from '@/components/features/practice/PracticeOverview';
import { PracticeProfilesContent } from '@/components/features/practice/PracticeProfileContent';
import { PracticePlanCreateDialog } from '@/components/features/practice/PracticePlanCreateDialog';
import styles from '@/components/features/practice/practice.module.css';

export const metadata: Metadata = {
  title: 'Ôn tập | Smile Interview',
};

export default function PracticePage() {
  return (
    <div className={`${styles.surface} min-h-page`}>
      <ProtectedRoute>
        <div className="mx-auto max-w-7xl space-y-6 px-4 py-7 sm:px-6 sm:py-9 lg:px-12">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
            <PracticeHeading />
            <PracticePlanCreateDialog />
          </div>
          <PracticeProfilesContent />
        </div>
      </ProtectedRoute>
    </div>
  );
}
