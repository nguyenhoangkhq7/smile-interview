import type { ReactNode } from 'react';
import ProtectedRoute from '@/components/auth/ProtectedRoute';
import { HrShell } from '@/components/features/hr/HrShell';

export default function HrLayout({ children }: { children: ReactNode }) {
  return <ProtectedRoute requiredRole="HR"><HrShell>{children}</HrShell></ProtectedRoute>;
}
