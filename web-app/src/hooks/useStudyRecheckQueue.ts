'use client';

import { useState, useTransition } from 'react';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';
import type { StudyTask } from '@/components/features/practice/studyPlan';
import { canRecheck, recheckSessionHref, recheckSetupHref, type RecheckRef } from '@/lib/studyRecheck';
import type { InterviewAttempt } from '@/services/applicationProfiles';

type QueuedRecheck = RecheckRef & { afterAttempt: number };
type Queue = {
  targets: (RecheckRef & { afterAttempt?: number })[];
  active?: { target: RecheckRef; sessionId: string };
};
const emptyQueue: Queue = { targets: [] };

function readQueue(key: string): Queue {
  if (typeof window === 'undefined') return emptyQueue;
  try {
    const raw = window.sessionStorage.getItem(key);
    return raw ? JSON.parse(raw) as Queue : emptyQueue;
  } catch {
    return emptyQueue;
  }
}

export function useStudyRecheckQueue(profileId: string, tasks: readonly StudyTask[], attempts: readonly InterviewAttempt[]) {
  const key = `study-recheck:${profileId}`;
  const router = useRouter();
  const [starting, navigate] = useTransition();
  const latestByItem = new Map<number, number>();
  for (const attempt of attempts) {
    if (!attempt.recheck || attempt.status === 'Not started') continue;
    const itemId = attempt.recheck.checklistItemId;
    latestByItem.set(itemId, Math.max(latestByItem.get(itemId) ?? 0, attempt.number));
  }
  const activeAttempt = attempts.find(attempt => attempt.status === 'In progress' && attempt.recheck);
  const active = activeAttempt?.recheck && { sessionId: activeAttempt.id, target: activeAttempt.recheck };
  const [targets, setTargets] = useState<QueuedRecheck[]>(() => {
    const saved = readQueue(key);
    const prepared = saved.active;
    const restorePrepared = prepared && attempts.some(attempt => attempt.id === prepared.sessionId && attempt.status === 'Not started');
    const selected: Queue['targets'] = restorePrepared && !saved.targets.some(target => target.checklistItemId === prepared.target.checklistItemId)
      ? [prepared.target, ...saved.targets] : saved.targets;
    return selected.map(({ taskId, checklistItemId, afterAttempt }) => ({ taskId, checklistItemId,
      afterAttempt: afterAttempt ?? latestByItem.get(checklistItemId) ?? 0 }));
  });
  const eligible = tasks.flatMap(task => task.status === 'DONE' ? [] : task.checklist.filter(canRecheck).map(item => ({
    taskId: task.id, checklistItemId: item.id, title: task.title, followUp: item.recheckState === 'FOLLOW_UP',
  })));
  const waiting = targets.filter(target => target.checklistItemId !== active?.target.checklistItemId
    && (latestByItem.get(target.checklistItemId) ?? 0) <= target.afterAttempt
    && eligible.some(item => item.checklistItemId === target.checklistItemId));

  function saveQueue(next: QueuedRecheck[]) {
    setTargets(next);
    try {
      window.sessionStorage.setItem(key, JSON.stringify({ targets: next }));
    } catch {
      toast.error('Trình duyệt không lưu được hàng đợi kiểm chứng khi chuyển trang.');
    }
  }

  function toggle(target: RecheckRef) {
    const selected = waiting.some(item => item.checklistItemId === target.checklistItemId);
    saveQueue(selected ? waiting.filter(item => item.checklistItemId !== target.checklistItemId)
      : [...waiting, { taskId: target.taskId, checklistItemId: target.checklistItemId,
        afterAttempt: latestByItem.get(target.checklistItemId) ?? 0 }]);
  }

  function start(target = active?.target ?? waiting[0]) {
    if (!target || starting) return;
    if (active && target.checklistItemId !== active.target.checklistItemId) {
      toast.error('Hãy tiếp tục phiên đang mở trước khi kiểm chứng thẻ khác.');
      return;
    }
    saveQueue(waiting);
    navigate(() => router.push(active ? recheckSessionHref(active.sessionId, active.target) : recheckSetupHref(profileId, target)));
  }

  return { active, eligible, waiting, starting, toggle, start, clearWaiting: () => saveQueue([]) };
}
