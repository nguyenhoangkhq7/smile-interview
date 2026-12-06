'use client';

import { useState } from 'react';
import { FileDown, OctagonX, RefreshCw } from 'lucide-react';
import { isAxiosError } from 'axios';
import { toast } from 'sonner';
import { useAiQualityReview } from '@/hooks/useAiQualityReview';
import { adminInterviews } from '@/services/adminInterviews';
import InterviewAiQuality from './InterviewAiQuality';
import InterviewEvaluation from './InterviewEvaluation';
import InterviewInputs from './InterviewInputs';
import InterviewMatching from './InterviewMatching';
import InterviewTranscript from './InterviewTranscript';
import SessionAuditExport from './SessionAuditExport';
import { printInterviewReport } from './printInterviewReport';
import { dateLabel, durationLabel, modeLabel, statusLabels, statusStyle } from './sessionDisplay';
import type { InterviewDetail } from './types';

const stages = [
  ['inputs', 'CV & JD đầu vào'],
  ['matching', 'Đối sánh & Skill Gap'],
  ['blueprint', 'Cấu hình phiên'],
  ['transcript', 'Transcript & Bằng chứng'],
  ['evaluation', 'Đánh giá cuối'],
  ['quality', 'Chất lượng AI'],
] as const;
type Stage = typeof stages[number][0];

function Fields({ title, items }: { title: string; items: readonly (readonly [string, string | number | null])[] }) {
  const known = items.filter(([, value]) => value !== null);
  return (
    <section className="space-y-3 rounded-xl bg-surface p-5 shadow-card-nested">
      <h2 className="font-semibold">{title}</h2>
      {known.length ? <dl className="grid gap-4 sm:grid-cols-2">
        {known.map(([label, value]) => <div key={label}>
          <dt className="text-xs text-text-secondary">{label}</dt>
          <dd className="break-words text-sm font-medium">{value}</dd>
        </div>)}
      </dl> : <p className="text-sm text-text-secondary">Chưa có dữ liệu đã lưu cho mục này.</p>}
    </section>
  );
}

