import { useEffect, useState } from 'react';
import { applicationProfiles, type CurrentCompetency } from '@/services/applicationProfiles';

// A new profile can be returned before its background blueprint job finishes.
const CHECK_DELAYS_MS = [3000, 5000, 8000, 12000, 15000, 15000, 15000, 15000, 15000, 15000];

type Result =
  | { status: 'loading' | 'waiting' | 'timeout' | 'error' }
  | { status: 'ready'; data: CurrentCompetency };

export function useInterviewCompetency(profileId?: string | null) {
  const [state, setState] = useState<Result>({ status: 'loading' });
  const [attemptKey, setAttemptKey] = useState({ prepare: false });

  useEffect(() => {
    if (!profileId) return;
    const request = new AbortController();
    const { signal } = request;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;

    const check = async () => {
      try {
        if (attempt === 0 && attemptKey.prepare) await applicationProfiles.retryBlueprint(profileId, signal);
        if (signal.aborted) return;
        const data = await applicationProfiles.competency(profileId, signal);
        if (signal.aborted) return;
        if (data.skills.some(skill => skill.objectives.length > 0)) {
          setState({ status: 'ready', data });
          return;
        }
        const delay = CHECK_DELAYS_MS[attempt++];
        setState({ status: delay ? 'waiting' : 'timeout' });
        if (delay) timer = setTimeout(check, delay);
      } catch {
        if (!signal.aborted) setState({ status: 'error' });
      }
    };

    void check();
    return () => {
      request.abort();
      clearTimeout(timer);
    };
  }, [profileId, attemptKey]);

  function retry() {
    setState({ status: 'loading' });
    setAttemptKey({ prepare: state.status === 'timeout' });
  }

  return { state, retry };
}
