import { Children, type ReactNode } from 'react';
import { ChevronDown } from 'lucide-react';
import review from './case-review.module.css';

export function CaseRows({ children, preview = 5 }: { children: ReactNode; preview?: number }) {
  const rows = Children.toArray(children);
  if (rows.length <= preview) return <div className={review.rows}>{rows}</div>;
  const remaining = rows.length - preview;
  return <div className={review.rows}>
    {rows.slice(0, preview)}
    <details className={review.moreRows}>
      <summary>
        <span>Xem thêm {remaining} mục</span><span>Thu gọn</span><ChevronDown size={15} aria-hidden="true" />
      </summary>
      <div className={review.rows}>{rows.slice(preview)}</div>
    </details>
  </div>;
}
