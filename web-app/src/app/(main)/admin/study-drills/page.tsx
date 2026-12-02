import ProtectedRoute from '@/components/auth/ProtectedRoute';
import { DrillManagement } from '@/components/features/practice/DrillManagement';

export default function AdminStudyDrills() {
  return <ProtectedRoute requiredRole="ADMIN"><DrillManagement scope="admin" /></ProtectedRoute>;
}
