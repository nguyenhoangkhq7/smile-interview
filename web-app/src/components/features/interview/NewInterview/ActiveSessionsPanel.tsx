'use client';

import { useState } from 'react';
import Link from 'next/link';
import {
  Briefcase,
  Clock,
  FileText,
  FolderClock,
  FolderOpen,
  Loader2,
  Play,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { Button, buttonVariants } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { cn } from '@/lib/utils';
import {
  TIME_FILTER_LABELS,
  filterSessionsByTime,
  formatSessionDate,
  hasDistinctJdLabel,
  type ActiveSession,
  type SessionKind,
  type TimeFilter,
} from './activeSessions';

export type { ActiveSession, SessionKind, SessionStage } from './activeSessions';

interface ActiveSessionsPanelProps {
  sessions: ActiveSession[];
  deletingSessionId?: string | null;
  deletingAllDrafts?: boolean;
  onViewAssessment: (sessionId: string) => void;
  onDeleteDraft: (sessionId: string) => void;
  onDeleteAllDrafts: () => void;
}

function StageBadge({ session }: { session: ActiveSession }) {
  if (session.kind === 'interview') {
    return (
      <Badge
        variant="outline"
        className="shrink-0 gap-1 border-emerald-300/70 bg-emerald-500/10 text-[11px] font-medium text-emerald-700 dark:border-emerald-500/30 dark:text-emerald-300"
      >
        <Play size={10} />
        Đang phỏng vấn
      </Badge>
    );
  }

  if (session.stage === 'ASSESSED') {
    return (
      <Badge
        variant="outline"
        className="shrink-0 gap-1 border-amber-300/70 bg-amber-500/10 text-[11px] font-medium text-amber-800 dark:border-amber-500/30 dark:text-amber-300"
      >
        <Sparkles size={10} />
        Chưa lưu hồ sơ
      </Badge>
    );
  }

  return (
    <Badge
      variant="outline"
      className="shrink-0 gap-1 border-blue-300/70 bg-blue-500/10 text-[11px] font-medium text-blue-700 dark:border-blue-500/30 dark:text-blue-300"
    >
      <FileText size={10} />
      Chưa phân tích
    </Badge>
  );
}

interface SessionCardProps {
  session: ActiveSession;
  deleting: boolean;
  bulkBusy: boolean;
  onViewAssessment: (id: string) => void;
  onDeleteDraft: (id: string) => void;
  onNavigate?: () => void;
}

function SessionCard({
  session,
  deleting,
  bulkBusy,
  onViewAssessment,
  onDeleteDraft,
  onNavigate,
}: SessionCardProps) {
  const showJdRow = hasDistinctJdLabel(session.roleTitle, session.jdFilename);
  const titleText =
    session.kind === 'interview' && session.applicationProfileTitle
      ? session.applicationProfileTitle
      : session.roleTitle;
  const interviewContext = [
    session.applicationProfileCompany,
    session.attemptNumber != null ? `Lượt ${session.attemptNumber}` : null,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <div className="rounded-xl border border-border bg-card p-3.5 shadow-sm transition-colors hover:border-brand-orange/35">
      <div className="flex items-start justify-between gap-2.5">
        <div className="min-w-0 flex-1 space-y-0.5">
          <strong
            className="line-clamp-2 block break-words text-sm font-semibold leading-snug text-foreground"
            title={titleText}
          >
            {titleText}
          </strong>
          {session.kind === 'interview' && interviewContext && (
            <p className="truncate text-xs text-muted-foreground" title={interviewContext}>
              {interviewContext}
            </p>
          )}
        </div>
        <StageBadge session={session} />
      </div>

      <div className="mt-2.5 space-y-1 text-xs text-muted-foreground">
        <div className="flex min-w-0 items-center gap-2">
          <FileText size={13} className="shrink-0 text-brand-orange" aria-hidden="true" />
          <span className="min-w-0 flex-1 truncate" title={session.cvFilename}>
            {session.cvFilename}
          </span>
        </div>
        {showJdRow && (
          <div className="flex min-w-0 items-center gap-2">
            <Briefcase size={13} className="shrink-0 text-blue-500" aria-hidden="true" />
            <span className="min-w-0 flex-1 truncate" title={session.jdFilename}>
              {session.jdFilename}
            </span>
          </div>
        )}
      </div>

      <div className="mt-2.5 mb-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted-foreground">
        <span className="inline-flex items-center gap-1">
          <Clock size={11} aria-hidden="true" />
          Tạo lúc: {formatSessionDate(session.date)}
        </span>
        {session.kind === 'interview' && (
          <span>· {session.answeredCount} câu đã trả lời</span>
        )}
      </div>

      {session.kind === 'draft' ? (
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            disabled={deleting || bulkBusy}
            onClick={() => onViewAssessment(session.sessionId)}
            className="h-8 flex-1 border-brand-orange/40 text-xs font-medium text-brand-orange hover:bg-brand-orange/10 hover:text-brand-orange"
          >
            <Sparkles size={13} className="mr-1.5 shrink-0" />
            {session.stage === 'ASSESSED' ? 'Xem kết quả & Lưu hồ sơ' : 'Phân tích CV/JD'}
          </Button>
          {session.canDelete && (
            <Button
              size="icon-sm"
              variant="ghost"
              disabled={deleting || bulkBusy}
              onClick={() => onDeleteDraft(session.sessionId)}
              aria-label={`Xóa bản nháp ${titleText}`}
              title="Xóa bản nháp"
              className="h-8 w-8 shrink-0 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
            >
              {deleting ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
            </Button>
          )}
        </div>
      ) : (
        <div className="flex items-center gap-2">
          <Link
            href={`/interview/session/${session.sessionId}`}
            onClick={onNavigate}
            className={cn(
              buttonVariants({ size: 'sm' }),
              'h-8 flex-1 bg-emerald-600 text-xs text-white hover:bg-emerald-700 dark:bg-brand-green dark:text-background dark:hover:bg-brand-green/85'
            )}
          >
            <Play size={12} fill="currentColor" className="mr-1.5 shrink-0" />
            Tiếp tục phỏng vấn
          </Link>
          {session.applicationProfileId && (
            <Link
              href={`/applications/${session.applicationProfileId}`}
              onClick={onNavigate}
              className={cn(buttonVariants({ variant: 'outline', size: 'sm' }), 'h-8 shrink-0 text-xs')}
            >
              <FolderOpen size={13} className="mr-1" aria-hidden="true" />
              Hồ sơ
            </Link>
          )}
        </div>
      )}
    </div>
  );
}

interface DeleteAllDraftsBarProps {
  count: number;
  busy: boolean;
  onConfirmDeleteAll: () => void;
}

function DeleteAllDraftsControl({ count, busy, onConfirmDeleteAll }: DeleteAllDraftsBarProps) {
  const [confirming, setConfirming] = useState(false);

  if (count < 2) return null;

  if (!confirming) {
    return (
      <Button
        type="button"
        variant="ghost"
        size="sm"
        disabled={busy}
        onClick={() => setConfirming(true)}
        className="h-7 px-2 text-xs text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
      >
        <Trash2 size={12} className="mr-1" />
        {busy ? 'Đang xóa…' : 'Xóa tất cả nháp'}
      </Button>
    );
  }

  return (
    <div className="flex items-center gap-1.5">
      <span className="text-[11px] font-medium text-destructive">Xóa {count} nháp?</span>
      <Button
        type="button"
        variant="destructive"
        size="sm"
        disabled={busy}
        onClick={() => {
          onConfirmDeleteAll();
          setConfirming(false);
        }}
        className="h-6 px-2 text-[11px]"
      >
        {busy ? 'Đang xóa…' : 'Xác nhận'}
      </Button>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        disabled={busy}
        onClick={() => setConfirming(false)}
        className="h-6 px-2 text-[11px]"
      >
        Hủy
      </Button>
    </div>
  );
}

export function ActiveSessionsPanel({
  sessions,
  deletingSessionId = null,
  deletingAllDrafts = false,
  onViewAssessment,
  onDeleteDraft,
  onDeleteAllDrafts,
}: ActiveSessionsPanelProps) {
  const [isExpanded, setIsExpanded] = useState(false);
  const [showAllModal, setShowAllModal] = useState(false);
  const [preferredTab, setPreferredTab] = useState<SessionKind>('draft');
  const [timeFilter, setTimeFilter] = useState<TimeFilter>('all');

  if (sessions.length === 0) {
    return null;
  }

  const drafts = sessions.filter((s) => s.kind === 'draft');
  const interviews = sessions.filter((s) => s.kind === 'interview');
  const hasBoth = drafts.length > 0 && interviews.length > 0;
  const activeTab: SessionKind =
    preferredTab === 'interview' && interviews.length > 0
      ? 'interview'
      : drafts.length > 0
      ? 'draft'
      : 'interview';

  const currentTabItems = activeTab === 'draft' ? drafts : interviews;
  const displayedSessions = currentTabItems.slice(0, 5);
  const modalFilteredSessions = filterSessionsByTime(currentTabItems, timeFilter);

  const panelTitle = hasBoth
    ? 'Chưa hoàn tất'
    : drafts.length > 0
    ? 'Bản nháp chưa lưu'
    : 'Phỏng vấn đang dở';

  const triggerCount = hasBoth ? sessions.length : currentTabItems.length;

  return (
    <>
      {!isExpanded ? (
        <button
          type="button"
          onClick={() => setIsExpanded(true)}
          className="fixed right-6 bottom-6 z-40 flex items-center gap-2 rounded-full border border-brand-orange/35 bg-card/95 px-4 py-2.5 text-sm font-semibold text-foreground shadow-lg backdrop-blur transition-all hover:-translate-y-0.5 hover:border-brand-orange hover:shadow-xl"
        >
          {drafts.length > 0 ? (
            <FolderClock size={17} className="text-brand-orange" aria-hidden="true" />
          ) : (
            <Play size={16} className="text-emerald-600 dark:text-brand-green" aria-hidden="true" />
          )}
          <span>{panelTitle}</span>
          <Badge variant="secondary" className="bg-brand-orange/12 px-1.5 py-0 text-xs font-bold text-brand-orange">
            {triggerCount}
          </Badge>
        </button>
      ) : (
        <div className="fixed right-4 bottom-20 z-40 flex max-h-[540px] w-[420px] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-2xl border border-border bg-card shadow-2xl animate-fade-up sm:right-6 sm:bottom-24">
          <div className="flex items-center justify-between border-b border-border bg-muted/35 px-4 py-3">
            <div className="flex items-center gap-2">
              {activeTab === 'draft' ? (
                <FolderClock size={17} className="text-brand-orange" aria-hidden="true" />
              ) : (
                <Play size={16} className="text-emerald-600 dark:text-brand-green" aria-hidden="true" />
              )}
              <span className="text-sm font-bold text-foreground">{panelTitle}</span>
              <Badge variant="secondary" className="bg-brand-orange/12 px-1.5 py-0 text-brand-orange">
                {triggerCount}
              </Badge>
            </div>
            <Button
              size="icon"
              variant="ghost"
              aria-label="Đóng bảng"
              onClick={() => setIsExpanded(false)}
              className="size-7 rounded-full text-muted-foreground"
            >
              <X size={16} />
            </Button>
          </div>

          {hasBoth && (
            <div className="grid grid-cols-2 gap-1 border-b border-border bg-muted/20 p-1.5">
              <button
                type="button"
                onClick={() => setPreferredTab('draft')}
                className={cn(
                  'rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors',
                  activeTab === 'draft'
                    ? 'bg-card text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                )}
              >
                Chưa lưu hồ sơ ({drafts.length})
              </button>
              <button
                type="button"
                onClick={() => setPreferredTab('interview')}
                className={cn(
                  'rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors',
                  activeTab === 'interview'
                    ? 'bg-card text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                )}
              >
                Đang phỏng vấn ({interviews.length})
              </button>
            </div>
          )}

          {activeTab === 'draft' && (
            <div className="flex items-center justify-between gap-2 border-b border-border/60 bg-muted/15 px-4 py-2">
              <span className="text-[11px] text-muted-foreground">
                Phân tích CV/JD chưa lưu thành hồ sơ
              </span>
              <DeleteAllDraftsControl
                count={drafts.length}
                busy={deletingAllDrafts || Boolean(deletingSessionId)}
                onConfirmDeleteAll={onDeleteAllDrafts}
              />
            </div>
          )}

          <div className="flex-1 space-y-2.5 overflow-y-auto p-3.5">
            {displayedSessions.map((session) => (
              <SessionCard
                key={session.sessionId}
                session={session}
                deleting={deletingSessionId === session.sessionId}
                bulkBusy={deletingAllDrafts}
                onViewAssessment={(id) => {
                  onViewAssessment(id);
                  setIsExpanded(false);
                }}
                onDeleteDraft={onDeleteDraft}
                onNavigate={() => setIsExpanded(false)}
              />
            ))}

            {currentTabItems.length > 5 && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setShowAllModal(true)}
                className="w-full text-xs"
              >
                Xem tất cả {currentTabItems.length} mục
              </Button>
            )}

            <div className="flex items-center justify-between border-t border-border/60 pt-2.5 text-xs">
              <Link
                href="/applications"
                onClick={() => setIsExpanded(false)}
                className="font-medium text-muted-foreground hover:text-foreground hover:underline"
              >
                Hồ sơ ứng tuyển →
              </Link>
              <Link
                href="/history"
                onClick={() => setIsExpanded(false)}
                className="font-semibold text-brand-orange hover:underline"
              >
                Lịch sử phỏng vấn →
              </Link>
            </div>
          </div>
        </div>
      )}

      <Dialog open={showAllModal} onOpenChange={setShowAllModal}>
        <DialogContent className="flex max-h-[85vh] max-w-[740px] flex-col p-0">
          <DialogHeader className="flex flex-col gap-3 border-b border-border px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-0.5">
              <DialogTitle className="text-lg font-bold text-foreground">
                {activeTab === 'draft'
                  ? `Bản nháp chưa lưu hồ sơ (${drafts.length})`
                  : `Lượt phỏng vấn đang dở (${interviews.length})`}
              </DialogTitle>
              <p className="text-xs text-muted-foreground">
                {activeTab === 'draft'
                  ? 'Mở lại kết quả phân tích CV/JD để lưu hồ sơ hoặc xóa các bản nháp không dùng nữa.'
                  : 'Tiếp tục các lượt phỏng vấn bạn đang thực hiện dở.'}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 sm:mr-6">
              {activeTab === 'draft' && (
                <DeleteAllDraftsControl
                  count={drafts.length}
                  busy={deletingAllDrafts || Boolean(deletingSessionId)}
                  onConfirmDeleteAll={onDeleteAllDrafts}
                />
              )}
              <Select
                value={timeFilter}
                onValueChange={(val) => setTimeFilter((val as TimeFilter) ?? 'all')}
              >
                <SelectTrigger className="h-8 w-40 text-xs">
                  <SelectValue>{TIME_FILTER_LABELS[timeFilter]}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">{TIME_FILTER_LABELS.all}</SelectItem>
                  <SelectItem value="today">{TIME_FILTER_LABELS.today}</SelectItem>
                  <SelectItem value="week">{TIME_FILTER_LABELS.week}</SelectItem>
                  <SelectItem value="month">{TIME_FILTER_LABELS.month}</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </DialogHeader>

          {hasBoth && (
            <div className="flex gap-2 border-b border-border bg-muted/20 px-6 py-2">
              <button
                type="button"
                onClick={() => setPreferredTab('draft')}
                className={cn(
                  'rounded-lg px-3 py-1 text-xs font-medium transition-colors',
                  activeTab === 'draft'
                    ? 'bg-card text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                )}
              >
                Chưa lưu hồ sơ ({drafts.length})
              </button>
              <button
                type="button"
                onClick={() => setPreferredTab('interview')}
                className={cn(
                  'rounded-lg px-3 py-1 text-xs font-medium transition-colors',
                  activeTab === 'interview'
                    ? 'bg-card text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                )}
              >
                Đang phỏng vấn ({interviews.length})
              </button>
            </div>
          )}

          <div className="flex-1 space-y-4 overflow-y-auto p-6">
            {modalFilteredSessions.length === 0 ? (
              <p className="py-12 text-center text-sm text-muted-foreground">
                Không tìm thấy mục nào phù hợp với bộ lọc thời gian.
              </p>
            ) : (
              <div className="grid gap-3.5 sm:grid-cols-2">
                {modalFilteredSessions.map((session) => (
                  <SessionCard
                    key={session.sessionId}
                    session={session}
                    deleting={deletingSessionId === session.sessionId}
                    bulkBusy={deletingAllDrafts}
                    onViewAssessment={(id) => {
                      onViewAssessment(id);
                      setShowAllModal(false);
                      setIsExpanded(false);
                    }}
                    onDeleteDraft={onDeleteDraft}
                    onNavigate={() => {
                      setShowAllModal(false);
                      setIsExpanded(false);
                    }}
                  />
                ))}
              </div>
            )}
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
