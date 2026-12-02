'use client';

import { useState } from 'react';
import Link from 'next/link';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useHrPosition } from '@/hooks/useHrPosition';
import type { Candidate, Position } from './data/sampleRecruitment';
import { CandidateDetails } from './CandidateDetails';
import { Button } from '@/components/ui/button';
import { AnalysisPanel } from './position/AnalysisPanel';
import { CriteriaPanel } from './position/CriteriaPanel';
import { InterviewPanel } from './position/InterviewPanel';
import { SourceDocument, type DocumentView } from './position/Controls';
import { HrPageHeading } from './HrPageHeading';
import styles from './hr-workspace.module.css';

export function PositionSettings({ position, candidate, initialTab }: { position: Position; candidate?: Candidate; initialTab: string }) {
  const { entry, sample, update, publish, tab, selectTab, run, analyze } = useHrPosition(position, candidate, initialTab);
  const [doc, setDoc] = useState<DocumentView | null>(null);
  const { draft } = entry;
  const published = draft === entry.published;
  return <div className={styles.page}>
    <div className="flex flex-wrap items-end justify-between gap-3">
      <HrPageHeading title={candidate?.name ?? position.title}
        description={candidate ? position.title + ' · Hồ sơ mẫu' : published ? 'Bản mẫu v' + entry.version : 'Bản nháp mẫu'}
        back={{ href: '/hr', label: 'Không gian tuyển dụng' }} />
      {candidate && <Link href={{ pathname: '/hr/reviews', query: { candidate: candidate.id } }}
        className={styles.link}>Duyệt hồ sơ</Link>}
      {!candidate && <Link href={{ pathname: '/hr/compare-criteria', query: { position: position.id } }}
        className={styles.link}>So sánh tiêu chí</Link>}
    </div>
    <Tabs value={tab} onValueChange={v => selectTab(String(v))} className="gap-5">
      <div className={styles.surface}>
        <TabsList aria-label="Thiết lập vị trí" className={styles.positionTabs + ' grid h-auto! w-full grid-cols-3 bg-card'}>
          <TabsTrigger value="criteria" className={styles.positionTab}>Tiêu chí so khớp</TabsTrigger>
          <TabsTrigger value="analysis" className={styles.positionTab}>Phân tích CV/JD</TabsTrigger>
          <TabsTrigger value="interview" className={styles.positionTab}>Luồng phỏng vấn</TabsTrigger>
        </TabsList>
      </div>
      <TabsContent value="criteria"><CriteriaPanel rows={draft.rows} seeds={sample.rows}
        update={rows => update({ ...draft, rows })} analyze={analyze}
        showJd={() => setDoc({ title: 'JD mẫu · ' + position.title, lines: sample.rows.map(row => row.jd) })} /></TabsContent>
      <TabsContent value="analysis">{run ? <AnalysisPanel sample={sample} config={run.config} tick={run.tick}
        outdated={run.config.rows !== draft.rows} canRun={!!draft.rows.length} restart={analyze} open={setDoc} interview={() => selectTab('interview')} />
        : candidate ? <div className="space-y-4"><CandidateDetails candidate={candidate} />
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="outline" disabled={!draft.rows.length} onClick={analyze}>Chạy thử phân tích</Button>
            <Button onClick={() => selectTab('interview')}>Xem luồng phỏng vấn</Button>
          </div></div> : <p className={styles.message}>Thêm yêu cầu tuyển dụng để chạy thử với CV mẫu.</p>}</TabsContent>
      <TabsContent value="interview"><InterviewPanel config={draft} sample={sample} published={published} change={update} publish={publish} /></TabsContent>
    </Tabs>
    {doc && <SourceDocument doc={doc} close={() => setDoc(null)} />}
  </div>;
}
