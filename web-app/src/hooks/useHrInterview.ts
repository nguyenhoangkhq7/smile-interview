'use client';

import { useEffect, useState } from 'react';
import { isAxiosError } from 'axios';
import { readHrInterview, type InterviewSnapshot } from '@/services/hrInterview';

const LIVE_INTERVAL = 1_000;
const HIDDEN_INTERVAL = 10_000;
const RETRY_INTERVAL = 3_000;
const TERMINAL_STATUSES = new Set(['COMPLETED', 'STOPPED_EARLY', 'CANCELLED']);
type Connection = 'connecting' | 'connected' | 'reconnecting' | 'unavailable';

export function useHrInterview(profileId: string) {
  const [snapshot, setSnapshot] = useState<InterviewSnapshot>();
  const [connection, setConnection] = useState<Connection>('connecting');
  const [retryCount, setRetryCount] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let revision: string | undefined;
    let timer: ReturnType<typeof setTimeout>;
    let polling = false;
    let unavailable = false;
    let finished = false;

    async function refresh() {
      if (polling || unavailable || finished || controller.signal.aborted) return;
      polling = true;
      let delay = LIVE_INTERVAL;
      try {
        const next = await readHrInterview(profileId, revision, controller.signal);
        if (controller.signal.aborted) return;
        if (next) {
          revision = next.revision;
          setSnapshot(next);
          if (next.interview && TERMINAL_STATUSES.has(next.interview.status)) {
            finished = true;
          }
        }
        setConnection('connected');
      } catch (error) {
        if (controller.signal.aborted) return;
        const status = isAxiosError(error) ? error.response?.status : undefined;
        unavailable = status === 401 || status === 403 || status === 404;
        if (unavailable) setSnapshot(undefined);
        setConnection(unavailable ? 'unavailable' : 'reconnecting');
        delay = RETRY_INTERVAL;
      } finally {
        polling = false;
        if (!unavailable && !finished && !controller.signal.aborted) {
          timer = setTimeout(refresh, document.hidden ? HIDDEN_INTERVAL : delay);
        }
      }
    }

    function resume() {
      if (document.hidden || finished) return;
      clearTimeout(timer);
      void refresh();
    }
    document.addEventListener('visibilitychange', resume);
    void refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', resume);
    };
  }, [profileId, retryCount]);

  return { snapshot, connection, retry: () => setRetryCount((n) => n + 1) };
}
