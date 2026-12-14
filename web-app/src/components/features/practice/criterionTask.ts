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

export function studyTitle(skill: string, goal: string) {
  const topic = goal.replace(/^hãy\s+/i, '').split(/[;\n]|\.(?:\s|$)/, 1)[0].trim();
  const title = 'Ôn luyện ' + skill + ' · ' + topic;
  return title.length <= 96 ? title : title.slice(0, 95).replace(/\s+\S*$/, '').trimEnd() + '…';
}

export function suggestedSteps(criterion: CriterionSuggestion, content: string) {
  const seen = new Set([content.trim(), criterion.goal.trim()]);
  return (criterion.studySteps ?? []).map(step => step.trim()).filter(step => {
    if (!step || step.length > 500 || seen.has(step)) return false;
    seen.add(step);
    return true;
  }).slice(0, 5);
}
