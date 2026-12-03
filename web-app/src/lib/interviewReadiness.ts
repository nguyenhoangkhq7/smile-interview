import type { Assessment } from '@/services/evidenceInterview';

export interface ReadinessObjective {
  skillId: string;
  assessment: Assessment;
  isCore?: boolean | null;
  importanceWeight?: number | null;
  observedRisk: boolean;
}

export function assessmentStatus(value: Assessment) {
  switch (value) {
    case 'DEMONSTRATED_AT_TARGET':
    case 'DEMONSTRATED_ABOVE_TARGET': return 'strong';
    case 'DEMONSTRATED_BELOW_TARGET':
    case 'NOT_DEMONSTRATED': return 'weak';
    case 'INSUFFICIENT_EVIDENCE': return 'partial';
    default: return 'unchecked';
  }
}

export function summarizeReadiness(objectives: readonly ReadinessObjective[]) {
  let weightedMet = 0;
  let weightedTotal = 0;
  let riskWeight = 0;
  let coreTotal = 0;
  let coreMet = 0;
  let coreRiskCount = 0;
  let assessedCount = 0;
  let achievedCount = 0;
  let inconclusiveCount = 0;
  let inconclusiveWithRiskCount = 0;
  const skills = new Map<string, Set<ReturnType<typeof assessmentStatus>>>();

  for (const objective of objectives) {
    const status = assessmentStatus(objective.assessment);
    const skill = skills.get(objective.skillId) ?? new Set<ReturnType<typeof assessmentStatus>>();
    skill.add(status);
    skills.set(objective.skillId, skill);
    const isCore = Boolean(objective.isCore || (objective.importanceWeight ?? 0) >= 0.7);
    const weight = isCore ? 2 : 1;

    if (status === 'strong' || status === 'weak') {
      assessedCount++;
      weightedTotal += weight;
      if (isCore) coreTotal++;
      if (status === 'strong') {
        achievedCount++;
        weightedMet += weight;
        if (isCore) coreMet++;
      }
    } else if (status === 'partial') {
      inconclusiveCount++;
      if (objective.observedRisk) {
        inconclusiveWithRiskCount++;
        riskWeight += weight;
        if (isCore) coreRiskCount++;
      }
    }
  }

  const interviewedTotal = objectives.length;
  const coveragePercent = interviewedTotal ? Math.round(assessedCount / interviewedTotal * 100) : 0;
  const percent = weightedTotal ? Math.round(weightedMet / weightedTotal * 100) : null;
  const provisionalPercent = weightedTotal + riskWeight
    ? Math.round(weightedMet / (weightedTotal + riskWeight) * 100) : null;
  const hasCoreWeight = objectives.some(o => typeof o.isCore === 'boolean' || typeof o.importanceWeight === 'number');
  const hasConclusiveWeighted = hasCoreWeight && percent !== null;
  const hasHiddenRisk = inconclusiveWithRiskCount > 0;
  const allConclusive = skills.size > 0 && [...skills.values()].every(statuses =>
    statuses.has('weak') || (statuses.size === 1 && statuses.has('strong')));
  const isLowCoverage = interviewedTotal > 0 && coveragePercent < 50;
  const candidatePercent = !assessedCount ? null : hasHiddenRisk ? provisionalPercent : hasConclusiveWeighted ? percent
    : assessedCount ? Math.round(achievedCount / assessedCount * 100) : null;
  const showPercent = (allConclusive || hasConclusiveWeighted || hasHiddenRisk) && !isLowCoverage;

  return {
    weightedReadiness: { percent, provisionalPercent, coreTotal, coreMet, coreRiskCount, conclusiveCount: assessedCount,
      inconclusiveCount, inconclusiveWithRiskCount, interviewedTotal, coveragePercent, hasCoreWeight },
    assessedCount, achievedCount,
    display: { showPercent, candidatePercent, allConclusive, hasConclusiveWeighted, hasHiddenRisk, isLowCoverage },
  };
}
