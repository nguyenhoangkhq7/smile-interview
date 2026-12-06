'use client';

import Link from 'next/link';
import { useStudyRecheckStart } from '@/hooks/useStudyRecheckStart';
import type { RecheckRef } from '@/lib/studyRecheck';
import { EvidenceSetup } from './EvidenceSetup';

export function StudyRecheckSetup({ profileId, target }: { profileId: string; target: RecheckRef }) {
  const { busy, error, start } = useStudyRecheckStart(profileId, target);
  return <main className="mx-auto w-full max-w-6xl space-y-4 px-4 py-5 sm:px-6">
    {error && <div role="alert" className="space-y-2 rounded border border-destructive/30 p-4 text-sm">
      <p>{error.message}</p>
      {error.activeHref && <Link className="underline" href={error.activeHref}>Tiếp tục phiên đang mở</Link>}
    </div>}
    <EvidenceSetup busy={busy} profileId={profileId} target={target} onStart={config => void start(config)} />
  </main>;
}
