import { useCallback, useEffect, useRef, useState } from 'react';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { studyPlans } from '@/services/studyPlans';

type RecheckError = { itemId: number; message: string };

export function useStudyTaskRechecks(profileId: string, taskId: number, confirmResult: (itemId: number, sessionId: string) => Promise<boolean>) {
  const [returnTarget] = useState(() => typeof window === 'undefined' ? null : {
    anchor: window.location.hash.slice(1),
    sessionId: new URLSearchParams(window.location.search).get('recheck'),
  });
  const [error, setError] = useState<RecheckError>();
  const load = useCallback((signal: AbortSignal) => studyPlans.rechecks(profileId, taskId, signal), [profileId, taskId]);
  const request = usePracticeRequest(load);
  const status = request.state.status;
  const focused = useRef(false);

  useEffect(() => {
    if (!returnTarget?.anchor.startsWith('checklist-') || status === 'loading' || focused.current) return;
    const criterion = document.getElementById(returnTarget.anchor);
    const requestedResult = returnTarget.sessionId && criterion?.querySelector<HTMLElement>(
      `[data-recheck-result="${CSS.escape(returnTarget.sessionId)}"]`,
    );
    const element = requestedResult || criterion?.querySelector<HTMLElement>('[data-recheck-result]') || criterion;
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

  return { confirm, error, returnTarget, request };
}
