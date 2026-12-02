import { useState } from 'react';
import { Pencil, Play } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { needsInterview, useHrReview } from '@/hooks/useHrReviews';
import { Choice, PanelDialog } from './Controls';
import { compare, policies, triggers, type Config, type Requirement, type Sample } from './sample';
import styles from '../hr-workspace.module.css';

function ObjectiveEditor({ row, close, save }: { row: Requirement; close: () => void; save: (next: Requirement) => void }) {
  const [draft, setDraft] = useState(row);
  return <PanelDialog title={'Mục tiêu · ' + row.skill} close={close}>
    <Choice label="Khi nào hỏi" value={draft.interview} options={triggers} change={interview => setDraft({ ...draft, interview })} />
    <label className="grid gap-1">Mức cần đạt<Textarea value={draft.target} onChange={e => setDraft({ ...draft, target: e.target.value })} /></label>
    <label className="grid gap-1">Câu hỏi mẫu<Textarea value={draft.question} onChange={e => setDraft({ ...draft, question: e.target.value })} /></label>
    <div className="flex justify-end gap-2"><Button variant="outline" onClick={close}>Hủy</Button><Button onClick={() => save(draft)}>Lưu mục tiêu</Button></div>
  </PanelDialog>;
}

function Preview({ config, sample, close }: { config: Config; sample: Sample; close: () => void }) {
  const { findings } = useHrReview(sample.candidate.id);
  const rows = config.rows.filter(row => row.interview === triggers[0] || needsInterview(findings[row.id],
    row.interview === triggers[2] || (!compare(row, sample).supported && row.missing === policies[1])))
    .sort((a, b) => rank(a) - rank(b));
  function rank(row: Requirement) {
    if (row.interview === triggers[0]) return 0;
    return findings[row.id] === 'Cần xác minh' || row.interview === triggers[1] ? 1 : 2;
  }
  return <PanelDialog title={'Xem trước · ' + sample.candidate.name} close={close}>
    <ol className="divide-y border-t">{rows.map(row => <li key={row.id} className="space-y-1 py-3">
      <strong>{row.skill}</strong><span className="ml-2 text-xs text-muted-foreground">{row.interview}</span>
      {findings[row.id] === 'Cần xác minh' && <p className="text-xs font-medium text-primary">HR yêu cầu xác minh</p>}
      <p><span className="text-muted-foreground">Câu minh họa của mục tiêu: </span>{row.question || 'Hãy mô tả một tình huống bạn đã áp dụng ' + row.skill + '.'}</p>
      {row.target && <details><summary className="cursor-pointer text-sm font-medium">Tiêu chí đánh giá</summary><p className="mt-1">{row.target}</p></details>}
    </li>)}</ol>
    {!rows.length && <p>Chưa có mục tiêu phù hợp với cấu hình và CV mẫu.</p>}
  </PanelDialog>;
}

interface Props { config: Config; sample: Sample; published: boolean; change: (config: Config) => void; publish: () => void }
export function InterviewPanel({ config, sample, published, change, publish }: Props) {
  const [editing, setEditing] = useState<Requirement | null>(null);
  const [preview, setPreview] = useState(false);
  return <section className={styles.surface}>
    <div className={styles.toolbar}><h2 className={styles.sectionTitle}>Mục tiêu phỏng vấn</h2></div>
    <div>
    <ul className="divide-y">{config.rows.map(row => <li key={row.id} className="flex items-center justify-between gap-3 p-4">
      <div><h3 className="font-semibold">{row.skill} <span className={styles.badge}>{row.interview}</span></h3>
        <p className={styles.muted + ' mt-1 text-sm'}>{row.target || 'Chưa đặt mức cần đạt'}</p></div>
      <Button variant="ghost" size="icon" aria-label={'Sửa mục tiêu ' + row.skill} onClick={() => setEditing(row)}><Pencil /></Button>
    </li>)}</ul>
    </div>
    <div className={styles.queueFooter + ' flex flex-wrap justify-end gap-2'}>
      <Button variant="outline" disabled={!config.rows.length} onClick={() => setPreview(true)}><Play />Xem trước với CV mẫu</Button>
      <Button variant="outline" disabled={published || !config.rows.length} onClick={publish}>{published ? 'Đã chốt mục tiêu mẫu' : 'Chốt mục tiêu mẫu'}</Button>
    </div>
    {preview && <Preview config={config} sample={sample} close={() => setPreview(false)} />}
    {editing && <ObjectiveEditor row={editing} close={() => setEditing(null)} save={next => {
      change({ ...config, rows: config.rows.map(row => row.id === next.id ? next : row) }); setEditing(null);
    }} />}
  </section>;
}
