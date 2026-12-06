import { attemptLabels, InterviewAttempt } from '@/services/applicationProfiles';

export function formatProfileDate(value: string | null, includeTime = false) {
  if (!value) return 'Chưa có';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Chưa có';
  return new Intl.DateTimeFormat('vi-VN', {
    day: '2-digit', month: '2-digit', year: 'numeric',
    ...(includeTime ? { hour: '2-digit', minute: '2-digit' } as const : {}),
  }).format(date);
}

export function activeAttempt(attempts: InterviewAttempt[]) {
  return attempts.find(attempt => ['Not started', 'In progress'].includes(attempt.status));
}

export function finishedAttempt(attempt: InterviewAttempt) {
  return !['Not started', 'In progress'].includes(attempt.status);
}

export function isCvJdMatchingScore(score: unknown): score is number {
  return typeof score === 'number' && Number.isFinite(score) && score >= 0 && score <= 1;
}

export function searchText(value: string) {
  return value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd');
}

export { skillLabel } from '@/lib/skillLabels';

export function AttemptBadge({ attempt }: { attempt: InterviewAttempt }) {
  const endedWithoutAnswer = finishedAttempt(attempt) && attempt.answeredCount === 0;
  const neutral = 'bg-muted/70 text-muted-foreground ring-border';
  const color = endedWithoutAnswer ? neutral
    : attempt.status === 'In progress' ? 'bg-orange-soft text-orange-soft-text ring-orange-soft-border'
      : attempt.status === 'Completed' ? 'bg-emerald-soft text-emerald-soft-text ring-emerald-soft-border'
        : attempt.status === 'Stopped early' ? 'bg-orange-soft text-orange-soft-text ring-orange-soft-border' : neutral;
  return <span className={`inline-flex max-w-full items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${color}`}>
    <span className="size-1.5 shrink-0 rounded-full bg-current" aria-hidden="true" />
    {endedWithoutAnswer ? 'Kết thúc trước khi trả lời' : attemptLabels[attempt.status]}
  </span>;
}
