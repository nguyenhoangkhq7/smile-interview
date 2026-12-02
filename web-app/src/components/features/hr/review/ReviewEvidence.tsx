import { useState } from 'react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { useHrReview, useHrReviews } from '@/hooks/useHrReviews';
import { findings } from '../data/review';
import { SourceDocument, type DocumentView } from '../position/Controls';
import { compare, type Requirement, type Sample } from '../position/sample';

function EvidenceRow({ row, sample, openSource }: {
  row: Requirement; sample: Sample; openSource: (doc: DocumentView) => void;
}) {
  const candidate = sample.candidate.id;
  const review = useHrReview(candidate);
  const setFinding = useHrReviews(state => state.setFinding);
  const outcome = compare(row, sample);
  return <details className="group space-y-3 py-3" open={row.id === 'java-1' ? true : undefined}>
    <summary className="cursor-pointer font-medium">
      {row.skill} <span className="ml-1 text-xs font-normal text-muted-foreground">{review.findings[row.id] ?? (outcome.supported ? 'Có bằng chứng' : 'Cần xem xét')}</span>
    </summary>
    <div className="grid gap-2 sm:grid-cols-2">
      <div className="space-y-2 rounded-lg bg-muted/40 p-3">
        <p className="font-medium">Yêu cầu trong JD</p><p>{row.jd || row.skill}</p>
      </div>
      <div className="space-y-2 rounded-lg bg-muted/40 p-3">
        <p className="font-medium">Bằng chứng trong CV</p><p>{outcome.quote || 'Chưa có đoạn trích trong CV mẫu.'}</p>
        {outcome.quote && <Button variant="link" className="px-0" onClick={() => openSource({
          title: sample.candidate.file, lines: sample.cv, highlight: outcome.quote,
        })}>Mở đoạn nguồn CV</Button>}
      </div>
    </div>
    <p className="text-muted-foreground">{outcome.note}</p>
    <label className="grid max-w-sm gap-1.5">Kết quả duyệt · {row.skill}
      <select className="h-10 min-w-0 rounded-lg border bg-background px-3" value={review.findings[row.id] ?? ''}
        onChange={event => setFinding(candidate, row.id, findings.find(value => value === event.target.value))}>
        <option value="">Chưa duyệt</option>
        {findings.map(item => <option key={item}>{item}</option>)}
      </select>
    </label>
  </details>;
}

export function ReviewEvidence({ rows, sample }: { rows: Requirement[]; sample: Sample }) {
  const [doc, setDoc] = useState<DocumentView | null>(null);
  const { candidate } = sample;
  return <section className="space-y-2 rounded-xl border bg-card p-4 text-sm sm:p-5">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-lg font-semibold">Duyệt bằng chứng CV/JD</h3>
      <Link href="/hr/scoring-guide" className="text-sm font-medium underline underline-offset-4">Cách AI đánh giá</Link>
    </div>
    <p className="text-muted-foreground">Các mục đánh dấu cần xác minh xuất hiện khi xem trước luồng phỏng vấn của ứng viên.</p>
    <div className="divide-y">{rows.map(row => <EvidenceRow key={row.id} row={row} sample={sample} openSource={setDoc} />)}</div>
    {!rows.length && <p>Vị trí này chưa có yêu cầu để duyệt.</p>}
    <Link href={{ pathname: '/hr/' + candidate.position, query: { candidate: candidate.id, tab: 'interview' } }}
      className="inline-flex py-2 font-medium text-primary underline-offset-4 hover:underline">Xem luồng phỏng vấn</Link>
    {doc && <SourceDocument doc={doc} close={() => setDoc(null)} />}
  </section>;
}
