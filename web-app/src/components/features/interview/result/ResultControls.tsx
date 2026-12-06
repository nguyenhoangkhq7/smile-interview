import { ChevronDown } from 'lucide-react';
import { MarkdownContent } from '@/components/common/MarkdownContent';
import { cn } from '@/lib/utils';
import styles from './interview-result.module.css';

export function FindingList({ items, preview = 3 }: { items: readonly string[]; preview?: number }) {
  const renderItems = (findings: readonly string[]) => (
    <ul className="list-disc space-y-2 pl-5 marker:text-muted-foreground">
      {findings.map(item => <li key={item}><MarkdownContent className={styles.markdown} content={item} /></li>)}
    </ul>
  );

  return (
    <div className="space-y-2">
      {renderItems(items.slice(0, preview))}
      {items.length > preview && (
        <details className="group">
          <summary className={cn(styles.disclosure, 'inline-flex min-h-8 items-center gap-1 rounded-sm px-1 text-sm font-semibold text-(--result-link)')}>
            Xem thêm {items.length - preview} ý <ChevronDown size={15} aria-hidden="true" className="group-open:rotate-180" />
          </summary>
          {renderItems(items.slice(preview))}
        </details>
      )}
    </div>
  );
}

export function ResultFilter<T extends string>({ options, value, onChange, label }: {
  options: { id: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  label: string;
}) {
  return (
    <label className="flex min-w-0 flex-wrap items-center gap-2 text-sm text-muted-foreground">
      {label}
      <select value={value} onChange={event => {
        const selected = options.find(option => option.id === event.currentTarget.value);
        if (selected) onChange(selected.id);
      }} className="h-10 max-w-full cursor-pointer rounded-lg border bg-card px-2 text-sm font-medium text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--result-link)">
        {options.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
      </select>
    </label>
  );
}
