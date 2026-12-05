import { useEffect, useRef, useState } from 'react';
import { drillError, drills, type DrillAttempt, type DrillWorkspace } from '@/services/studyDrills';

export function useStudyDrill(url: string, skill: string | null | undefined) {
  const [workspace, setWorkspace] = useState<DrillWorkspace>();
  const [current, setCurrent] = useState<DrillAttempt>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const request = useRef<string | null>(null);
  const lock = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    drills.workspace(url, controller.signal).then(data => {
      if (controller.signal.aborted) return;
      setWorkspace(data);
      setError('');
      setCurrent('currentAttempt' in data ? data.currentAttempt ?? undefined :
        data.attempts.find(a => a.skill === skill && !a.submittedAt && a.review !== 'REJECTED'));
    }).catch(err => { if (!controller.signal.aborted) setError(drillError(err)); });
    return () => controller.abort();
  }, [url, skill, refresh]);
  async function perform(action: () => Promise<DrillAttempt>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      const attempt = await action();
      request.current = null;
      setCurrent(attempt);
      setWorkspace(old => old && ({...old, attempts: [attempt, ...old.attempts.filter(a => a.id !== attempt.id)]}));
    } catch (e) { setError(drillError(e)); }
    finally { lock.current = false; setBusy(false); }
  }
  return {workspace, current, setCurrent, busy, error, reload: () => setRefresh(n=>n+1),
    start: (templateId: number | null) => perform(() => {
      request.current ??= crypto.randomUUID();
      return drills.start(url, templateId, request.current);
    }),
    submit: (choices: number[], reflection: string | null) => perform(() => drills.submit(url, current!.id, choices, reflection)),
  };
}
