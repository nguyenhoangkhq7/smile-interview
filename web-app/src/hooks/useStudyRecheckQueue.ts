'use client';

import { useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';
import type { StudyTask } from '@/components/features/practice/studyPlan';
import { canRecheck, recheckSessionHref, type RecheckRef } from '@/lib/studyRecheck';
import { applicationProfiles, type InterviewAttempt } from '@/services/applicationProfiles';
import { interviewError } from '@/services/evidenceInterview';

type Queue = { targets: RecheckRef[]; active?: { target: RecheckRef; sessionId: string } };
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
  const [queue, setQueue] = useState(() => readQueue(key));
  const [starting, setStarting] = useState(false);
  const locked = useRef(false);
  const activeAttempt = attempts.find(attempt => attempt.id === queue.active?.sessionId);
  const returnedSession = typeof window === 'undefined' ? null : new URLSearchParams(window.location.search).get('recheck');
  const returned = Boolean(returnedSession && returnedSession === queue.active?.sessionId);
  const finished = activeAttempt && activeAttempt.status !== 'Not started' && activeAttempt.status !== 'In progress';
  const active = returned || finished ? undefined : queue.active;
  const eligible = tasks.flatMap(task => task.status === 'DONE' ? [] : task.checklist.filter(canRecheck).map(item => ({
    taskId: task.id, checklistItemId: item.id, title: task.title, followUp: item.recheckState === 'FOLLOW_UP',
  })));
  const waiting = queue.targets.filter(target => eligible.some(item => item.checklistItemId === target.checklistItemId));

  function saveQueue(next: Queue) {
    setQueue(next);
    try {
      window.sessionStorage.setItem(key, JSON.stringify(next));
    } catch {
      toast.error('Trình duyệt không lưu được hàng đợi kiểm chứng khi chuyển trang.');
    }
  }

  function toggle(target: RecheckRef) {
    const selected = waiting.some(item => item.checklistItemId === target.checklistItemId);
    saveQueue({ active, targets: selected ? waiting.filter(item => item.checklistItemId !== target.checklistItemId) : [...waiting, target] });
  }

  async function start(target = active?.target ?? waiting[0]) {
    if (!target || locked.current) return;
    if (active) {
      if (target.checklistItemId !== active.target.checklistItemId) {
        toast.error('Hãy tiếp tục phiên đang mở trước khi kiểm chứng thẻ khác.');
        return;
      }
      router.push(recheckSessionHref(active.sessionId, active.target));
      return;
    }
    locked.current = true;
    setStarting(true);
    try {
      const attempt = await applicationProfiles.newAttempt(profileId);
      saveQueue({ active: { sessionId: attempt.id, target }, targets: waiting.filter(item => item.checklistItemId !== target.checklistItemId) });
      router.push(recheckSessionHref(attempt.id, target));
    } catch (error) {
      toast.error(interviewError(error));
    } finally {
      locked.current = false;
      setStarting(false);
    }
  }

  const discardPrepared = active && activeAttempt?.status === 'Not started'
    ? () => saveQueue({ targets: waiting }) : undefined;
  return { active, eligible, waiting, starting, toggle, start, discardPrepared };
}
