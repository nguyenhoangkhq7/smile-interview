import { isCriterionRecommended, type ObjectiveSuggestion } from '@/services/studyPlans';
import type { StudyTask } from './studyPlan';

export function buildStudyGaps(suggestions: readonly ObjectiveSuggestion[], tasks: readonly StudyTask[]) {
  const byObjective = new Map<string, StudyTask[]>();
  for (const task of tasks) {
    const objectiveId = task.gapSourceObjectiveId;
    if (!objectiveId) continue;
    const linked = byObjective.get(objectiveId) ?? [];
    linked.push(task);
    byObjective.set(objectiveId, linked);
  }

  return suggestions.map(objective => {
    const recommended = objective.criteria.filter(isCriterionRecommended);
    const linkedTasks = byObjective.get(objective.objectiveId) ?? [];
    const coveredIds = new Set(linkedTasks.flatMap(task =>
      task.checklist.flatMap(item => item.sourceCriterionId ? [item.sourceCriterionId] : [])));
    const remaining = recommended.filter(criterion => !coveredIds.has(criterion.criterionId)).length;
    const linkedTask = linkedTasks.find(task =>
      task.status !== 'DONE' && task.checklist.some(item =>
        recommended.some(criterion => criterion.criterionId === item.sourceCriterionId)))
      ?? linkedTasks.find(task => task.status !== 'DONE') ?? linkedTasks[0];

    return { skillId: objective.skillId, objective, recommended, coveredIds, remaining, linkedTask };
  });
}

export type StudyGap = ReturnType<typeof buildStudyGaps>[number];
