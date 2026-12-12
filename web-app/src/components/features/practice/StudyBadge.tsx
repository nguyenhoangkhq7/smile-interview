import { BookOpen, BookOpenCheck, Clock3, ScanSearch, ShieldCheck, Target } from 'lucide-react';
import { isSelfStudyTask, type StudyTask } from './studyPlan';
import styles from './practice.module.css';

function badgeFor(task: StudyTask) {
  if (isSelfStudyTask(task)) return task.status === 'DONE'
    ? { icon: BookOpenCheck, label: 'Đã tự ôn', tone: 'done' }
    : { icon: BookOpen, label: 'Tự ôn', tone: 'self' };
  const state = task.checklist.find(item => item.recheckState)?.recheckState;
  switch (state) {
    case 'VERIFIED': return { icon: ShieldCheck, label: 'Đã kiểm chứng', tone: 'verified' };
    case 'READY': return { icon: Clock3, label: 'Chờ kiểm chứng', tone: 'waiting' };
    case 'FOLLOW_UP': return { icon: ScanSearch, label: 'Cần xác nhận thêm', tone: 'waiting' };
    default: return { icon: Target, label: 'Cần kiểm chứng', tone: 'criterion' };
  }
}

export function StudyBadge({ task, compact = false }: { task: StudyTask; compact?: boolean }) {
  const { icon: Icon, label, tone } = badgeFor(task);
  return (
    <span className={styles.studyBadge} data-tone={tone} title={label} aria-label={compact ? label : undefined}>
      <Icon size={compact ? 14 : 12} strokeWidth={2} aria-hidden="true" />
      {!compact && label}
    </span>
  );
}
