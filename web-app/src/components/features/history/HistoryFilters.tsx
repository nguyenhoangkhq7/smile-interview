'use client';

import { ChevronDown, Search } from 'lucide-react';
import { Input } from '@/components/ui/input';
import type { HistoryCriteria } from '@/hooks/useHistoryFilter';
import { attemptLabels } from '@/services/applicationProfiles';

const statuses = { all: 'Mọi trạng thái', ...attemptLabels };
const periods = { all: 'Mọi thời gian', week: 'Tuần này', month: 'Tháng này' };
const scores = { all: 'Mọi mức điểm', high: 'Trên 80', medium: 'Từ 60 đến 80', low: 'Dưới 60', unscored: 'Chưa có điểm' };

interface FilterSelectProps<T extends string> {
  label: string;
  options: Record<T, string>;
  value: T;
  onChange: (value: T) => void;
}

function FilterSelect<T extends string>({ label, options, value, onChange }: FilterSelectProps<T>) {
  return (
    <div className="relative min-w-0">
      <select aria-label={label} value={value} onChange={event => onChange(event.target.value as T)}
        className="h-9 w-full appearance-none truncate rounded-lg border border-input bg-background pr-8 pl-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/50">
        {(Object.keys(options) as T[]).map(key => <option key={key} value={key}>{options[key]}</option>)}
      </select>
      <ChevronDown size={14} aria-hidden="true" className="pointer-events-none absolute top-1/2 right-2.5 -translate-y-1/2 text-muted-foreground" />
    </div>
  );
}

interface HistoryFiltersProps {
  criteria: HistoryCriteria;
  onChange: (changes: Partial<HistoryCriteria>) => void;
}

export function HistoryFilters({ criteria, onChange }: HistoryFiltersProps) {
  return (
    <div role="search" aria-label="Tìm phiên phỏng vấn"
      className="grid gap-2 border-b p-3 sm:grid-cols-3 lg:grid-cols-[minmax(14rem,1fr)_11rem_9rem_9rem]">
      <div className="relative sm:col-span-3 lg:col-span-1">
        <Search size={16} aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted-foreground" />
        <Input type="search" aria-label="Tìm theo vị trí, CV, JD hoặc hồ sơ ứng tuyển"
          placeholder="Tìm vị trí, CV, JD, hồ sơ…" value={criteria.search}
          onChange={event => onChange({ search: event.target.value })} className="h-9 bg-background pl-9" />
      </div>
      <FilterSelect label="Trạng thái" options={statuses} value={criteria.status} onChange={status => onChange({ status })} />
      <FilterSelect label="Thời gian" options={periods} value={criteria.time} onChange={time => onChange({ time })} />
      <FilterSelect label="Điểm số" options={scores} value={criteria.score} onChange={score => onChange({ score })} />
    </div>
  );
}
