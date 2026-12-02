import { useState } from 'react';
import { FileText, Pencil, Play, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Choice, PanelDialog } from './Controls';
import { blankRequirement, policies, type Requirement } from './sample';
import styles from '../hr-workspace.module.css';

interface EditorProps {
  row: Requirement;
  close: () => void;
  save: (row: Requirement) => void;
  remove: () => void;
}
function RequirementEditor({ row, close, save, remove }: EditorProps) {
  const [draft, setDraft] = useState(row);
  function field(key: keyof Requirement, value: string) { setDraft(previous => ({ ...previous, [key]: value })); }
  return <PanelDialog title={row.id ? 'Chỉnh sửa yêu cầu' : 'Thêm yêu cầu'} close={close}>
    <form className="grid gap-4" onSubmit={event => {
      event.preventDefault();
      save({ ...draft, id: row.id || crypto.randomUUID(), skill: draft.skill.trim() });
    }}>
      <label className="grid gap-1">Tên yêu cầu<Input required maxLength={120} value={draft.skill} onChange={e => field('skill', e.target.value)} /></label>
      <label className="grid gap-1">Căn cứ từ JD<Textarea value={draft.jd} onChange={e => field('jd', e.target.value)} /></label>
      <label className="grid gap-1">Bằng chứng mong đợi trong CV<Textarea value={draft.expected} onChange={e => field('expected', e.target.value)} /></label>
      <div className="grid gap-3 sm:grid-cols-2">
        <Choice label="Mức quan trọng" value={draft.priority} options={['Bắt buộc', 'Ưu tiên', 'Điểm cộng']} change={v => field('priority', v)} />
        <Choice label="Khi thiếu bằng chứng" value={draft.missing} options={policies} change={v => field('missing', v)} />
      </div>
      <div className="flex flex-wrap justify-end gap-2">
        {row.id && <Button type="button" variant="ghost" className="mr-auto" onClick={remove}>Bỏ yêu cầu</Button>}
        <Button type="button" variant="outline" onClick={close}>Hủy</Button>
        <Button type="submit" disabled={!draft.skill.trim()}>Lưu tiêu chí</Button>
      </div>
    </form>
  </PanelDialog>;
}

interface Props {
  rows: Requirement[];
  seeds: Requirement[];
  update: (rows: Requirement[]) => void;
  showJd: () => void;
  analyze: () => void;
}
export function CriteriaPanel({ rows, seeds, update, showJd, analyze }: Props) {
  const [editing, setEditing] = useState<Requirement | null>(null);
  const missing = seeds.filter(seed => !rows.some(row => row.id === seed.id));
  function save(next: Requirement) {
    update(editing?.id ? rows.map(row => row.id === next.id ? next : row) : [...rows, next]);
    setEditing(null);
  }
  return <section className={styles.surface}>
    <div className={styles.toolbar}>
      <h2 className={styles.sectionTitle}>Yêu cầu tuyển dụng <span className={styles.badge}>{rows.length}</span></h2>
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" onClick={showJd}><FileText />Xem JD gốc</Button>
        {missing.length > 0 && <Button variant="outline" onClick={() => update([...rows, ...missing])}>Bổ sung từ JD ({missing.length})</Button>}
        <Button onClick={() => setEditing(blankRequirement)}><Plus />Thêm yêu cầu</Button>
      </div>
    </div>
    <div>
      <div aria-hidden="true" className="hidden gap-4 border-b bg-muted/50 px-4 py-3 text-xs font-medium text-muted-foreground md:grid md:grid-cols-[2fr_1fr_1.3fr_2rem]">
        <span>Yêu cầu & căn cứ</span><span>Mức quan trọng</span><span>Khi thiếu bằng chứng</span>
      </div>
      {rows.length === 0 && <p className={styles.empty}>Chưa có yêu cầu. Thêm yêu cầu hoặc bổ sung từ JD.</p>}
      <ul className="divide-y">{rows.map(row => <li key={row.id} className="grid grid-cols-[1fr_auto] gap-2 p-4 md:grid-cols-[2fr_1fr_1.3fr_2rem] md:items-center md:gap-4">
        <div><h3 className="font-semibold">{row.skill}</h3><p className="mt-1 text-sm text-muted-foreground">{row.jd || 'HR bổ sung'}</p></div>
        <span className="col-start-1 md:col-auto"><span className={styles.badge} data-tone={row.priority === 'Bắt buộc' ? 'progress' : 'neutral'}>{row.priority}</span></span>
        <span className="col-start-1 text-sm md:col-auto">{row.missing}</span>
        <Button variant="ghost" size="icon" className="col-start-2 row-start-1 md:col-auto md:row-auto" aria-label={'Sửa ' + row.skill} onClick={() => setEditing(row)}><Pencil /></Button>
      </li>)}</ul>
    </div>
    <div className={styles.queueFooter + ' flex justify-end'}><Button variant="outline" onClick={analyze} disabled={!rows.length}><Play />Chạy thử với CV mẫu</Button></div>
    {editing && <RequirementEditor row={editing} close={() => setEditing(null)} save={save}
      remove={() => { update(rows.filter(row => row.id !== editing.id)); setEditing(null); }} />}
  </section>;
}
