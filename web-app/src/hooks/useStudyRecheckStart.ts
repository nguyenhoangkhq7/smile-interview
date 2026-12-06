'use client';

import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { useRouter } from 'next/navigation';
import { recheckSessionHref, type RecheckRef } from '@/lib/studyRecheck';
import { applicationProfiles } from '@/services/applicationProfiles';
import { evidenceInterview, interviewError, type InterviewStartConfig } from '@/services/evidenceInterview';

interface StartError { message: string; activeHref?: string }

export function useStudyRecheckStart(profileId: string, target: RecheckRef) {
  const router = useRouter();
  const attemptId = useRef<string>(null);
  const locked = useRef(false);
  const mounted = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<StartError>();

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  function openSession(id: string) {
    if (mounted.current) router.replace(recheckSessionHref(id, target));
  }

  async function start(config: InterviewStartConfig) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError(undefined);

    try {
      const id = attemptId.current ?? (await applicationProfiles.newAttempt(profileId)).id;
      attemptId.current = id;
      await evidenceInterview.start(id, config);
      openSession(id);
      return;
    } catch (cause) {
      if (!mounted.current) return;
      if (attemptId.current) {
        const session = await evidenceInterview.get(attemptId.current).catch(() => null);
        const recheck = session?.config.recheck;
        if (session && recheck?.taskId === target.taskId && recheck.checklistItemId === target.checklistItemId) {
          openSession(session.session_id);
          return;
        }
      }
      let nextError: StartError = { message: interviewError(cause) };
      if (axios.isAxiosError(cause) && cause.response?.status === 409) {
        const profile = await applicationProfiles.get(profileId).catch(() => null);
        const active = profile?.attempts.find(attempt => attempt.status === 'In progress');
        if (active) nextError = { message: 'Hồ sơ đang có một lượt phỏng vấn chưa kết thúc.',
          activeHref: active.recheck ? recheckSessionHref(active.id, active.recheck) : `/interview/session/${encodeURIComponent(active.id)}` };
      }
      if (!mounted.current) return;
      setError(nextError);
      setBusy(false);
      locked.current = false;
    }
  }

  return { busy, error, start };
}
