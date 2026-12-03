import { useState } from 'react';
import { ChevronDown, FileText } from 'lucide-react';
import { Button } from '@/components/ui/button';
import type { Finding, HrDetail, HrSkill } from '@/services/hrCases';
import { SourceDocument, type DocumentView } from '../position/Controls';
import { alignmentLabels, findingLabels, selectClass } from './Present';
import { CaseRows } from './CaseRows';
import styles from '../hr-workspace.module.css';

interface Props {
  detail: HrDetail;
  busy: boolean;
  save: (skill: string, finding: Finding) => void;
}

function sourceExcerpt(doc: { name: string; text: string }, quote: string): DocumentView | null {
  const text = doc.text.replace(/\s+/g, ' ');
  const highlight = quote.replace(/\s+/g, ' ').trim();
  const start = text.indexOf(highlight);
  if (start < 0 || !highlight) return null;
  const end = start + highlight.length;
  return { title: doc.name, lines: [text.slice(Math.max(0, start - 220), start), highlight, text.slice(end, end + 220)].filter(Boolean), highlight };
}

function Excerpts({ title, excerpts, doc, open }: {
  title: string; excerpts: string[]; doc: { name: string; text: string }; open: (doc: DocumentView) => void;
}) {
  return <div className={styles.inset + ' space-y-2'}>
    <p className="font-medium">{title}</p>
    {excerpts.map((text, index) => {
      const source = sourceExcerpt(doc, text);
      return <div key={index}><blockquote className={styles.quote}>“{text}”</blockquote>
        {source && <Button variant="link" className="px-0" onClick={() => open(source)}>Mở đoạn nguồn</Button>}</div>;
    })}
    {!excerpts.length && <p className="text-muted-foreground">Chưa có đoạn trích đã lưu.</p>}
  </div>;
}

function SkillReviewRow({ skill, busy, save, documents, open }: Omit<Props, 'detail'> & {
  skill: HrSkill; documents: HrDetail['documents']; open: (doc: DocumentView) => void;
}) {
  return <details className={styles.disclosure + ' group space-y-3 py-3'}>
    <summary className="flex list-none flex-wrap items-center gap-2 font-medium [&::-webkit-details-marker]:hidden">
      <span className="min-w-0 grow break-words">{skill.name}</span>
      <span className={styles.badge} data-tone={skill.finding === 'VERIFY' ? 'progress' : skill.finding === 'SUFFICIENT' ? 'success' : 'neutral'}>
        {skill.finding ? findingLabels[skill.finding] : alignmentLabels[skill.alignment] ?? skill.alignment}
      </span>
      <ChevronDown size={15} className="shrink-0 group-open:rotate-180" aria-hidden="true" />
    </summary>
    <div className="grid gap-3 sm:grid-cols-2">
      <Excerpts title="Yêu cầu trong JD" excerpts={skill.jdExcerpts} doc={{ name: documents.jdName, text: documents.jdText }} open={open} />
      <Excerpts title="Bằng chứng trong CV" excerpts={skill.cvExcerpts} doc={{ name: documents.cvName, text: documents.cvText }} open={open} />
    </div>
    <label className={styles.field + ' max-w-sm'}>Kết quả duyệt · {skill.name}
      <select className={selectClass} disabled={busy} value={skill.finding ?? ''} onChange={event => {
        const value = event.target.value as Finding;
        if (Object.hasOwn(findingLabels, value)) save(skill.id, value);
      }}>
        <option value="" disabled>Chưa duyệt</option>
        {Object.entries(findingLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
    </label>
  </details>;
}

export function CaseSkillReview({ detail, busy, save }: Props) {
  const [source, setSource] = useState<DocumentView | null>(null);
  const { documents, skills } = detail;
  const toVerify = skills.filter(skill => skill.finding === 'VERIFY');
  return <section className={styles.panel + ' space-y-3 text-sm'}>
    <h2 className={styles.sectionTitle}>Duyệt CV/JD theo kỹ năng</h2>
    <div className="grid gap-2 sm:grid-cols-2">
      {[[documents.cvName, documents.cvText], [documents.jdName, documents.jdText]].map(([name, text], index) =>
        <details className={styles.disclosure + ' ' + styles.inset + ' group'} key={index}>
          <summary className="flex list-none items-center gap-2 font-medium [&::-webkit-details-marker]:hidden">
            <FileText size={15} className="shrink-0 text-primary" aria-hidden="true" />
            <span className="min-w-0 grow break-words">{index === 0 ? 'CV' : 'JD'} · {name}</span>
            <ChevronDown size={15} className="shrink-0 group-open:rotate-180" aria-hidden="true" />
          </summary>
          <p className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap break-words">{text}</p>
        </details>)}
    </div>
    <CaseRows preview={6}>{skills.map(skill => <SkillReviewRow key={skill.id} skill={skill} documents={documents}
      busy={busy} save={save} open={setSource} />)}</CaseRows>
    {!skills.length && <p className="text-muted-foreground">Hồ sơ chưa có kỹ năng phân tích để duyệt.</p>}
    {toVerify.length > 0 && <div className={styles.inset}>
      <p className="font-medium">HR đề xuất xác minh khi phỏng vấn</p>
      <ul className="mt-1 list-inside list-disc">{toVerify.map(skill => <li key={skill.id}>{skill.name}</li>)}</ul>
    </div>}
    {source && <SourceDocument doc={source} close={() => setSource(null)} />}
  </section>;
}
