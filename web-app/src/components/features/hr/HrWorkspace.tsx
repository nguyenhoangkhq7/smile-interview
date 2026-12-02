'use client';

import { useHrWorkspace } from '@/hooks/useHrWorkspace';
import { CandidateFilters, CandidateList } from './CandidateList';
import { PositionPicker } from './PositionPicker';

export default function HrWorkspace() {
  const workspace = useHrWorkspace();
  return (
    <>
      <PositionPicker />
      <section aria-labelledby="candidate-title" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="candidate-title" className="text-xl font-semibold">Hồ sơ ứng viên <span className="ml-1 text-base font-normal text-muted-foreground">({workspace.visible.length})</span></h2>
        </div>
        <CandidateFilters query={workspace.query} status={workspace.status} onQuery={workspace.setQuery} onStatus={workspace.setStatus}
          position={workspace.active?.id ?? ''} onPosition={workspace.selectPosition} />
        <CandidateList rows={workspace.visible} onReset={workspace.clearFilters} />
      </section>
    </>
  );
}
