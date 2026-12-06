import { notFound } from 'next/navigation';
import ProtectedRoute from '@/components/auth/ProtectedRoute';
import { StudyRecheckSetup } from '@/components/features/interview/StudyRecheckSetup';

export default async function RecheckPage({ params, searchParams }: {
  params: Promise<{ profileId: string }>;
  searchParams: Promise<{ task?: string | string[]; item?: string | string[] }>;
}) {
  const [{ profileId }, { task, item }] = await Promise.all([params, searchParams]);
  const taskId = typeof task === 'string' ? Number(task) : 0;
  const checklistItemId = typeof item === 'string' ? Number(item) : 0;
  if (![taskId, checklistItemId].every(id => Number.isSafeInteger(id) && id > 0)) notFound();

  return <ProtectedRoute>
    <StudyRecheckSetup key={`${profileId}/${taskId}/${checklistItemId}`} profileId={profileId} target={{ taskId, checklistItemId }} />
  </ProtectedRoute>;
}
