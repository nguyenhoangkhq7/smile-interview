import type { Assessment, EvidenceSession } from '@/services/evidenceInterview';
import type { StudyTask } from '@/components/features/practice/studyPlan';

export function checklistAnchor(itemId: number) {
  return `checklist-${itemId}`;
}

export function recheckChecklistHref(profileId: string, target: { taskId: number; checklistItemId: number }, sessionId?: string) {
  const params = new URLSearchParams({ task: String(target.taskId) });
  if (sessionId) params.set('recheck', sessionId);
  return `/practice/${encodeURIComponent(profileId)}?${params}#${checklistAnchor(target.checklistItemId)}`;
}

export function finishedRecheckHref(session: EvidenceSession | null, profileId?: string | null) {
  if (!session?.is_finished || !session.config.recheck || !profileId) return null;
  return recheckChecklistHref(profileId, session.config.recheck, session.session_id);
}

export function passedRecheck(assessment: Assessment) {
  return assessment === 'DEMONSTRATED_AT_TARGET' || assessment === 'DEMONSTRATED_ABOVE_TARGET';
}

export function hasOpenVerificationCriteria(task: Pick<StudyTask, 'checklist'>) {
  return task.checklist.some(item => item.sourceCriterionId && !item.isCompleted);
}
