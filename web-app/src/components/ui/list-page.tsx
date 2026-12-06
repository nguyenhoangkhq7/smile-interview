import type { ReactNode } from 'react';
import { Search } from 'lucide-react';
import { cn } from '@/lib/utils';

export function ListPageLayout({ children }: { children: ReactNode }) {
  return <div className="mx-auto max-w-6xl space-y-7 px-4 py-8 sm:px-6 sm:py-10">{children}</div>;
}

interface ListPageHeaderProps {
  title: string;
  description: string;
  actions?: ReactNode;
}

export function ListPageHeader({ title, description, actions }: ListPageHeaderProps) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-5">
      <div className="space-y-2">
        <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
        <p className="max-w-xl text-sm leading-6 text-muted-foreground lg:min-h-12">{description}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

interface ListPageFiltersProps<Filter extends string> {
  label: string;
  resultCount: string;
  search: { label: string; value: string; onChange: (value: string) => void };
  filter: {
    label: string;
    value: Filter;
    options: readonly { value: Filter; label: string }[];
    onChange: (value: Filter) => void;
  };
}

export function ListPageFilters<Filter extends string>({ label, resultCount, search, filter }: ListPageFiltersProps<Filter>) {
  return (
    <section aria-label={label} className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-1 items-center gap-2 rounded-xl border border-input bg-card px-3.5 focus-within:border-ring focus-within:ring-2 focus-within:ring-ring sm:max-w-sm">
          <Search aria-hidden="true" className="shrink-0 text-muted-foreground" size={17} />
          <input
            aria-label={search.label}
            type="search"
            className="h-11 min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
            placeholder="Tìm theo vị trí hoặc công ty…"
            value={search.value}
            onChange={(event) => search.onChange(event.target.value)}
          />
        </div>
        <p role="status" className="text-sm text-muted-foreground">{resultCount}</p>
      </div>
      <div role="group" aria-label={filter.label} className="flex flex-wrap gap-2">
        {filter.options.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            aria-pressed={filter.value === value}
            onClick={() => filter.onChange(value)}
            className={cn(
              'rounded-lg border px-3 py-2 text-sm transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
              filter.value === value
                ? 'border-primary bg-accent font-semibold text-accent-foreground'
                : 'border-transparent text-muted-foreground hover:bg-muted hover:text-foreground',
            )}
          >
            {label}
          </button>
        ))}
      </div>
    </section>
  );
}
