import type { CriterionSuggestion, ObjectiveSuggestion } from '@/services/studyPlans';

export function criterionTaskFields(objective: ObjectiveSuggestion, criterion: CriterionSuggestion) {
  const source = criterion.source ?? objective.source;
  return {
    skillId: objective.skillId,
    gapOrigin: { skillId: objective.skillId, objectiveId: objective.objectiveId,
      sessionId: source?.sessionId, attemptNumber: source?.attemptNumber },
    checklistOrigins: [{ sourceCriterionId: criterion.criterionId,
      sourceSessionId: criterion.source?.sessionId, sourceAttemptNumber: criterion.source?.attemptNumber }],
  };
}
