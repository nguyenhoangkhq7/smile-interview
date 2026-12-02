import { useState } from 'react';
import { Check, Circle, LoaderCircle, RotateCcw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import type { DocumentView } from './Controls';
import { compare, type Config, type Requirement, type Sample } from './sample';
import styles from '../hr-workspace.module.css';

const steps = ['Đọc CV và JD', 'Trích xuất yêu cầu', 'Đối chiếu bằng chứng', 'Tổng hợp kết quả'];

function Evidence({ row, ready, sample, open }: {
  row: Requirement; ready: boolean; sample: Sample; open: (doc: DocumentView) => void;
}) {
  const { supported, quote, note } = compare(row, sample);
  if (!ready) return <p className="flex justify-between gap-2 py-3"><strong>{row.skill}</strong><span className="text-muted-foreground">Chờ đối chiếu</span></p>;
  const jdLines = sample.rows.map(seed => seed.jd);
  return <details className="py-3" open={row.id === 'java-1'}>
    <summary className="cursor-pointer font-semibold">{row.skill} <span className="ml-2 text-sm font-normal">{supported ? 'Có bằng chứng' : 'Cần xác minh'}</span></summary>
    <div className="mt-3 grid gap-3 sm:grid-cols-2">
      <div className={styles.inset + ' space-y-1'}>
        <strong>Yêu cầu</strong><p>{row.jd || row.skill}</p>
        {jdLines.includes(row.jd) && <Button variant="link" className="px-0" onClick={() => open({ title: 'Mô tả công việc', lines: jdLines, highlight: row.jd })}>Mở trong JD</Button>}
      </div>
      <div className={styles.inset + ' space-y-1'}>
        <strong>Bằng chứng trong CV</strong><p>{quote || 'Chưa có trích dẫn.'}</p>
        {quote && <Button variant="link" className="px-0" onClick={() => open({ title: sample.candidate.file, lines: sample.cv, highlight: quote })}>Mở trong CV</Button>}
      </div>
    </div>
    <p className="mt-3">{note}</p>
    {!supported && <p className="mt-1 text-muted-foreground">Xử lý theo tiêu chí: {row.missing}</p>}
  </details>;
}

interface Props {
  sample: Sample; config: Config; tick: number; outdated: boolean; canRun: boolean;
  restart: () => void; open: (doc: DocumentView) => void; interview: () => void;
}
export function AnalysisPanel({ sample, config, tick, outdated, canRun, restart, open, interview }: Props) {
  const [view, setView] = useState<number | null>(null);
  const count = config.rows.length;
  const done = tick >= count + 3;
  const stage = tick < 2 ? tick : tick >= count + 2 ? 3 : 2;
  const selected = Math.min(view ?? Math.min(stage, 2), stage);
  const processed = Math.min(count, Math.max(0, tick - 2));
  return <div className="space-y-4">
    <div className={styles.profile + ' flex flex-wrap items-center justify-between gap-3'}>
      <div><h2 className="text-lg font-semibold">{sample.candidate.name}</h2><p className="text-sm text-muted-foreground">CV mẫu · {done ? 'Đã hoàn tất' : 'Đang chạy mô phỏng'}</p></div>
      <Button variant="outline" disabled={!canRun} onClick={() => { setView(null); restart(); }}><RotateCcw />Chạy lại</Button>
    </div>
    {outdated && <p role="status" className={styles.message}>Bộ tiêu chí đã thay đổi. Chạy lại để áp dụng bản mới.</p>}
    <div className="grid gap-4 md:grid-cols-[minmax(13rem,1fr)_2.25fr]">
      <ol aria-label="Tiến trình phân tích" className={styles.surface + ' h-fit space-y-1 p-2'}>
        {steps.map((label, i) => {
          const Icon = done || i < stage ? Check : i === stage ? LoaderCircle : Circle;
          return <li key={label}><button disabled={i > stage} aria-pressed={selected === i} onClick={() => setView(i)}
            className={styles.presetOption + ' disabled:opacity-50'}>
            <Icon size={16} aria-label={done || i < stage ? 'Hoàn tất' : i === stage ? 'Đang chạy' : 'Chờ'} />{label}
          </button></li>;
        })}
      </ol>
      <section className={styles.panel + ' space-y-3 text-sm'}>
        <h3 className="font-semibold">{steps[selected]}</h3>
        {selected === 0 && <><p className="break-all">{sample.candidate.file}</p><Button variant="outline" onClick={() => open({ title: 'CV mẫu', lines: sample.cv })}>Xem CV mẫu</Button></>}
        {selected === 1 && <ul className="list-inside list-disc space-y-1">{config.rows.map(row => <li key={row.id}>{row.skill} · {row.priority}</li>)}</ul>}
        {selected === 2 && <><p aria-live="polite" className="text-muted-foreground">{done ? 'Đã đối chiếu' : 'Kết quả tạm thời'} · {processed}/{count} yêu cầu</p>
          <div className="divide-y border-t">{config.rows.map((row, i) => <Evidence key={row.id} row={row} ready={i < processed} sample={sample} open={open} />)}</div></>}
        {selected === 3 && (done ? <><p>{config.rows.filter(row => compare(row, sample).supported).length}/{count} yêu cầu có đủ bằng chứng trong CV mẫu.</p>
          <Button variant="outline" onClick={() => setView(2)}>Xem bảng đối chiếu</Button> <Button onClick={interview}>Xem luồng phỏng vấn</Button></> : <p>Đang tổng hợp kết quả…</p>)}
      </section>
    </div>
  </div>;
}
