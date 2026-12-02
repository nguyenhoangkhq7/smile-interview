import { useState } from 'react';
import { searchText } from '@/components/features/applications/applicationUi';
import { candidates, positions, type CandidateStatus, type Position } from '@/components/features/hr/data/sampleRecruitment';

export function useHrWorkspace() {
  const [selected, selectPosition] = useState<Position['id'] | null>(null);
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState<CandidateStatus | ''>('');
  const active = positions.find(position => position.id === selected);
  const term = searchText(query.trim());
  const visible = candidates.filter(candidate => {
    const title = positions.find(position => position.id === candidate.position)?.title ?? '';
    return (!selected || selected === candidate.position)
      && (!status || status === candidate.status)
      && searchText([candidate.name, candidate.file, title].join(' ')).includes(term);
  });

  function clearFilters() {
    selectPosition(null);
    setStatus('');
    setQuery('');
  }

  return { active, selectPosition, query, setQuery, status, setStatus, visible, clearFilters };
}
