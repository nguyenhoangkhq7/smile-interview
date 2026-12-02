'use client';

import { useCallback } from 'react';
import Link from 'next/link';
import { ArrowUpRight, ChevronDown, ClipboardList, FileSearch } from 'lucide-react';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { hrCases, type HrDetail, type HrSkill } from '@/services/hrCases';
import { alignmentLabels, analysisLabel, LoadingPanel, number, percent, RequestError } from './Present';
import styles from '../hr-workspace.module.css';

export function MatchingScore({ detail }: { detail: HrDetail }) {
  const { item, score } = detail;
  return <section className={styles.panel + ' space-y-3'}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="space-y-1">
        <h2 className={styles.sectionTitle + ' flex items-center gap-2'}><FileSearch size={17} className="text-primary" aria-hidden="true" />Điểm phù hợp CV/JD</h2>
        <p className="text-sm text-muted-foreground" aria-live="polite">{analysisLabel(item.analysis)}</p>
      </div>
      <strong className={styles.metric + ' rounded-lg bg-accent px-2.5 py-2'}>{percent(item.matchingScore)}</strong>
    </div>
    {score.method === 'WEIGHTED_COVERAGE' && <p className="text-sm">Độ bao phủ theo trọng số = {number(score.weightedCoverage)} ÷ {number(score.weightTotal)}.
      {score.weightTotal === 0 && ' Hồ sơ không có kỹ năng để tổng hợp.'}</p>}
    {score.method === 'GNN' && <p className="text-sm">Điểm do mô hình đồ thị trả về. Độ bao phủ từng kỹ năng bên dưới giải thích kết quả đối chiếu.</p>}
    {item.analysis.status === 'READY' && score.method === 'UNRECORDED' && <p className="text-sm text-muted-foreground">Lần phân tích này chưa lưu phương pháp và các hệ số trung gian.</p>}
    {score.degraded && <p className="text-sm text-muted-foreground">Lần phân tích có cảnh báo chất lượng dữ liệu.</p>}
  </section>;
}

export function InterviewMarks({ interview }: Pick<HrDetail, 'interview'>) {
  return <section className={styles.panel + ' space-y-3'}>
    <h2 className={styles.sectionTitle + ' flex items-center gap-2'}><ClipboardList size={17} className="text-primary" aria-hidden="true" />Đánh giá phỏng vấn</h2>
    {!interview ? <p className="text-sm text-muted-foreground">Chưa có lượt đánh giá phỏng vấn hoàn tất.</p> : <>
      <p className="text-sm">Lượt hoàn tất gần nhất · Lượt {interview.attempt} · {interview.readiness == null ? 'Chưa đủ dữ liệu tính điểm' : 'Mức đáp ứng ' + interview.readiness + '%'}</p>
      {interview.weightedTotal > 0 && <p className="text-sm text-muted-foreground">
        {interview.weightedMet} ÷ {interview.weightedTotal} × 100. Mục tiêu cốt lõi có trọng số 2, mục còn lại có trọng số 1.
      </p>}
      {interview.evidence.map((item, index) => <details key={index} className={styles.inset + ' ' + styles.disclosure + ' space-y-2 text-sm'}>
        <summary className="cursor-pointer font-medium">{item.criterion} <span className="text-muted-foreground">· {performanceLabels[item.performance] ?? item.performance}</span></summary>
        <p>{item.question}</p>
        {item.excerpt && <blockquote className={styles.quote}>“{item.excerpt}”</blockquote>}
        {item.rationale && <p className="text-muted-foreground">{item.rationale}</p>}
      </details>)}
      {!interview.evidence.length && <p className="text-sm text-muted-foreground">Lượt này chưa có đoạn trích đánh giá đã lưu.</p>}
    </>}
  </section>;
}
const performanceLabels: Record<string, string> = {
  AT_TARGET: 'Đạt yêu cầu', ABOVE: 'Vượt yêu cầu', BELOW: 'Dưới yêu cầu', UNDETERMINED: 'Chưa đủ bằng chứng',
};

function SkillBreakdown({ skill }: { skill: HrSkill }) {
  const metrics = [
    ['Mức JD yêu cầu', number(skill.required)], ['Trọng số', number(skill.weight)], ['Mức CV ước tính', number(skill.estimated)],
    ['Độ tương đồng', number(skill.similarity)], ['Hệ số chuyển đổi', number(skill.transfer)], ['Độ bao phủ', percent(skill.coverage)],
    ['Khoảng trống', percent(skill.gap)], ['Chỉ số ưu tiên', number(skill.priority)],
  ];
  return <details className="group py-2">
    <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-lg py-2 font-medium focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
      <span>{skill.name}</span>
      <span className="flex items-center gap-2 text-right text-xs text-muted-foreground">
        {alignmentLabels[skill.alignment] ?? skill.alignment}
        <ChevronDown size={16} className="shrink-0 group-open:rotate-180" aria-hidden="true" />
      </span>
    </summary>
    <div className="space-y-3 pb-3">
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {metrics.map(([label, value]) => <div key={label} className="rounded-lg bg-muted/50 p-2.5">
          <dt className="text-xs text-muted-foreground">{label}</dt><dd className="mt-1 font-semibold tabular-nums">{value}</dd>
        </div>)}
      </dl>
      {skill.jdExcerpts.map((value, index) => <blockquote key={'jd-' + index} className={styles.quote}><strong>JD</strong> · “{value}”</blockquote>)}
      {skill.cvExcerpts.map((value, index) => <blockquote key={'cv-' + index} className={styles.quote}><strong>CV</strong> · “{value}”</blockquote>)}
    </div>
  </details>;
}

export function CaseScoring({ id }: { id: string }) {
  const load = useCallback((signal: AbortSignal) => hrCases.detail(id, signal), [id]);
  const request = usePracticeRequest(load);
  if (request.state.status === 'loading') return <LoadingPanel>Đang tải dữ liệu tính điểm…</LoadingPanel>;
  if (request.state.status === 'error') return <RequestError title={request.state.message} retry={request.retry} />;
  const detail = request.state.data;
  return <div className="space-y-4">
    <div className={styles.profile + ' flex flex-wrap items-baseline justify-between gap-2'}>
      <div><h3 className="font-semibold">{detail.item.candidate}</h3><p className="text-muted-foreground">{detail.item.position}</p></div>
      <Link href={{ pathname: '/hr/reviews', query: { candidate: id } }} className="inline-flex items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline">Mở hồ sơ<ArrowUpRight size={15} aria-hidden="true" /></Link>
    </div>
    <MatchingScore detail={detail} />
    <section className={styles.panel}>
      <h2 className={styles.sectionTitle + ' pb-2'}>Chi tiết theo kỹ năng</h2>
      {detail.skills.length ? <div className="divide-y">{detail.skills.map(skill => <SkillBreakdown key={skill.id} skill={skill} />)}</div>
        : <p className="text-sm text-muted-foreground">Chưa có kết quả theo kỹ năng.</p>}
    </section>
    <InterviewMarks interview={detail.interview} />
  </div>;
}
