import Link from 'next/link';
import { ArrowRight, CalendarDays, FileText, FolderOpen } from 'lucide-react';
import { buttonVariants } from '@/components/ui/button';
import { historyScore, type SessionHistoryItem } from '@/services/historyService';
import { attemptLabels, type AttemptStatus } from '@/services/applicationProfiles';
import { cn } from '@/lib/utils';

const statusStyles: Record<AttemptStatus, string> = {
  'Not started': 'bg-muted text-muted-foreground',
  'In progress': 'bg-amber-50 text-amber-900 dark:bg-amber-300/12 dark:text-amber-200',
  Completed: 'bg-emerald-50 text-emerald-800 dark:bg-brand-green-light dark:text-brand-green',
  'Stopped early': 'bg-muted text-muted-foreground',
  Cancelled: 'bg-muted text-muted-foreground',
};

const dateFormat = new Intl.DateTimeFormat('vi-VN');

export function HistoryItemCard({ item }: { item: SessionHistoryItem }) {
  const isFinished = ['Completed', 'Stopped early', 'Cancelled'].includes(item.status);
  const isLegacyArchived = isFinished && !item.hasInterviewRun && !item.applicationProfileId;
  const isUnsavedDraft =
    !isFinished &&
    !item.applicationProfileId &&
    item.status === 'Not started' &&
    !item.hasInterviewRun &&
    !item.aiInterviewSessionId &&
    item.questions.length === 0;
  const sessionUrl = `/interview/session/${item.id}`;
  const date = new Date(item.date);
  return (
    <li className="grid gap-2.5 px-4 py-3 transition-colors hover:bg-muted/30 md:grid-cols-[minmax(0,1fr)_10.5rem_auto] md:items-center">
      <div className="min-w-0">
        <h3 className="text-sm leading-snug font-semibold wrap-anywhere">{item.roleTitle || item.cvFilename || 'Không rõ vị trí'}</h3>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          <time dateTime={item.date} className="inline-flex items-center gap-1 tabular-nums">
            <CalendarDays size={13} aria-hidden="true" />{Number.isNaN(date.getTime()) ? 'Chưa rõ ngày' : dateFormat.format(date)}
          </time>
          <span>{historyScore(item)?.label ?? 'Chưa có điểm'}</span>
          {item.applicationProfileId && (
            <Link href={`/applications/${item.applicationProfileId}`}
              className="inline-flex min-w-0 max-w-full items-center gap-1 text-foreground/75 hover:underline">
              <FolderOpen size={13} aria-hidden="true" className="shrink-0" />
              <span className="truncate">{item.applicationProfileTitle || 'Hồ sơ ứng tuyển'}{item.attemptNumber != null && ` · Lượt ${item.attemptNumber}`}</span>
            </Link>
          )}
        </div>
      </div>
      <span className={cn('inline-flex w-fit items-center gap-1.5 rounded-full px-2 py-1 text-xs leading-none font-medium', statusStyles[item.status])}>
        <span aria-hidden="true" className="size-1.5 shrink-0 rounded-full bg-current" />
        {isLegacyArchived ? 'Phiên cũ' : isUnsavedDraft ? (item.skillGapResults ? 'Chưa lưu hồ sơ' : 'Bản nháp') : attemptLabels[item.status]}
      </span>
      <div className="flex flex-wrap items-center gap-2 md:min-w-51 md:justify-end">
        {isLegacyArchived ? (
          <span className="text-xs text-muted-foreground">Báo cáo cũ đã ngừng hỗ trợ</span>
        ) : isUnsavedDraft ? (
          <Link
            href={`/interview/new?sessionId=${item.id}`}
            className={cn(buttonVariants({ variant: 'outline', size: 'sm' }), 'gap-1.5')}
          >
            {item.skillGapResults ? 'Xem kết quả & Lưu hồ sơ' : 'Phân tích CV/JD'}
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
        ) : (
          <>
            {!isFinished && !item.applicationProfileId && item.skillGapResults && (
              <Link href={`/interview/new?sessionId=${item.id}`} className={buttonVariants({ variant: 'ghost', size: 'sm' })}>
                Xem kết quả CV
              </Link>
            )}
            <Link href={isFinished ? `${sessionUrl}/result` : sessionUrl}
              className={cn(buttonVariants({ variant: 'outline', size: 'sm' }), 'gap-1.5')}>
              {isFinished ? <FileText size={14} aria-hidden="true" /> : null}
              {isFinished ? 'Xem báo cáo' : 'Tiếp tục'}
              {!isFinished ? <ArrowRight size={14} aria-hidden="true" /> : null}
            </Link>
          </>
        )}
      </div>
    </li>
  );
}
