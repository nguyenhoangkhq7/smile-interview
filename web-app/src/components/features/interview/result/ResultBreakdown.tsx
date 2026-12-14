'use client';

import { useState } from 'react';
import { pair } from '@/lib/interviewAxes';
import Link from 'next/link';
import { BookOpen, ChevronDown, RotateCcw } from 'lucide-react';
import { skillLabel } from '@/components/features/applications/applicationUi';
import { Button, buttonVariants } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { ObjectiveReport } from '@/services/evidenceInterview';
import { FindingList, ResultFilter } from './ResultControls';
import {
  assessmentLabels, assessmentStatus, cleanStudyRecommendation, depthLevelLabels, isBoilerplateClaim,
  resultReasons, skillStatuses, uniqueFindings, type ResultData,
} from './resultData';
import styles from './interview-result.module.css';

type Skill = ResultData['skills'][number];
type SkillFilter = 'all' | Skill['status'];
type Criterion = NonNullable<ObjectiveReport['criteria']>[number];

const skillPageSize = 6;
const badgeClass = 'max-w-full rounded-full border px-2.5 py-0.5 text-xs font-semibold leading-5';
const hintTone = 'border-emerald-soft-border bg-emerald-soft text-emerald-soft-text';

function skillName(skill: Skill) {
  return skillLabel(skill.id, null, skill.objectives.flatMap(objective => objective.jd_evidence_spans));
}

function CriterionRow({ criterion }: { criterion: Criterion }) {
  const status = assessmentStatus(criterion.assessment);
  const hasHint = status === 'strong' && criterion.hinted && !criterion.transfer_verified;
  const label = criterion.follow_up_status === 'NO_OPPORTUNITY' ? 'Chưa có lượt bổ sung'
    : criterion.follow_up_status === 'AWAITING_ANSWER' ? 'Đang chờ trả lời bổ sung'
      : hasHint ? 'Đạt (có gợi ý)' : assessmentLabels[criterion.assessment];

  return (
    <li className="flex flex-wrap items-start gap-x-3 gap-y-1.5 rounded-lg bg-secondary p-2.5 text-sm">
      <span className="min-w-0 basis-44 grow leading-relaxed wrap-anywhere">
        {criterion.at_target ?? criterion.description}
        {criterion.essential === false && <span className="ml-2 text-xs text-muted-foreground">Bổ sung</span>}
      </span>
      <span className={cn(badgeClass, hasHint ? hintTone : skillStatuses[status].tone)}>{label}</span>
    </li>
  );
}

function ObjectiveDetails({ objective, criteria }: { objective: ObjectiveReport; criteria: Criterion[] }) {
  const claim = isBoilerplateClaim(objective.claim, objective.skill_id) ? '' : objective.claim;
  const depth = objective.target_depth && depthLevelLabels[objective.target_depth];
  const target = pair(objective.target_depth, objective.target_difficulty);
  const reason = objective.assessment === 'INSUFFICIENT_EVIDENCE' && objective.stop_reason
    && objective.stop_reason !== 'SUFFICIENT_EVIDENCE' && resultReasons[objective.stop_reason];
  if (!claim && !depth && !criteria.length && !reason) return null;

  return (
    <div className="space-y-2">
      {claim && <p className="text-sm font-medium wrap-anywhere">{claim}</p>}
      {depth && <p className="text-xs text-muted-foreground">{target ? `Mục tiêu · ${depth} · Độ khó D${objective.target_difficulty}` : depth}</p>}
      {criteria.length > 0 && <ul className="space-y-1.5">{criteria.map(criterion => <CriterionRow key={criterion.criterion_id} criterion={criterion} />)}</ul>}
      {reason && <p className="text-sm text-(--result-caution)">{reason}.</p>}
    </div>
  );
}

function SkillCard({ skill }: { skill: Skill }) {
  const criteria = skill.objectives.flatMap(objective => objective.criteria ?? []);
  const hasEssentialMeta = criteria.length > 0 && criteria.every(criterion => typeof criterion.essential === 'boolean');
  const counted = hasEssentialMeta ? criteria.filter(criterion => criterion.essential) : criteria;
  const passed = counted.filter(criterion => assessmentStatus(criterion.assessment) === 'strong').length;
  const visible = (criterion: Criterion) => !hasEssentialMeta || criterion.essential || criterion.assessment !== 'NOT_ASSESSED';
  const visibleCount = criteria.filter(visible).length;
  const hasDetails = visibleCount > 0 || skill.objectives.some(objective =>
    !isBoilerplateClaim(objective.claim, objective.skill_id) || Boolean(objective.target_depth && depthLevelLabels[objective.target_depth])
    || (objective.assessment === 'INSUFFICIENT_EVIDENCE' && Boolean(objective.stop_reason && objective.stop_reason !== 'SUFFICIENT_EVIDENCE' && resultReasons[objective.stop_reason])),
  );
  const isCore = skill.objectives.some(objective => objective.is_core || (objective.importance_weight ?? 0) >= 0.7);
  const hasHint = skill.status === 'strong' && skill.hinted;
  const status = skillStatuses[skill.status];

  return (
    <article className={cn(styles.panel, 'p-4')}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <h3 className="text-base font-semibold wrap-anywhere">{skillName(skill)}</h3>
          <p className="mt-1 text-sm text-muted-foreground">
            {skill.questionCount} câu hỏi{isCore && ' · Cốt lõi'}
          </p>
        </div>
        <span className={cn(badgeClass, hasHint ? hintTone : status.tone)}>{hasHint ? 'Đạt (có gợi ý)' : status.label}</span>
      </div>
      {counted.length > 0 && (
        <p className="mt-2 text-sm text-muted-foreground">
          Đạt <strong className="font-semibold text-foreground">{passed}/{counted.length}</strong> tiêu chí{hasEssentialMeta && ' bắt buộc'}
        </p>
      )}
      {hasDetails && (
        <details className="group mt-3 border-t pt-1.5">
          <summary className={cn(styles.disclosure, 'flex min-h-8 items-center justify-between gap-2 rounded-sm text-sm font-semibold text-(--result-link)')}>
            {visibleCount > 0 ? `Xem tiêu chí (${visibleCount})` : 'Xem nội dung đánh giá'}
            <ChevronDown size={16} aria-hidden="true" className="shrink-0 group-open:rotate-180" />
          </summary>
          <div className="mt-2 space-y-3">
            {skill.objectives.map(objective => (
              <ObjectiveDetails key={objective.objective_id} objective={objective} criteria={(objective.criteria ?? []).filter(visible)} />
            ))}
          </div>
        </details>
      )}
    </article>
  );
}

