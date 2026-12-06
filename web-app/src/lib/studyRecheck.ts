import type { Assessment, EvidenceSession } from '@/services/evidenceInterview';
import { hasVerifiedStudyCriteria, type StudyChecklistItem, type StudyTask } from '@/components/features/practice/studyPlan';

export type RecheckRef = { taskId: number; checklistItemId: number };

function recheckParams({ taskId, checklistItemId }: RecheckRef) {
  return new URLSearchParams({ task: String(taskId), item: String(checklistItemId) });
}

export function recheckSetupHref(profileId: string, target: RecheckRef) {
  return `/interview/recheck/${encodeURIComponent(profileId)}?${recheckParams(target)}`;
}

export function recheckSessionHref(sessionId: string, target: RecheckRef) {
  return `/interview/session/${encodeURIComponent(sessionId)}?${recheckParams(target)}`;
}

export function canRecheck(item: StudyChecklistItem) {
  return Boolean(item.sourceCriterionId) && (item.recheckState === 'READY' || item.recheckState === 'FOLLOW_UP');
}

export function isRecheckHistory(task: StudyTask) {
  return task.status === 'DONE' && hasVerifiedStudyCriteria(task);
}

export function checklistAnchor(itemId: number) {
  return `checklist-${itemId}`;
}

export function recheckChecklistHref(profileId: string, target: RecheckRef, sessionId?: string) {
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
