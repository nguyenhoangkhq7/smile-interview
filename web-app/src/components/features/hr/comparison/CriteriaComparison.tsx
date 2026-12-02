'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useHrCriteriaDraft } from '@/hooks/useHrPosition';
import { candidates, positions, type Position } from '../data/sampleRecruitment';
import { policies, samplePosition } from '../position/sample';
import { Choice } from '../position/Controls';
import { ComparisonResults } from './ComparisonResults';

const selectClass = 'h-10 min-w-0 rounded-lg border bg-background px-3';

function ComparePosition({ position }: { position: Position }) {
  const available = candidates.filter(item => item.position === position.id);
  const [candidateId, setCandidate] = useState(available[0].id);
  const [criterionId, setCriterion] = useState('');
  const [onlyChanges, setOnlyChanges] = useState(false);
  const candidate = available.find(item => item.id === candidateId) ?? available[0];
  const sample = samplePosition(position, candidate);
  const { entry, update } = useHrCriteriaDraft(position);
  const row = entry.draft.rows.find(item => item.id === criterionId) ?? entry.draft.rows[0];
  const baseline = entry.published?.rows ?? sample.rows;

  function change(field: 'priority' | 'missing', value: string) {
    update({ rows: entry.draft.rows.map(item => item.id === row.id ? { ...item, [field]: value } : item) });
  }

  return <div className="space-y-4">
    <div className="space-y-3 rounded-xl border bg-card p-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="grid gap-1.5 text-sm">CV dùng để so sánh
          <select className={selectClass} value={candidateId} onChange={event => setCandidate(event.target.value)}>
            {available.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
          </select>
        </label>
        <label className="grid gap-1.5 text-sm">Tiêu chí đang thử
          <select className={selectClass} value={row?.id ?? ''} disabled={!entry.draft.rows.length} onChange={event => setCriterion(event.target.value)}>
            {!entry.draft.rows.length && <option value="">Chưa có tiêu chí</option>}
            {entry.draft.rows.map(item => <option value={item.id} key={item.id}>{item.skill}</option>)}
          </select>
        </label>
      </div>
      {row && <div className="grid gap-3 border-t pt-3 sm:grid-cols-2">
        <Choice label="Mức quan trọng trong bản nháp" value={row.priority} options={['Bắt buộc', 'Ưu tiên', 'Điểm cộng']} change={value => change('priority', value)} />
        <Choice label="Khi bản nháp thiếu bằng chứng" value={row.missing} options={policies} change={value => change('missing', value)} />
      </div>}
    </div>
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <p className="text-muted-foreground">Bản đối chiếu: {entry.published ? 'bản đã chốt v' + entry.version : 'tiêu chí mẫu ban đầu'}</p>
      <label className="flex items-center gap-2"><input type="checkbox" checked={onlyChanges}
        onChange={event => setOnlyChanges(event.target.checked)} />Chỉ hiện thay đổi</label>
    </div>
    <ComparisonResults baseline={baseline} draft={entry.draft.rows} sample={sample} onlyChanges={onlyChanges} />
  </div>;
}

export function CriteriaComparison({ initialPosition }: { initialPosition?: string }) {
  const [positionId, select] = useState(initialPosition);
  const position = positions.find(item => item.id === positionId) ?? positions[0];
  return <div className="space-y-4">
    <div className="flex flex-wrap items-end justify-between gap-3">
      <label className="grid w-full max-w-md gap-1.5 text-sm">Vị trí tuyển dụng
        <select className={selectClass} value={position.id} onChange={event => select(event.target.value)}>
          {positions.map(item => <option value={item.id} key={item.id}>{item.title}</option>)}
        </select>
      </label>
      <Link href={'/hr/' + position.id} className="py-2 text-sm font-medium underline underline-offset-4">Mở bộ tiêu chí</Link>
    </div>
    <ComparePosition key={position.id} position={position} />
  </div>;
}
