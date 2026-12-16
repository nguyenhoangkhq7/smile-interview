'use client';

import { StudyBadge } from './StudyBadge';
import { Trash2, X } from 'lucide-react';
import { skillLabel } from '@/components/features/applications/applicationUi';
import { Dialog, DialogClose, DialogContent } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { CriterionSuggestion } from '@/services/studyPlans';
import styles from './practice.module.css';
import { hasVerifiedStudyCriteria, isSelfStudyTask, isStudyCriterion, type NewStudyTask, type StudyTask, type StudyTaskUpdate } from './studyPlan';
import { StudyTaskChecklist, type StudyTaskChecklistActions } from './StudyTaskChecklist';
import { StudyCriterionFooterActions, StudyTaskCriteria, type StudyTaskCriterionActions } from './StudyTaskCriteria';
import { StudyTaskResources, type StudyTaskResourceActions } from './StudyTaskResources';
import { TaskModalHeader } from './TaskModalHeader';
import { TaskNotesSection } from './TaskNotesSection';
import { DeleteStudyTaskDialog } from './DeleteStudyTaskDialog';
import { StudyTaskCreateDialog } from './StudyTaskCreateDialog';

interface PracticeTaskInspectorProps {
  profileId: string;
  task: StudyTask;
  className?: string;
  disabled: boolean;
  skillIds: readonly string[];
  onUpdate: (update: StudyTaskUpdate) => Promise<boolean>;
  onCreateSubtask: (task: NewStudyTask) => Promise<boolean>;
  onDelete: () => Promise<boolean>;
  checklist: StudyTaskChecklistActions;
  criterionActions: StudyTaskCriterionActions;
  hasOpenSubtasks: boolean;
  criterionSuggestions?: readonly CriterionSuggestion[];
  resources: StudyTaskResourceActions;
  onClose: () => void;
  nextRecheck?: () => void;
}