export function ResultSkills({ skills }: { skills: ResultData['skills'] }) {
  const [filter, setFilter] = useState<SkillFilter>('all');
  const [limit, setLimit] = useState(skillPageSize);
  const filtered = filter === 'all' ? skills : skills.filter(skill => skill.status === filter);
  const statuses = [...new Set(skills.map(skill => skill.status))];
  const filters: { id: SkillFilter; label: string }[] = [
    { id: 'all', label: 'Tất cả' },
    ...statuses.map(id => ({ id, label: skillStatuses[id].label })),
  ];

  return (
    <section id="skills" aria-labelledby="result-skills-title" className={cn(styles.section, 'space-y-3')}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="result-skills-title" className="text-xl font-bold tracking-tight sm:text-2xl">
          Kỹ năng <span className="ml-1 text-sm font-medium text-muted-foreground">({skills.length})</span>
        </h2>
        {statuses.length > 1 && <ResultFilter options={filters} value={filter} label="Kết quả kỹ năng" onChange={value => { setFilter(value); setLimit(skillPageSize); }} />}
      </div>
      <div className="grid items-start gap-3 md:grid-cols-2">
        {filtered.slice(0, limit).map(skill => <SkillCard key={skill.id} skill={skill} />)}
      </div>
      {filtered.length > limit && <Button variant="outline" className="h-10 bg-card" onClick={() => setLimit(limit + skillPageSize)}>Xem thêm {filtered.length - limit} kỹ năng</Button>}
    </section>
  );
}

export function ResultStudy({ data, studyHref, profileId, busy, error, onRetry }: {
  data: ResultData;
  studyHref: string;
  profileId?: string;
  busy: boolean;
  error: string;
  onRetry: () => void;
}) {
  const groups = data.skills.map(skill => ({
    skill,
    recommendations: uniqueFindings(skill.objectives.flatMap(objective =>
      (objective.study_recommendations ?? []).map(cleanStudyRecommendation),
    )),
  })).filter(group => group.recommendations.length > 0);
  const grouped = new Set(groups.flatMap(group => group.recommendations));
  const additional = uniqueFindings([
    ...(data.coaching?.actionable_study_steps ?? []),
    ...data.recommendations.map(cleanStudyRecommendation),
  ]).filter(item => !grouped.has(item));

  return (
    <section id="study" aria-labelledby="result-study-title" className={cn(styles.section, styles.panel, 'space-y-4 p-4 sm:p-5')}>
      <h2 id="result-study-title" className="text-xl font-bold tracking-tight sm:text-2xl">Ôn tập và bước tiếp theo</h2>
      {additional.length > 0 && <FindingList items={additional} />}
      {groups.length > 0 && (
        <div className="grid gap-3 md:grid-cols-2">
          {groups.map(({ skill, recommendations }) => (
            <div key={skill.id} className="min-w-0 space-y-2 rounded-lg border bg-secondary p-3">
              <h3 className="text-base font-semibold wrap-anywhere">{skillName(skill)}</h3>
              <FindingList items={recommendations} preview={2} />
            </div>
          ))}
        </div>
      )}
      <div className="flex flex-wrap gap-2 print:hidden">
        <Link href={studyHref} className={cn(buttonVariants(), 'h-10 px-3')}>
          <BookOpen aria-hidden="true" /> Mở kế hoạch ôn tập
        </Link>
        {profileId ? (
          <Button variant="outline" className="h-10 bg-card px-3" disabled={busy} onClick={onRetry}>
            <RotateCcw aria-hidden="true" /> {busy ? 'Đang tạo lượt…' : 'Phỏng vấn lượt mới'}
          </Button>
        ) : (
          <Link href="/interview/new" className={cn(buttonVariants({ variant: 'outline' }), 'h-10 bg-card px-3')}>
            <RotateCcw aria-hidden="true" /> Phỏng vấn mới
          </Link>
        )}
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </section>
  );
}
