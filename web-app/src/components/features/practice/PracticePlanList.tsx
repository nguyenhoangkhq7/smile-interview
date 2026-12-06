'use client';

import { SearchX } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { ListPageFilters } from '@/components/ui/list-page';
import { usePracticePlanFilters } from '@/hooks/usePracticePlanFilters';
import { PracticePlanCard } from './PracticePlanCard';
import { practiceStatuses, type PracticePlan } from './practicePlans';

const filters = [{ value: 'all', label: 'Tất cả' }, ...practiceStatuses] as const;

interface PracticePlanEmptyStateProps {
  onReset: () => void;
}

function PracticePlanEmptyState({ onReset }: PracticePlanEmptyStateProps) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-2xl border border-border-subtle bg-surface px-5 py-10 text-center shadow-card-nested">
      <span className="grid size-12 place-items-center rounded-full bg-(--practice-blue) text-(--practice-muted)">
        <SearchX size={22} aria-hidden="true" />
      </span>
      <p role="status" className="font-semibold">Không tìm thấy kế hoạch ôn tập phù hợp</p>
      <p className="text-sm text-(--practice-muted)">Hãy thử từ khóa hoặc bộ lọc trạng thái khác.</p>
      <Button
        type="button"
        variant="outline"
        onClick={onReset}
        className="h-9 rounded-full px-4"
      >
        Đặt lại bộ lọc
      </Button>
    </div>
  );
}

export interface PracticePlanListProps {
  plans: readonly PracticePlan[];
}

export function PracticePlanList({ plans }: PracticePlanListProps) {
  const { status, setStatus, query, setQuery, counts, filteredPlans, reset } = usePracticePlanFilters(plans);
  const options = filters.map(({ value, label }) => ({ value, label: `${label} (${counts[value]})` }));

  return (
    <section aria-label="Danh sách kế hoạch ôn tập" className="space-y-7">
      <ListPageFilters
        label="Tìm và lọc kế hoạch ôn tập"
        resultCount={`${filteredPlans.length} kế hoạch`}
        search={{ label: 'Tìm theo vị trí hoặc công ty', value: query, onChange: setQuery }}
        filter={{ label: 'Lọc theo kết quả phỏng vấn', value: status, options, onChange: setStatus }}
      />
      {filteredPlans.length ? (
        <div className="grid gap-4 lg:grid-cols-2 lg:gap-5">
          {filteredPlans.map((plan) => <PracticePlanCard key={plan.id} plan={plan} />)}
        </div>
      ) : (
        <PracticePlanEmptyState onReset={reset} />
      )}
    </section>
  );
}