export function PracticeTaskInspector({
  task, profileId, className, disabled, skillIds, onUpdate, onCreateSubtask, onDelete, checklist, criterionActions, hasOpenSubtasks, criterionSuggestions, resources, onClose, nextRecheck,
}: PracticeTaskInspectorProps) {
  const criteria = task.checklist.filter(isStudyCriterion);
  const activities = task.checklist.filter(item => !isStudyCriterion(item));
  const managedCriterion = criteria.find(item => item.recheckState);
  const selfStudy = isSelfStudyTask(task);
  const criterionSkill = task.gapSourceSkillId ?? task.skillId;
  const canCompleteSelfStudy = selfStudy && task.status !== 'DONE';
  const blockedReason = activities.some(item => !item.isCompleted) ? 'Hoàn thành các mục checklist trước.'
    : hasOpenSubtasks ? 'Hoàn thành các đầu việc con trước.' : undefined;
  const canStart = task.status === 'TODO' && (!managedCriterion || managedCriterion.recheckState === 'STUDYING');
  const canFinishVerified = task.status !== 'DONE' && hasVerifiedStudyCriteria(task) && !hasOpenSubtasks;

  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent showCloseButton={false}
        className={cn(
          styles.taskDialog,
          'flex max-h-[calc(100dvh-1.5rem)] flex-col gap-0 overflow-clip bg-card p-0 text-card-foreground sm:max-w-[42rem]',
          className,
        )}>
        <div data-task-inspector="true" className="flex min-h-0 flex-col overflow-clip">
          <header className="flex shrink-0 items-start justify-between gap-2 border-b px-4 py-3 sm:px-5">
            <div className="min-w-0 flex-1 space-y-1.5">
              <StudyBadge task={task} />
              <TaskModalHeader task={task} skill={!selfStudy && criterionSkill ? skillLabel(criterionSkill) : undefined}
                disabled={disabled} onUpdate={onUpdate} />
            </div>
            <DialogClose render={<Button type="button" variant="ghost" size="icon-lg" aria-label="Đóng chi tiết đầu việc"
              title="Đóng" className="text-muted-foreground" />}>
              <X aria-hidden="true" />
            </DialogClose>
          </header>

          <div className="flex min-h-0 flex-col overflow-clip">
            <div className="min-h-0 divide-y overflow-y-auto overscroll-contain px-4 sm:px-5">
              {criteria.length > 0 && <div className="py-3.5">
                <StudyTaskCriteria items={criteria} profileId={profileId} taskId={task.id} actions={criterionActions} disabled={disabled} suggestions={criterionSuggestions} />
              </div>}
              {canFinishVerified && activities.some(item => !item.isCompleted) && (
                <p role="status" className="py-2.5 text-xs text-emerald-soft-text">
                  Tiêu chí đã được xác nhận đạt qua phỏng vấn. Bạn có thể giữ thẻ để hoàn thành tiếp checklist tự học hoặc đóng thẻ ngay.
                </p>
              )}
              {task.gapNeedsConfirmation && (
                <p role="status" className="py-2.5 text-xs text-muted-foreground">Kết quả phỏng vấn mới cho thấy kỹ năng đã cải thiện.</p>
              )}
              <div className="py-3.5">
                <TaskNotesSection task={task} disabled={disabled} onUpdate={onUpdate} />
              </div>
              <div className="py-3.5">
                <StudyTaskChecklist items={activities} actions={checklist} disabled={disabled} />
              </div>
              <div className="py-3.5">
                <StudyTaskResources items={task.resources} actions={resources} disabled={disabled} />
              </div>
              {selfStudy && (
                <div className="flex flex-wrap items-center justify-between gap-3 py-3.5">
                  <label className="flex min-w-0 items-center gap-3">
                    <span className="shrink-0 text-sm font-medium">Kỹ năng</span>
                    <select value={task.skillId ?? ''} disabled={disabled}
                      onChange={(event) => void onUpdate({ skillId: event.target.value || null })}
                      className="h-9 w-full min-w-0 max-w-56 rounded-lg border border-border-strong bg-input-bg px-2.5 text-base text-text-primary focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring disabled:opacity-60 md:text-sm">
                      <option value="">Chưa gắn kỹ năng</option>
                      {task.skillId && !skillIds.includes(task.skillId) && <option value={task.skillId}>{skillLabel(task.skillId)}</option>}
                      {skillIds.map((id) => <option key={id} value={id}>{skillLabel(id)}</option>)}
                    </select>
                  </label>
                  <StudyTaskCreateDialog parent={task} skillIds={skillIds} disabled={disabled} onCreate={onCreateSubtask} triggerVariant="outline" />
                </div>
              )}
            </div>
            <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t px-4 py-2.5 sm:px-5">
              <DeleteStudyTaskDialog title={task.title} disabled={disabled} onConfirm={onDelete}
                trigger={
                  <Button type="button" variant="ghostDestructive" disabled={disabled}>
                    <Trash2 aria-hidden="true" /> Xóa đầu việc
                  </Button>
                } />
              <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
                {canStart && <Button type="button" variant="outline" disabled={disabled}
                  onClick={() => void onUpdate({ status: 'IN_PROGRESS' })}>
                  {selfStudy ? 'Bắt đầu làm' : 'Bắt đầu ôn'}
                </Button>}
                {canCompleteSelfStudy && <Button type="button" variant={nextRecheck ? 'outline' : 'default'} disabled={disabled}
                  onClick={() => void onUpdate({ status: 'DONE' })}>Đánh dấu hoàn thành</Button>}
                {canFinishVerified && <Button type="button" variant="outline" disabled={disabled}
                  onClick={() => void onUpdate({ status: 'DONE' })}>Hoàn thành thẻ đã kiểm chứng</Button>}
                {managedCriterion && <StudyCriterionFooterActions item={managedCriterion} actions={criterionActions} disabled={disabled}
                  blockedReason={blockedReason} secondary={Boolean(nextRecheck)} />}
                {nextRecheck && <Button type="button" disabled={disabled} onClick={nextRecheck}>Kiểm chứng thẻ tiếp theo</Button>}
              </div>
            </footer>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
