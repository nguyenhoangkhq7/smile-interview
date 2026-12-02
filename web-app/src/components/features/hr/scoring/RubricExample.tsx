'use client';

import { useState } from 'react';
import { CircleCheck, CircleHelp } from 'lucide-react';
import { cn } from '@/lib/utils';
import { interviewExcerpts } from '../data/review';
import styles from './scoring-guide.module.css';

const example = interviewExcerpts.bao!;
const examples = [
  { button: 'Có đủ bằng chứng', answer: example.answer, outcome: example.assessment,
    excerpt: 'Khách chưa có đơn vẫn xuất hiện vì LEFT JOIN giữ các dòng phía customers.',
    reason: 'Ứng viên chọn đúng LEFT JOIN và giải thích vì sao giữ được khách chưa đặt đơn.' },
  { button: 'Thiếu bằng chứng', answer: 'Em sẽ JOIN hai bảng theo customer_id.', outcome: 'Chưa đủ bằng chứng',
    excerpt: 'Em sẽ JOIN hai bảng theo customer_id.',
    reason: 'Câu trả lời có khóa nối. Cần hỏi rõ loại JOIN và cách giữ khách chưa có đơn trước khi kết luận.' },
];

export function RubricExample() {
  const [active, setActive] = useState(0);
  const result = examples[active];
  const Icon = active === 0 ? CircleCheck : CircleHelp;
  return <div className={cn(styles.panel, 'space-y-4')}>
    <div className="space-y-1"><h3 className="font-semibold">Ví dụ đánh giá câu SQL</h3>
      <p className={styles.description}>{example.question}</p>
    </div>
    <div className="flex flex-wrap gap-2" role="group" aria-label="Chọn câu trả lời mẫu">
      {examples.map((item, index) => <button key={item.button} type="button" aria-pressed={index === active}
        onClick={() => setActive(index)}
        className="min-h-9 rounded-lg border px-3 py-2 font-medium hover:bg-muted aria-pressed:border-primary/30 aria-pressed:bg-accent focus-visible:outline-2 focus-visible:outline-ring">{item.button}</button>)}
    </div>
    <div className="grid gap-3 md:grid-cols-2">
      <div className="space-y-1 rounded-xl bg-muted/50 p-3.5">
        <h4 className="font-semibold">Câu trả lời mẫu</h4><p className="leading-relaxed">{result.answer}</p>
      </div>
      <div className="space-y-1 rounded-xl border p-3.5">
        <h4 className="font-semibold">Tiêu chí cần đạt</h4><p className={styles.description}>{example.criterion}</p>
      </div>
    </div>
    <div className="space-y-2 border-t pt-4" aria-live="polite">
      <h4 className={cn('inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold',
        active === 0 ? 'bg-brand-green-light text-brand-green' : 'bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200')}>
        <Icon size={14} aria-hidden="true" />{result.outcome}
      </h4>
      <blockquote className="border-l-2 border-primary/40 pl-3 leading-relaxed">“{result.excerpt}”</blockquote>
      <p className={styles.description}>{result.reason}</p>
    </div>
  </div>;
}
