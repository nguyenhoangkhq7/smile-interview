import { Badge } from '@/components/ui/badge';
import { compare, policies, triggers, type Requirement, type Sample } from '../position/sample';

export function sameCriterion(left?: Requirement, right?: Requirement) {
  return !!left && !!right && left.skill === right.skill && left.jd === right.jd
    && left.expected === right.expected && left.priority === right.priority
    && left.missing === right.missing && left.interview === right.interview && left.target === right.target
    && left.question === right.question;
}

function Result({ row, sample }: { row?: Requirement; sample: Sample }) {
  if (!row) return <span className="text-muted-foreground">Không có tiêu chí</span>;
  const outcome = compare(row, sample);
  const requiresInterview = row.interview === triggers[0] ||
    (row.interview === triggers[1] && !outcome.supported && row.missing === policies[1]);
  return <div className="space-y-1 text-sm">
    <p className="font-medium">{row.priority} · {outcome.supported ? 'Có bằng chứng' : 'Chưa đủ bằng chứng'}</p>
    <p className="text-muted-foreground">{outcome.supported ? 'Đã đối chiếu với CV mẫu' : row.missing}</p>
    {requiresInterview && <p className="text-primary">Đề xuất đưa vào phỏng vấn</p>}
    {requiresInterview && row.question && <p className="text-muted-foreground">“{row.question}”</p>}
    {row.interview === triggers[2] && <p className="text-muted-foreground">Dự phòng nếu còn thời gian</p>}
  </div>;
}

export function ComparisonResults({ baseline, draft, sample, onlyChanges }: {
  baseline: Requirement[]; draft: Requirement[]; sample: Sample; onlyChanges: boolean;
}) {
  const ids = new Set([...draft, ...baseline].map(row => row.id));
  const rows = Array.from(ids, id => ({
    id, before: baseline.find(row => row.id === id), after: draft.find(row => row.id === id),
  })).filter(row => !onlyChanges || !sameCriterion(row.before, row.after));

  return <section className="overflow-hidden rounded-xl border bg-card" aria-label="Kết quả so sánh">
    <div aria-hidden="true" className="hidden grid-cols-[minmax(10rem,1fr)_1fr_1fr] gap-4 border-b bg-muted/40 px-4 py-3 text-sm font-medium md:grid">
      <span>Tiêu chí</span><span>Bản đối chiếu</span><span>Bản nháp</span>
    </div>
    <ul className="divide-y">{rows.map(({ id, before, after }) => <li key={id}
      className="grid min-w-0 gap-3 p-4 md:grid-cols-[minmax(10rem,1fr)_1fr_1fr] md:gap-4">
      <div className="space-y-1">
        <h3 className="font-semibold">{after?.skill ?? before?.skill}</h3>
        {!sameCriterion(before, after) && <Badge variant="secondary">{before ? after ? 'Đã sửa' : 'Đã bỏ' : 'Mới'}</Badge>}
      </div>
      <div><p className="mb-1 text-xs font-medium text-muted-foreground md:sr-only">Bản đối chiếu</p><Result row={before} sample={sample} /></div>
      <div><p className="mb-1 text-xs font-medium text-muted-foreground md:sr-only">Bản nháp</p><Result row={after} sample={sample} /></div>
    </li>)}</ul>
    {!rows.length && <p className="p-4 text-sm text-muted-foreground">{onlyChanges ? 'Hai bản chưa có điểm khác biệt.' : 'Chưa có tiêu chí để so sánh.'}</p>}
  </section>;
}