export default function AdminInterviewDetail({ detail, onRefresh }: { detail: InterviewDetail; onRefresh: () => void }) {
  const [stage, setStage] = useState<Stage>(
    detail.finalized || detail.session.status === 'IN_PROGRESS' ? 'transcript' : 'inputs'
  );
  const [printError, setPrintError] = useState(false);
  const [stopDialogOpen, setStopDialogOpen] = useState(false);
  const [stopReason, setStopReason] = useState('');
  const [stopping, setStopping] = useState(false);
  const { session, inputs, blueprint } = detail;
  const qualityReview = useAiQualityReview(session.id);
  const policy = blueprint?.policy;
  const locked = !detail.finalized && stage === 'evaluation';
  const canForceStop = session.status === 'NOT_STARTED' || session.status === 'IN_PROGRESS';

  async function handleForceStop() {
    setStopping(true);
    try {
      await adminInterviews.forceStop(session.id, stopReason.trim() || undefined);
      setStopDialogOpen(false);
      setStopReason('');
      toast.success('Đã dừng cưỡng bức phiên phỏng vấn và mở khóa hồ sơ.');
      onRefresh();
    } catch (error) {
      const msg = isAxiosError<{ message?: string }>(error) && error.response?.data?.message
        ? error.response.data.message
        : 'Không thể dừng phiên phỏng vấn. Vui lòng thử lại.';
      toast.error(msg);
    } finally {
      setStopping(false);
    }
  }

  const panels = {
    inputs: <InterviewInputs id={session.id} inputs={inputs} />,
    matching: <InterviewMatching id={session.id} />,
    blueprint: <div className="space-y-4">
      <Fields title="Cấu hình đã lưu của phiên" items={[
        ['Tối đa số câu hỏi', blueprint?.maxQuestions ?? null],
        ['Thời lượng tối đa (giây)', blueprint?.durationSeconds ?? null],
        ['Tối đa câu hỏi mỗi kỹ năng', blueprint?.maxQuestionsPerObjective ?? null],
        ['Dạng câu hỏi', blueprint ? blueprint.questionMode ?? 'Tổng hợp' : null],
        ['Mục tiêu đánh giá', blueprint?.objectiveCount ?? null],
      ]} />
      {policy && <Fields title="Chính sách thích ứng của phiên" items={[
        ['Trọng số kỹ năng cốt lõi', policy.coreImportance],
        ['Tỷ lệ câu hỏi đào sâu dự phòng', policy.reserveFollowupFraction],
        ['Độ sâu dự phòng', policy.fallbackDepth],
        ['Số ngữ cảnh thất bại tối thiểu', policy.minFailureContexts],
        ['Câu hỏi mở rộng', policy.allowExtensionProbes === null ? null : policy.allowExtensionProbes ? 'Bật' : 'Tắt'],
      ]} />}
    </div>,
    transcript: <InterviewTranscript transcript={detail.transcript} />,
    evaluation: <InterviewEvaluation report={detail.report} />,
    quality: <InterviewAiQuality {...qualityReview} />,
  };

  return (
    <>
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-xl bg-surface p-5 shadow-card-nested">
        <div className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-xl font-semibold">{session.candidateName ?? 'Ứng viên không còn hồ sơ'}</h2>
            <span className={statusStyle(session.status) + ' rounded-full px-2 py-1 text-xs font-medium'}>
              {statusLabels[session.status]}
            </span>
          </div>
          <p className="break-all font-mono text-xs text-text-secondary">{session.id}</p>
          <p className="flex flex-wrap gap-x-3 text-sm">
            {session.roleTitle && <span>{session.roleTitle}</span>}
            {session.mode && <span>{modeLabel(session.mode)}</span>}
            {session.startedAt && <span>Bắt đầu {dateLabel(session.startedAt)}</span>}
            {session.endedAt && <span>Kết thúc {dateLabel(session.endedAt)}</span>}
            {session.startedAt && session.endedAt && <span>{durationLabel(session)}</span>}
            {session.userRating != null && <span>Ứng viên đánh giá {session.userRating}/5</span>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <SessionAuditExport sessionId={session.id} />
          {canForceStop && (
            <button
              type="button"
              onClick={() => setStopDialogOpen(true)}
              disabled={stopping}
              className="flex items-center gap-2 rounded-lg border border-destructive/30 bg-destructive-soft px-4 py-2 text-sm font-semibold text-destructive hover:bg-destructive-soft disabled:opacity-50 cursor-pointer"
            >
              <OctagonX className="size-4" aria-hidden="true" />
              Dừng phiên cưỡng bức
            </button>
          )}
          {detail.finalized
            ? <button type="button" onClick={() => setPrintError(!printInterviewReport(detail))}
                className="flex items-center gap-2 rounded-lg bg-status-info/12 px-4 py-2 text-sm font-semibold text-status-info cursor-pointer">
                <FileDown className="size-4" /> Xuất báo cáo PDF
              </button>
            : <button type="button" onClick={onRefresh}
                className="flex items-center gap-2 rounded-lg bg-recessed px-4 py-2 text-sm cursor-pointer">
                <RefreshCw className="size-4" /> Làm mới phiên
              </button>}
        </div>
      </section>
      {printError && <p role="alert" className="text-sm text-destructive">Trình duyệt đã chặn cửa sổ báo cáo. Hãy cho phép cửa sổ bật lên và thử lại.</p>}
      <div role="group" aria-label="Các phần chi tiết phiên" className="grid gap-2 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-6">
        {stages.map(([id, label]) => (
          <button type="button" key={id} aria-pressed={stage === id} onClick={() => setStage(id)}
            className={stage === id
              ? 'rounded-xl bg-accent px-4 py-3 text-left text-sm font-semibold text-accent-foreground cursor-pointer'
              : 'rounded-xl bg-surface px-4 py-3 text-left text-sm font-semibold text-status-info shadow-card-nested hover:bg-control-hover cursor-pointer'}>
            {label}
          </button>
        ))}
      </div>
      {locked
        ? <p className="rounded-xl bg-surface p-5 text-sm text-text-secondary">Đánh giá cuối sẽ hiển thị sau khi phiên kết thúc.</p>
        : stage === 'transcript' && detail.finalized
          ? <div className="grid items-start gap-5 xl:grid-cols-[2fr_1fr]">
              {panels.transcript}
              <InterviewEvaluation report={detail.report} />
            </div>
          : panels[stage]}

      {stopDialogOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="force-stop-title"
          className="fixed inset-0 z-[70] grid place-items-center bg-overlay-scrim p-4"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !stopping) setStopDialogOpen(false);
          }}
        >
          <div className="w-full max-w-md space-y-4 rounded-2xl bg-surface p-6 shadow-popover">
            <div className="space-y-1">
              <h3 id="force-stop-title" className="text-lg font-semibold text-text-primary">
                Dừng cưỡng bức phiên phỏng vấn?
              </h3>
              <p className="text-sm text-text-secondary">
                Phiên sẽ được đóng ngay (không chờ AI) và mở khóa hồ sơ để ứng viên có thể bắt đầu lượt mới. Các câu trả lời đã chấm vẫn được giữ nguyên.
              </p>
            </div>
            <label className="block text-sm font-medium">
              Lý do dừng (không bắt buộc)
              <textarea
                rows={3}
                maxLength={500}
                value={stopReason}
                onChange={(event) => setStopReason(event.target.value)}
                placeholder="Ví dụ: Phiên bị treo hàng đợi chấm điểm quá thời hạn..."
                className="mt-1 w-full rounded-lg border border-border-subtle bg-canvas p-2.5 text-sm"
              />
            </label>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                disabled={stopping}
                onClick={() => setStopDialogOpen(false)}
                className="rounded-lg border border-border-subtle px-4 py-2 text-sm font-medium cursor-pointer"
              >
                Hủy
              </button>
              <button
                type="button"
                disabled={stopping}
                onClick={() => void handleForceStop()}
                className="rounded-lg bg-destructive-soft px-4 py-2 text-sm font-semibold text-destructive hover:bg-destructive-soft disabled:opacity-60 cursor-pointer"
              >
                {stopping ? 'Đang dừng…' : 'Xác nhận dừng phiên'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
