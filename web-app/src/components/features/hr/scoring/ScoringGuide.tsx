'use client';

import Link from 'next/link';
import { ArrowLeft, BriefcaseBusiness, FileSearch, Gauge, MessageSquareText } from 'lucide-react';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { CaseQueue } from '../live/CaseQueue';
import { CaseScoring } from '../live/CaseScoring';
import { GapCalculator } from './GapCalculator';
import { MatchingGuide } from './MatchingGuide';
import { RubricGuide } from './RubricGuide';
import { HrPageHeading } from '../HrPageHeading';
import workspace from '../hr-workspace.module.css';
import styles from './scoring-guide.module.css';

const tabs = [
  { id: 'matching', label: 'So khớp CV/JD', icon: FileSearch },
  { id: 'gap', label: 'Khoảng trống kỹ năng', icon: Gauge },
  { id: 'rubric', label: 'Chấm phỏng vấn', icon: MessageSquareText },
  { id: 'cases', label: 'Điểm theo hồ sơ', icon: BriefcaseBusiness },
] as const;

function CasePanel({ candidate }: { candidate?: string }) {
  return <div className="space-y-4">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div className="space-y-1">
        <h2 className="text-xl font-semibold tracking-tight">Bằng chứng và điểm của hồ sơ</h2>
        <p className="text-sm text-muted-foreground">{candidate
          ? 'Đối chiếu kết quả đã lưu với từng kỹ năng và lượt đánh giá hoàn tất.'
          : 'Chọn một hồ sơ để xem số liệu và đoạn trích làm căn cứ.'}</p>
      </div>
      {candidate && <Link href="/hr/scoring-guide?tab=cases" className={workspace.link + ' inline-flex items-center gap-1.5'}>
        <ArrowLeft size={15} aria-hidden="true" />Chọn hồ sơ khác
      </Link>}
    </div>
    {candidate ? <CaseScoring key={candidate} id={candidate} /> : <CaseQueue target="/hr/scoring-guide" />}
  </div>;
}

export function ScoringGuide({ candidate, tab }: { candidate?: string; tab?: string }) {
  const initial = candidate ? 'cases' : tabs.find(item => item.id === tab)?.id ?? 'matching';
  return <div className={styles.guide}>
    <HrPageHeading title="Cách AI đánh giá" description="Tra cứu cách tính điểm và kiểm tra bằng chứng theo từng hồ sơ." />
    <Tabs key={initial} defaultValue={initial} className="min-w-0 gap-5 md:gap-6">
      <TabsList aria-label="Chủ đề đánh giá"
        className={styles.tabs + ' grid h-auto! w-full grid-cols-2 gap-1 sm:grid-cols-4'}>
        {tabs.map(({ id, label, icon: Icon }) => <TabsTrigger key={id} value={id}
          className={styles.tab + ' min-h-11 min-w-0 justify-start px-2 text-left text-xs whitespace-normal sm:px-3 sm:text-sm'}>
          <Icon aria-hidden="true" className="text-primary" /><span>{label}</span>
        </TabsTrigger>)}
      </TabsList>
      <TabsContent className="min-w-0" value="matching"><MatchingGuide /></TabsContent>
      <TabsContent className="min-w-0" value="gap"><GapCalculator /></TabsContent>
      <TabsContent className="min-w-0" value="rubric"><RubricGuide /></TabsContent>
      <TabsContent className="min-w-0" value="cases"><CasePanel candidate={candidate} /></TabsContent>
    </Tabs>
  </div>;
}
