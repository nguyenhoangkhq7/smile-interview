import { useMemo, useState } from 'react';
import { effectiveAlignment } from '@/components/features/applications/cvEvidenceDisplay';
import { jdSkillLabel, skillLabel } from '@/lib/skillLabels';
import type { SkillGapResult } from '@/services/cvJdMatching';

export type SkillSort = 'priority' | 'importance_weight' | 'alignment';
const alignmentOrder = { MISSING: 0, PARTIAL: 1, MATCH: 2 };

function skillRow(skill: SkillGapResult) {
  const alignment = effectiveAlignment(skill);
  const tasks = skill.job_tasks ?? [];
  return {
    skill,
    alignment,
    name: jdSkillLabel(skill),
    relatedName: skill.matched_cv_skill_id
      ? skillLabel(skill.matched_cv_skill_id, skill.matched_cv_skill_name, skill.cv_evidence_spans ?? []) : '',
    requiredTask: tasks.find(task => task.requirement_kind === 'REQUIRED' && task.evidence_spans?.some(span => span.trim())),
    pendingTask: tasks.find(task => task.cv_review?.needs_verification.length),
    reviewFirst: tasks.some(task => task.requirement_kind === 'REQUIRED'
      && (task.cv_review?.needs_verification.length || alignment !== 'MATCH')),
  };
}

export type SkillRow = ReturnType<typeof skillRow>;

function compareRows(a: SkillRow, b: SkillRow, sort: SkillSort) {
  const status = alignmentOrder[a.alignment] - alignmentOrder[b.alignment];
  if (sort === 'alignment') return status;
  return (b.skill[sort] ?? 0) - (a.skill[sort] ?? 0)
    || Number(b.reviewFirst) - Number(a.reviewFirst)
    || status;
}

export function useSkillComparison(skills: SkillGapResult[]) {
  const [sort, setSort] = useState<SkillSort>('priority');
  const rows = useMemo(() => skills.map(skillRow).sort((a, b) => compareRows(a, b, sort)), [skills, sort]);
  return { rows, sort, setSort };
}
