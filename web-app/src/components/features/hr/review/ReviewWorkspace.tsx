'use client';

import { useState } from 'react';
import Link from 'next/link';
import { ChevronRight } from 'lucide-react';
import { useHrReviews } from '@/hooks/useHrReviews';
import { useHrCriteriaDraft } from '@/hooks/useHrPosition';
import { cn } from '@/lib/utils';
import { candidates, positions, type Candidate } from '../data/sampleRecruitment';
import { samplePosition } from '../position/sample';
import { ReviewDecision } from './ReviewDecision';
import { ReviewEvidence } from './ReviewEvidence';

function ReviewDetail({ candidate }: { candidate: Candidate }) {
  const position = positions.find(item => item.id === candidate.position)!;
  const { entry } = useHrCriteriaDraft(position);
  const sample = samplePosition(position, candidate);
  return <div className="min-w-0 space-y-4">
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <div><h2 className="text-xl font-semibold">{candidate.name}</h2><p className="text-sm text-muted-foreground">{position.title}</p></div>
      <Link href={{ pathname: '/hr/' + candidate.position, query: { candidate: candidate.id } }}
        className="text-sm font-medium underline underline-offset-4">Xem hồ sơ CV/JD</Link>
    </div>
    <ReviewEvidence rows={entry.draft.rows} sample={sample} />
    <ReviewDecision candidateId={candidate.id} />
  </div>;
}

export function ReviewWorkspace({ initialId }: { initialId?: string }) {
  const [selectedId, select] = useState(initialId ?? candidates[0].id);
  const [filter, setFilter] = useState('all');
  const reviews = useHrReviews(state => state.byCandidate);
  const visible = candidates.filter(candidate => filter === 'all' ||
    (filter === 'open' ? !reviews[candidate.id]?.decision : !!reviews[candidate.id]?.decision));
  const selected = visible.find(candidate => candidate.id === selectedId) ?? visible[0];
  return <div className="grid gap-5 lg:grid-cols-[minmax(12rem,16rem)_minmax(0,1fr)]">
    <div className="h-fit space-y-3 rounded-xl border bg-card p-3">
      <label className="grid gap-1.5 text-sm">Hàng đợi hồ sơ
        <select value={filter} onChange={event => setFilter(event.target.value)} className="h-9 rounded-lg border bg-background px-2">
          <option value="all">Tất cả hồ sơ</option><option value="open">Chưa có quyết định</option><option value="done">Đã có quyết định</option>
        </select>
      </label>
      <ul className="space-y-1">{visible.map(candidate => {
        const review = reviews[candidate.id];
        return <li key={candidate.id}><button type="button" aria-pressed={selected?.id === candidate.id}
          onClick={() => select(candidate.id)} className={cn('flex w-full items-center justify-between gap-2 rounded-lg p-2 text-left hover:bg-muted',
            selected?.id === candidate.id && 'bg-accent ring-1 ring-primary/30')}>
          <span className="min-w-0"><span className="block text-sm font-medium">{candidate.name}</span>
            <span className="block text-xs text-muted-foreground">{review?.decision?.value ?? (review?.assignee || 'Chưa phân công')}</span></span>
          <ChevronRight size={14} className="shrink-0" aria-hidden="true" />
        </button></li>;
      })}</ul>
      {!visible.length && <p className="text-sm text-muted-foreground">Không có hồ sơ trong nhóm này.</p>}
    </div>
    {selected && <ReviewDetail key={selected.id} candidate={selected} />}
  </div>;
}
