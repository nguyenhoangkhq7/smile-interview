import type { ReactNode } from 'react';
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import styles from '../hr-workspace.module.css';

export function PanelDialog({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  return <Dialog open onOpenChange={open => { if (!open) close(); }}>
    <DialogContent aria-describedby={undefined} className="max-h-[85dvh] overflow-y-auto p-4 sm:max-w-xl sm:p-5">
      <DialogTitle className={styles.sectionTitle + ' border-b pb-3 pr-7 break-words'}>{title}</DialogTitle>
      {children}
    </DialogContent>
  </Dialog>;
}

export function Choice({ label, value, options, change }: {
  label: string; value: string; options: readonly string[]; change: (value: string) => void;
}) {
  return <label className={styles.field}>{label}
    <select value={value} onChange={event => change(event.target.value)} className={styles.control}>
      {options.map(option => <option key={option}>{option}</option>)}
    </select>
  </label>;
}

export interface DocumentView { title: string; lines: string[]; highlight?: string }
export function SourceDocument({ doc, close }: { doc: DocumentView; close: () => void }) {
  return <PanelDialog title={doc.title} close={close}>
    <article className={styles.inset + ' space-y-3 text-sm leading-relaxed [overflow-wrap:anywhere]'}>
      {doc.lines.map((line, i) => <p key={i}>{line === doc.highlight
        ? <mark className="rounded-sm bg-amber-100 px-1 text-amber-950">{line}</mark> : line}</p>)}
    </article>
  </PanelDialog>;
}
