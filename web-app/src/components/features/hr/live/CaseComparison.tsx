'use client';

import { useCallback, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { hrCases, type HrComparison, type HrRule } from '@/services/hrCases';
import { interviewError } from '@/services/evidenceInterview';
import { LoadingPanel, number, percent, RequestError, selectClass } from './Present';
import styles from '../hr-workspace.module.css';

type Result = HrComparison['skills'][number];

function CriteriaResult({ rows }: { rows: Result[] }) {
  return <section className={styles.surface + ' divide-y'} aria-labelledby="hr-comparison-results">
    <div className={styles.toolbar}><h2 id="hr-comparison-results" className={styles.sectionTitle}>Kết quả theo kỹ năng</h2></div>
    {rows.map(row => <article key={row.id} className="grid min-w-0 gap-3 p-4 sm:grid-cols-[minmax(0,.75fr)_repeat(2,minmax(0,1fr))]">
      <h3 className="font-semibold break-words">{row.name}</h3>
      <ResultColumn label="Đang áp dụng" rule={row.applied} gap={row.appliedGap} priority={row.appliedPriority} verify={row.appliedVerify} />
      <ResultColumn label="Bản nháp" rule={row.draft} gap={row.draftGap} priority={row.draftPriority} verify={row.draftVerify} />
    </article>)}
    {!rows.length && <p className={styles.empty}>Chưa có kỹ năng để so sánh.</p>}
  </section>;
}

function ResultColumn({ label, rule, gap, priority, verify }: {
  label: string; rule: HrRule; gap: number | null; priority: number | null; verify: boolean;
}) {
  return <div className={styles.inset + ' space-y-1 text-sm'}>
    <p className="text-xs font-semibold">{label}</p>
    <p>Mức yêu cầu {number(rule.required)} · Trọng số {number(rule.weight)}</p>
    <p className="text-muted-foreground">Khoảng trống {percent(gap)} · Ưu tiên {number(priority)}</p>
    {verify && <p className="text-primary">Đề xuất xác minh khi phỏng vấn</p>}
  </div>;
}

function Editor({ id, initial }: { id: string; initial: HrComparison }) {
  const [result, setResult] = useState(initial);
  const [revision, setRevision] = useState(initial.revision);
  const [rules, setRules] = useState(initial.draftRules);
  const [selected, select] = useState(initial.skills[0]?.id);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string>();
  const [dirty, setDirty] = useState(false);
  const row = result.skills.find(item => item.id === selected);
  const rule = rules.find(item => item.skillId === selected) ?? row?.draft;
  function change(next: HrRule) {
    setRules(previous => [...previous.filter(item => item.skillId !== next.skillId), next]);
    setDirty(true); setNotice(undefined);
  }
  async function submit(action: 'preview' | 'save' | 'apply') {
    setBusy(true); setNotice(undefined);
    try {
      const data = action === 'preview' ? await hrCases.compare(id, rules)
        : await hrCases.saveCriteria(id, rules, revision, action === 'apply');
      setResult(data); setDirty(false);
      if (action !== 'preview') setRevision(data.revision);
      setNotice(action === 'preview' ? 'Đã tính thử trên cùng CV/JD.' : action === 'save' ? 'Đã lưu bản nháp.' : 'Đã áp dụng phiên bản ' + data.appliedVersion + '.');
    } catch (error) { setNotice(interviewError(error)); }
    finally { setBusy(false); }
  }

  return <div className="space-y-4">
    <form className={styles.panel + ' space-y-4'} onSubmit={event => {
      event.preventDefault();
      const button = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
      const value = button?.value;
      void submit(value === 'save' || value === 'apply' ? value : 'preview');
    }}>
      <h2 className={styles.sectionTitle}>Chỉnh tiêu chí bản nháp</h2>
      <fieldset className="grid min-w-0 gap-3 sm:grid-cols-2" disabled={busy || !rule}>
        <label className={styles.field}>Kỹ năng
          <select value={selected ?? ''} className={selectClass} onChange={event => select(event.target.value)}>
            {result.skills.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
          </select>
        </label>
        {rule && <>
          <label className={styles.field}>Mức yêu cầu<input type="number" className={selectClass} required min={1} max={5} step="any"
            value={rule.required || ''} onChange={event => change({ ...rule, required: Number(event.target.value) })} /></label>
          <label className={styles.field}>Trọng số<Input className={styles.control} type="number" required min={0} max={1} step="any"
            value={Number.isNaN(rule.weight) ? '' : rule.weight} onChange={event => change({ ...rule, weight: event.target.valueAsNumber })} /></label>
          <label className={styles.field}>Khi thiếu bằng chứng
            <select className={selectClass} value={rule.whenMissing} onChange={event => change({ ...rule, whenMissing: event.target.value === 'VERIFY' ? 'VERIFY' : 'NONE' })}>
              <option value="VERIFY">Xác minh khi phỏng vấn</option><option value="NONE">Không đề xuất</option>
            </select>
          </label>
        </>}
      </fieldset>
      <div className={styles.actions + ' justify-start!'}>
        <Button type="submit" value="preview" disabled={busy || !rule}>Tính thử</Button>
        <Button type="submit" value="save" variant="outline" disabled={busy || !rule}>Lưu bản nháp</Button>
        <Button type="submit" value="apply" variant="outline" disabled={busy || !rule}>Áp dụng bản nháp</Button>
      </div>
      <p role="status" className={styles.muted + ' text-sm empty:hidden'}>{notice ?? (dirty ? 'Bản nháp đã thay đổi. Tính thử để cập nhật bảng so sánh.' : '')}</p>
    </form>
    <section className={styles.panel + ' space-y-3'}>
      <h2 className={styles.sectionTitle}>Độ bao phủ tính thử</h2>
      <dl className="grid grid-cols-2 gap-3">
        <div className={styles.inset + ' space-y-1.5'}><dt className="text-sm">Bản áp dụng v{result.appliedVersion}</dt><dd className={styles.metric}>{percent(result.appliedCoverage)}</dd></div>
        <div className={styles.inset + ' space-y-1.5'}><dt className="text-sm">Bản nháp</dt><dd className={styles.metric}>{percent(result.draftCoverage)}</dd></div>
      </dl>
      <p className={styles.muted + ' text-sm'}>Dấu — hiển thị khi lần phân tích chưa lưu đủ hệ số.</p>
    </section>
    <CriteriaResult rows={result.skills} />
  </div>;
}

export function CaseComparison({ id }: { id: string }) {
  const load = useCallback((signal: AbortSignal) => hrCases.criteria(id, signal), [id]);
  const request = usePracticeRequest(load);
  if (request.state.status === 'loading') return <LoadingPanel>Đang tải tiêu chí…</LoadingPanel>;
  if (request.state.status === 'error') return <RequestError title={request.state.message} retry={request.retry} />;
  return <Editor key={id} id={id} initial={request.state.data} />;
}
