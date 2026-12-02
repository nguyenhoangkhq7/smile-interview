import { ChevronRight, Search } from 'lucide-react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { positions, statusLabels, type Candidate, type CandidateStatus } from './data/sampleRecruitment';

interface FilterProps {
  position: string;
  onPosition: (position: (typeof positions)[number]['id'] | null) => void;
  query: string;
  status: CandidateStatus | '';
  onQuery: (query: string) => void;
  onStatus: (status: CandidateStatus | '') => void;
}

export function CandidateFilters({ query, status, position, onQuery, onStatus, onPosition }: FilterProps) {
  return (
    <div className="flex flex-col gap-2 sm:flex-row">
      <label className="relative flex-1 sm:max-w-sm">
        <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
        <Input aria-label="Tìm hồ sơ" placeholder="Tìm tên, vị trí hoặc tên CV…" className="h-10 pl-9"
          value={query} onChange={event => onQuery(event.target.value)} />
      </label>
      <select aria-label="Lọc theo vị trí" value={position}
        onChange={event => onPosition(positions.find(item => item.id === event.target.value)?.id ?? null)}
        className="h-10 rounded-lg border bg-card px-3 text-sm">
        <option value="">Tất cả vị trí</option>
        {positions.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
      </select>
      <select aria-label="Trạng thái hồ sơ" value={status} onChange={event => onStatus(event.target.value as FilterProps['status'])}
        className="h-10 rounded-lg border bg-card px-3 text-sm">
        <option value="">Tất cả trạng thái</option>
        {Object.entries(statusLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
    </div>
  );
}

const statusColors: Record<CandidateStatus, string> = {
  analyzing: 'bg-accent text-foreground',
  ready: 'bg-brand-green-light text-brand-green',
  verify: 'bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200',
  invited: 'bg-muted text-muted-foreground',
};

function CandidateRow({ candidate }: { candidate: Candidate }) {
  const position = positions.find(item => item.id === candidate.position);
  return (
    <li>
      <Link href={{ pathname: '/hr/' + candidate.position, query: { candidate: candidate.id } }} className="grid w-full grid-cols-[1fr_auto] items-center gap-x-3 gap-y-2 px-4 py-3.5 text-left hover:bg-muted/50 focus-visible:outline-inset sm:grid-cols-[minmax(0,1fr)_11rem_5rem_1rem] sm:px-5">
        <span className="min-w-0">
          <span className="block font-semibold">{candidate.name}</span>
          <span className="block text-sm text-muted-foreground">{position?.title}</span>
        </span>
        <span className={`row-start-2 w-fit rounded-md px-2 py-1 text-xs font-medium sm:row-auto ${statusColors[candidate.status]}`}>{statusLabels[candidate.status]}</span>
        <span className="col-start-2 row-start-1 text-right text-sm font-semibold tabular-nums sm:col-auto sm:row-auto">
          <span className="sr-only">Độ khớp </span>{candidate.score.toLocaleString('vi-VN')}%
        </span>
        <ChevronRight aria-hidden="true" size={16} className="justify-self-end text-muted-foreground" />
      </Link>
    </li>
  );
}

interface ListProps {
  rows: Candidate[];
  onReset: () => void;
}

export function CandidateList({ rows, onReset }: ListProps) {
  if (!rows.length) return (
    <div className="space-y-3 rounded-xl border bg-card p-8 text-center">
      <p>Không tìm thấy hồ sơ phù hợp.</p>
      <Button variant="outline" onClick={onReset}>Xóa bộ lọc</Button>
    </div>
  );
  return (
    <div className="overflow-hidden rounded-xl border bg-card">
      <div aria-hidden="true" className="hidden items-center gap-3 border-b bg-muted/50 px-5 py-2.5 text-xs font-medium text-muted-foreground sm:grid sm:grid-cols-[minmax(0,1fr)_11rem_5rem_1rem]">
        <span>Ứng viên / Vị trí</span><span>Trạng thái</span><span className="text-right">Độ khớp</span>
      </div>
      <ul className="divide-y">
        {rows.map(candidate => <CandidateRow key={candidate.id} candidate={candidate} />)}
      </ul>
    </div>
  );
}
