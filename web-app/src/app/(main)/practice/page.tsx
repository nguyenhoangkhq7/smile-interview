import type { Metadata } from 'next';
import ProtectedRoute from '@/components/auth/ProtectedRoute';
import { PracticeProfilesContent } from '@/components/features/practice/PracticeProfileContent';
import { PracticePlanCreateDialog } from '@/components/features/practice/PracticePlanCreateDialog';
import { ListPageHeader, ListPageLayout } from '@/components/ui/list-page';
import styles from '@/components/features/practice/practice.module.css';

export const metadata: Metadata = {
  title: 'Ôn tập | Smile Interview',
};

export default function PracticePage() {
  return (
    <div className={`${styles.surface} min-h-page`}>
      <ProtectedRoute>
        <ListPageLayout>
          <ListPageHeader
            title="Kế hoạch ôn tập"
            description="Tạo kế hoạch ôn các kỹ năng trong mô tả công việc (JD)."
            actions={<PracticePlanCreateDialog />}
          />
          <PracticeProfilesContent />
        </ListPageLayout>
      </ProtectedRoute>
    </div>
  );
}
