import { useCallback, useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import axios from 'axios';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { recheckSessionHref } from '@/lib/studyRecheck';
import { applicationProfiles } from '@/services/applicationProfiles';
import { interviewError } from '@/services/evidenceInterview';
import { studyPlans } from '@/services/studyPlans';

type RecheckError = { itemId: number; message: string; activeSession?: string };

function useLegacyRecheckStart(profileId: string, taskId: number, setError: (error?: RecheckError) => void) {
  const router = useRouter();
  const [starting, setStarting] = useState<number>();
  const startingRef = useRef(false);

  async function start(itemId: number) {
    if (startingRef.current) return;
    startingRef.current = true;
    setStarting(itemId);
    setError(undefined);
    try {
      const attempt = await applicationProfiles.newAttempt(profileId);
      router.push(recheckSessionHref(attempt.id, { taskId, checklistItemId: itemId }));
    } catch (cause) {
      if (axios.isAxiosError(cause) && cause.response?.status === 409) {
        const profile = await applicationProfiles.get(profileId).catch(() => null);
        setError({ itemId, message: 'Hồ sơ đang có một lượt phỏng vấn chưa kết thúc.',
          activeSession: profile?.attempts.find(attempt => attempt.status === 'In progress')?.id });
      } else setError({ itemId, message: interviewError(cause) });
    } finally {
      startingRef.current = false;
      setStarting(undefined);
    }
  }

  return { start, starting };
}

export function useStudyTaskRechecks(profileId: string, taskId: number, confirmResult: (itemId: number, sessionId: string) => Promise<boolean>) {
  const [returnTarget] = useState(() => typeof window === 'undefined' ? null : {
    anchor: window.location.hash.slice(1),
    sessionId: new URLSearchParams(window.location.search).get('recheck'),
  });
  const [error, setError] = useState<RecheckError>();
  const legacy = useLegacyRecheckStart(profileId, taskId, setError);
  const load = useCallback((signal: AbortSignal) => studyPlans.rechecks(profileId, taskId, signal), [profileId, taskId]);
  const request = usePracticeRequest(load);
  const status = request.state.status;
  const focused = useRef(false);

  useEffect(() => {
    if (!returnTarget?.anchor.startsWith('checklist-') || status === 'loading' || focused.current) return;
    const element = document.getElementById(returnTarget.anchor);
    if (!element) return;
    const frame = window.requestAnimationFrame(() => {
      focused.current = true;
      element.focus({ preventScroll: true });
      element.scrollIntoView({ block: 'start' });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [returnTarget, status]);

  async function confirm(itemId: number, sessionId: string) {
    setError(undefined);
    if (await confirmResult(itemId, sessionId)) return;
    setError({ itemId, message: 'Chưa xác nhận được tiêu chí. Hãy xem lại kết quả kiểm chứng mới nhất.' });
    request.retry();
  }

  return { ...legacy, confirm, error, returnTarget, request };
}
