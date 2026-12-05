import { isCriterionRecommended, type ObjectiveSuggestion } from '@/services/studyPlans';
import type { StudyChecklistItem, StudyTask } from './studyPlan';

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
    const linkedTasks = byObjective.get(objective.objectiveId) ?? [];
    const itemsByCriterion = new Map<string, StudyChecklistItem[]>();
    for (const task of linkedTasks) for (const item of task.checklist) {
      if (!item.sourceCriterionId) continue;
      const items = itemsByCriterion.get(item.sourceCriterionId) ?? [];
      items.push(item);
      itemsByCriterion.set(item.sourceCriterionId, items);
    }
    const coveredIds = new Set<string>();
    const reopenedIds = new Set<string>();
    const criteria = objective.criteria.map(criterion => {
      const items = itemsByCriterion.get(criterion.criterionId);
      if (!items?.length) return criterion;
      const latest = criterion.lastAssessment;
      const assessedAt = Date.parse(latest?.assessedAt ?? '');
      if (isCriterionRecommended(criterion) && latest && items.every(item =>
        item.isCompleted && Date.parse(item.completedAt ?? '') < assessedAt)) {
        reopenedIds.add(criterion.criterionId);
        return { ...criterion, source: latest };
      }
      coveredIds.add(criterion.criterionId);
      return criterion;
    });
    const recommended = criteria.filter(isCriterionRecommended);
    const remaining = recommended.filter(criterion => !coveredIds.has(criterion.criterionId)).length;
    const relatedTasks = linkedTasks.filter(task => task.checklist.some(item =>
      recommended.some(criterion => criterion.criterionId === item.sourceCriterionId)));
    const linkedTask = relatedTasks.find(task => task.status !== 'DONE') ?? relatedTasks[0];

    return { skillId: objective.skillId, objective: { ...objective, criteria },
      recommended, coveredIds, reopenedIds, remaining, linkedTask };
  });
}

export type StudyGap = ReturnType<typeof buildStudyGaps>[number];
