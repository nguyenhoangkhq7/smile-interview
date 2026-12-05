'use client';

import { useState } from 'react';
import {
  Activity,
  ArrowRight,
  Award,
  BookOpenCheck,
  CheckCircle2,
  Clock,
  Download,
  Gauge,
  MessageSquareText,
  Mic,
  Printer,
  RefreshCw,
  Star,
  TrendingUp,
} from 'lucide-react';
import { toast } from 'sonner';
import { useAdminReports } from '@/hooks/useAdminReports';
import { adminReports } from '@/services/adminReports';
import { TIME_RANGE_OPTIONS } from '../data/dashboardOptions';
import { queueFailure } from '../queue-storage/queueStorageFormat';
import type { TimeRangeKey } from '../types';
import { printAdminReport } from './printAdminReport';

interface AdminReportsViewProps {
  range: TimeRangeKey;
  onSelectRange: (range: TimeRangeKey) => void;
}

function formatPercent(value: number | null): string {
  return value == null ? '—' : `${value.toLocaleString('vi-VN', { maximumFractionDigits: 1 })}%`;
}

function formatDuration(seconds: number | null): string {
  if (seconds == null) return '—';
  const total = Math.round(seconds);
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return mins > 0 ? `${mins}p ${secs}s` : `${secs}s`;
}

export default function AdminReportsView({ range, onSelectRange }: AdminReportsViewProps) {
  const { result, reload } = useAdminReports(range);
  const [exporting, setExporting] = useState(false);
  const data = result?.data;
  const rangeLabel = TIME_RANGE_OPTIONS.find((opt) => opt.key === range)?.label ?? '30 ngày';

  async function handleExportCsv() {
    setExporting(true);
    try {
      const blob = await adminReports.exportCsv(range);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `smile-interview-report-${range}.csv`;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast.success('Đã xuất báo cáo CSV.');
    } catch {
      toast.error('Không thể xuất báo cáo CSV. Vui lòng thử lại.');
    } finally {
      setExporting(false);
    }
  }

  function handlePrintPdf() {
    if (!data) return;
    if (!printAdminReport(data, rangeLabel)) {
      toast.error('Trình duyệt đã chặn cửa sổ in. Hãy cho phép popup để in / lưu PDF.');
    }
  }

  const maxFunnel = data ? Math.max(1, ...data.funnel.map((s) => s.users)) : 1;

  return (
    <div className="flex w-full flex-col gap-6 pb-8">
      {/* Header + Time Range + Export Controls */}
      <div className="flex flex-col justify-between gap-4 xl:flex-row xl:items-end">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold leading-8 tracking-tight text-[#141b2c] dark:text-foreground">
            Báo cáo & Thống kê
          </h1>
          <p className="max-w-2xl text-sm leading-5 text-[#5c4039] dark:text-muted-foreground">
            Phân tích hiệu quả hành trình ôn tập, mức cải thiện điểm sẵn sàng, chất lượng phiên phỏng vấn và SLA vận hành AI.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div
            role="tablist"
            aria-label="Kỳ báo cáo"
            className="flex items-center rounded-xl bg-[#e9edff] dark:bg-secondary p-1 shadow-inner"
          >
            {TIME_RANGE_OPTIONS.map((option) => {
              const active = range === option.key;
              return (
                <button
                  key={option.key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => onSelectRange(option.key)}
                  className={`rounded-lg px-3.5 py-1.5 text-xs transition-all cursor-pointer ${
                    active
                      ? 'bg-white dark:bg-card font-semibold text-[#141b2c] dark:text-foreground shadow-xs'
                      : 'font-medium text-[#5c4039] dark:text-muted-foreground hover:text-[#141b2c] dark:hover:text-foreground'
                  }`}
                >
                  {option.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={reload}
            disabled={!result}
            aria-label="Làm mới báo cáo"
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#dbe2f9] dark:border-border bg-white dark:bg-card px-3 py-2 text-xs font-semibold text-[#141b2c] dark:text-foreground shadow-xs transition-colors hover:bg-[#f1f3ff] dark:hover:bg-muted disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`size-3.5 ${!result ? 'animate-spin' : ''}`} aria-hidden="true" />
            Làm mới
          </button>

          <button
            type="button"
            onClick={() => void handleExportCsv()}
            disabled={!data || exporting}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#dbe2f9] dark:border-border bg-white dark:bg-card px-3.5 py-2 text-xs font-semibold text-[#141b2c] dark:text-foreground shadow-xs transition-colors hover:bg-[#f1f3ff] dark:hover:bg-muted disabled:opacity-50 cursor-pointer"
          >
            <Download className="size-3.5 text-[#186392] dark:text-sky-300" aria-hidden="true" />
            {exporting ? 'Đang xuất…' : 'Xuất CSV'}
          </button>

          <button
            type="button"
            onClick={handlePrintPdf}
            disabled={!data}
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow-xs transition-colors hover:bg-primary-hover active:bg-primary-pressed disabled:opacity-50 cursor-pointer"
          >
            <Printer className="size-3.5" aria-hidden="true" />
            In / Xuất PDF
          </button>
        </div>
      </div>

      {/* Loading / Error */}
      {!result && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-6 text-sm text-[#5c4039] dark:text-muted-foreground shadow-xs"
        >
          <RefreshCw className="size-4 animate-spin" aria-hidden="true" />
          <span>Đang tổng hợp dữ liệu báo cáo…</span>
        </div>
      )}

      {result?.error && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-xl border border-[#ba1a1a]/25 bg-[#ffebe8] dark:bg-red-950/55 p-5 text-sm text-[#ba1a1a] dark:text-red-300"
        >
          <span>{result.error}</span>
          <button
            type="button"
            onClick={reload}
            className="rounded-lg bg-white/80 dark:bg-card px-3 py-1.5 text-xs font-semibold underline cursor-pointer"
          >
            Thử lại
          </button>
        </div>
      )}

      {data && (
        <>
          {/* Row 1: 4 Executive KPI Cards */}
          <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="flex items-center justify-between gap-3 rounded-xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-4 shadow-xs">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-[#5c4039] dark:text-muted-foreground">
                  Điểm sẵn sàng TB
                </dt>
                <dd className="mt-1 text-2xl font-bold tabular-nums text-[#141b2c] dark:text-foreground">
                  {formatPercent(data.readiness.avgReadiness)}
                </dd>
                <p className="mt-0.5 text-xs text-[#5c4039] dark:text-muted-foreground">
                  {data.readiness.scoredSessions.toLocaleString('vi-VN')} phiên đã chấm điểm
                </p>
              </div>
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#e5f1ff] dark:bg-sky-950 text-[#186392] dark:text-sky-300">
                <Award className="size-5" aria-hidden="true" />
              </span>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-4 shadow-xs">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-[#5c4039] dark:text-muted-foreground">
                  Cải thiện khi PV lại
                </dt>
                <dd
                  className={`mt-1 text-2xl font-bold tabular-nums ${
                    data.readiness.avgDelta != null && data.readiness.avgDelta > 0
                      ? 'text-[#006b2f] dark:text-emerald-300'
                      : 'text-[#141b2c] dark:text-foreground'
                  }`}
                >
                  {data.readiness.avgDelta == null
                    ? '—'
                    : `${data.readiness.avgDelta > 0 ? '+' : ''}${data.readiness.avgDelta.toLocaleString('vi-VN')}%`}
                </dd>
                <p className="mt-0.5 text-xs text-[#5c4039] dark:text-muted-foreground">
                  {data.readiness.improvedProfiles}/{data.readiness.retakeProfiles} hồ sơ tăng điểm
                </p>
              </div>
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#daf8e0] dark:bg-emerald-950 text-[#006b2f] dark:text-emerald-300">
                <TrendingUp className="size-5" aria-hidden="true" />
              </span>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-4 shadow-xs">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-[#5c4039] dark:text-muted-foreground">
                  Chất lượng AI (HR chấm)
                </dt>
                <dd className="mt-1 text-2xl font-bold tabular-nums text-[#141b2c] dark:text-foreground">
                  {data.quality.avgHrScore == null ? '—' : `${data.quality.avgHrScore.toLocaleString('vi-VN')} / 5`}
                </dd>
                <p className="mt-0.5 text-xs text-[#5c4039] dark:text-muted-foreground">
                  {data.quality.hrEvaluations.toLocaleString('vi-VN')} lượt HR chấm · PV TB {formatDuration(data.quality.avgDurationSeconds)}
                </p>
              </div>
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#ffdfd1]/70 dark:bg-amber-950/60 text-[#ad2c00] dark:text-amber-300">
                <Star className="size-5" aria-hidden="true" />
              </span>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-4 shadow-xs">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-[#5c4039] dark:text-muted-foreground">
                  Chính xác Luyện ngay
                </dt>
                <dd className="mt-1 text-2xl font-bold tabular-nums text-[#141b2c] dark:text-foreground">
                  {formatPercent(data.drills.accuracyRate)}
                </dd>
                <p className="mt-0.5 text-xs text-[#5c4039] dark:text-muted-foreground">
                  {data.drills.submittedAttempts}/{data.drills.totalAttempts} lượt nộp · {data.drills.publishedQuestions} câu hỏi mở
                </p>
              </div>
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#f1f3ff] dark:bg-muted text-[#186392] dark:text-sky-300">
                <BookOpenCheck className="size-5" aria-hidden="true" />
              </span>
            </div>
          </dl>

          {/* Row 2: Conversion Funnel & Readiness Histogram */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <section className="space-y-4 rounded-2xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-5 shadow-xs lg:col-span-7">
              <div>
                <h2 className="text-base font-semibold text-[#141b2c] dark:text-foreground">
                  Phễu hành trình ứng viên
                </h2>
                <p className="text-xs text-[#5c4039] dark:text-muted-foreground">
                  Số ứng viên đạt từng cột mốc trong kỳ ({rangeLabel.toLowerCase()}) — chứng minh vòng khép kín học & phỏng vấn lại.
                </p>
              </div>

              <div className="space-y-3">
                {data.funnel.map((step, index) => {
                  const width = Math.max(step.users > 0 ? 6 : 0, Math.round((step.users * 100) / maxFunnel));
                  return (
                    <div key={step.key} className="space-y-1">
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="font-medium text-[#141b2c] dark:text-foreground">
                          <span className="mr-1.5 inline-grid size-5 place-items-center rounded-full bg-[#e9edff] dark:bg-secondary text-[11px] font-bold text-[#186392] dark:text-sky-300">
                            {index + 1}
                          </span>
                          {step.label}
                        </span>
                        <span className="tabular-nums text-[#5c4039] dark:text-muted-foreground">
                          <strong className="font-semibold text-[#141b2c] dark:text-foreground">
                            {step.users.toLocaleString('vi-VN')}
                          </strong>{' '}
                          ứng viên {step.conversionRate != null && `(${step.conversionRate}%)`}
                        </span>
                      </div>
                      <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#f1f3ff] dark:bg-muted">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-[#186392] to-[#006b2f] transition-all duration-500"
                          style={{ width: `${width}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>

            <section className="flex flex-col justify-between gap-4 rounded-2xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-5 shadow-xs lg:col-span-5">
              <div className="space-y-4">
                <div>
                  <h2 className="text-base font-semibold text-[#141b2c] dark:text-foreground">
                    Phân bố điểm sẵn sàng
                  </h2>
                  <p className="text-xs text-[#5c4039] dark:text-muted-foreground">
                    Tỷ trọng phiên phỏng vấn theo 4 nhóm mức sẵn sàng.
                  </p>
                </div>

                <div className="space-y-3">
                  {data.readiness.histogram.map((bucket, idx) => {
                    const colors = [
                      'bg-[#ba1a1a]',
                      'bg-[#ad2c00]',
                      'bg-[#186392]',
                      'bg-[#006b2f]',
                    ];
                    return (
                      <div key={bucket.label} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-medium text-[#141b2c] dark:text-foreground">{bucket.label}</span>
                          <span className="tabular-nums text-[#5c4039] dark:text-muted-foreground">
                            <strong className="text-[#141b2c] dark:text-foreground">{bucket.count}</strong> phiên ({bucket.percentage}%)
                          </span>
                        </div>
                        <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#f1f3ff] dark:bg-muted">
                          <div
                            className={`h-full rounded-full ${colors[idx]}`}
                            style={{ width: `${bucket.percentage}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-xl border border-[#eef0ff] dark:border-border bg-[#f9f9ff] dark:bg-muted/40 p-3.5">
                <p className="text-xs font-semibold text-[#5c4039] dark:text-muted-foreground">
                  So sánh lần phỏng vấn đầu vs lần gần nhất ({data.readiness.retakeProfiles} hồ sơ PV lại)
                </p>
                <div className="mt-2 flex items-center justify-between gap-2 text-sm font-bold tabular-nums">
                  <span className="rounded-lg bg-white dark:bg-card px-3 py-1.5 text-[#5c4039] dark:text-muted-foreground shadow-2xs">
                    Lần đầu: {formatPercent(data.readiness.firstAttemptAvg)}
                  </span>
                  <ArrowRight className="size-4 text-[#186392] dark:text-sky-300" aria-hidden="true" />
                  <span className="rounded-lg bg-white dark:bg-card px-3 py-1.5 text-[#006b2f] dark:text-emerald-300 shadow-2xs">
                    Gần nhất: {formatPercent(data.readiness.latestAttemptAvg)}
                  </span>
                </div>
              </div>
            </section>
          </div>

          {/* Row 3: HR AI Quality Evaluation & Text vs Voice Comparison */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <section className="space-y-4 rounded-2xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-5 shadow-xs lg:col-span-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-base font-semibold text-[#141b2c] dark:text-foreground">
                    Đánh giá chất lượng AI từ HR (1–5)
                  </h2>
                  <p className="text-xs text-[#5c4039] dark:text-muted-foreground">
                    Điểm trung bình chuyên gia HR chấm theo 4 giai đoạn AI trong kỳ.
                  </p>
                </div>
                <span className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-[#f1f3ff] dark:bg-muted px-2.5 py-1 text-xs font-semibold text-[#141b2c] dark:text-foreground">
                  <Clock className="size-3.5 text-[#186392] dark:text-sky-300" aria-hidden="true" />
                  PV TB {formatDuration(data.quality.avgDurationSeconds)}
                </span>
              </div>

              <div className="space-y-3">
                {data.quality.hrStageScores.map((row) => {
                  const pct = row.avgScore != null ? Math.round((row.avgScore / 5) * 100) : 0;
                  return (
                    <div key={row.stage} className="space-y-1">
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="font-medium text-[#141b2c] dark:text-foreground">{row.label}</span>
                        <span className="tabular-nums text-[#5c4039] dark:text-muted-foreground">
                          <strong className="font-semibold text-[#141b2c] dark:text-foreground">
                            {row.avgScore == null ? '—' : `${row.avgScore.toLocaleString('vi-VN')} / 5`}
                          </strong>{' '}
                          ({row.count} lượt)
                        </span>
                      </div>
                      <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#f1f3ff] dark:bg-muted">
                        <div
                          className="h-full rounded-full bg-[#006b2f] dark:bg-emerald-500 transition-all"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>

            <section className="space-y-4 rounded-2xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-5 shadow-xs lg:col-span-7">
              <div>
                <h2 className="text-base font-semibold text-[#141b2c] dark:text-foreground">
                  So sánh chế độ Văn bản (Text) & Giọng nói (Voice)
                </h2>
                <p className="text-xs text-[#5c4039] dark:text-muted-foreground">
                  Đối chiếu tỷ lệ hoàn thành, điểm sẵn sàng và thời lượng giữa 2 hình thức phỏng vấn.
                </p>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full min-w-[440px] text-left text-xs">
                  <thead className="bg-[#f1f3ff] dark:bg-muted text-[11px] uppercase tracking-wide text-[#5c4039] dark:text-muted-foreground">
                    <tr>
                      <th className="rounded-l-lg px-3.5 py-2.5">Chế độ</th>
                      <th className="px-3 py-2.5 text-right">Số phiên</th>
                      <th className="px-3 py-2.5 text-right">Hoàn thành</th>
                      <th className="px-3 py-2.5 text-right">Sẵn sàng TB</th>
                      <th className="rounded-r-lg px-3.5 py-2.5 text-right">Thời lượng TB</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#eef0ff] dark:divide-border">
                    {data.quality.modeComparison.map((m) => (
                      <tr key={m.mode}>
                        <td className="px-3.5 py-3 font-semibold text-[#141b2c] dark:text-foreground">
                          <span className="inline-flex items-center gap-2">
                            {m.mode === 'TEXT' ? (
                              <MessageSquareText className="size-4 text-[#186392] dark:text-sky-300" aria-hidden="true" />
                            ) : (
                              <Mic className="size-4 text-[#ad2c00] dark:text-orange-300" aria-hidden="true" />
                            )}
                            {m.mode === 'TEXT' ? 'Văn bản (Text)' : 'Giọng nói (Voice)'}
                          </span>
                        </td>
                        <td className="px-3 py-3 text-right font-semibold tabular-nums text-[#141b2c] dark:text-foreground">
                          {m.sessions.toLocaleString('vi-VN')}
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-[#006b2f] dark:text-emerald-300 font-semibold">
                          {formatPercent(m.completionRate)}
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-[#141b2c] dark:text-foreground">
                          {formatPercent(m.avgReadiness)}
                        </td>
                        <td className="px-3.5 py-3 text-right tabular-nums text-[#5c4039] dark:text-muted-foreground">
                          {formatDuration(m.avgDurationSeconds)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>

          {/* Row 4: Study Drills Impact & AI Operations SLA */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <section className="space-y-4 rounded-2xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-5 shadow-xs lg:col-span-6">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-[#141b2c] dark:text-foreground">
                    Hiệu quả Ôn tập & Luyện ngay
                  </h2>
                  <p className="text-xs text-[#5c4039] dark:text-muted-foreground">
                    Tiến độ đầu việc lộ trình và top kỹ năng ứng viên luyện nhiều nhất.
                  </p>
                </div>
                <span className="rounded-lg bg-[#daf8e0] dark:bg-emerald-950 px-2.5 py-1 text-xs font-semibold text-[#006b2f] dark:text-emerald-300">
                  Đầu việc xong: {data.drills.studyTasksDone}/{data.drills.studyTasksTotal} ({formatPercent(data.drills.taskCompletionRate)})
                </span>
              </div>

              {data.drills.topSkills.length > 0 ? (
                <div className="space-y-2.5">
                  {data.drills.topSkills.map((skill) => (
                    <div
                      key={skill.skill}
                      className="flex items-center justify-between gap-3 rounded-xl border border-[#eef0ff] dark:border-border bg-[#f9f9ff] dark:bg-muted/40 px-3.5 py-2.5 text-xs"
                    >
                      <div className="min-w-0">
                        <span className="rounded bg-[#e9edff] dark:bg-secondary px-2 py-0.5 font-mono font-semibold text-[#141b2c] dark:text-foreground">
                          {skill.skill}
                        </span>
                        <span className="ml-2 text-[#5c4039] dark:text-muted-foreground">
                          {skill.attempts} lượt ({skill.submitted} đã nộp)
                        </span>
                      </div>
                      <span className="shrink-0 font-semibold tabular-nums text-[#006b2f] dark:text-emerald-300">
                        Đúng: {formatPercent(skill.accuracyRate)}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="rounded-xl border border-dashed border-[#dbe2f9] dark:border-border p-6 text-center text-xs text-[#5c4039] dark:text-muted-foreground">
                  Chưa có lượt Luyện ngay nào trong kỳ này.
                </p>
              )}
            </section>

            <section className="space-y-4 rounded-2xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-5 shadow-xs lg:col-span-6">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h2 className="flex items-center gap-2 text-base font-semibold text-[#141b2c] dark:text-foreground">
                    <Gauge className="size-4 text-[#186392] dark:text-sky-300" aria-hidden="true" />
                    Vận hành & SLA hệ thống AI
                  </h2>
                  <p className="text-xs text-[#5c4039] dark:text-muted-foreground">
                    Độ ổn định và tốc độ xử lý hàng đợi phân tích CV–JD ({data.aiSla.totalJobs.toLocaleString('vi-VN')} jobs).
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-xl bg-[#f9f9ff] dark:bg-muted/40 p-3 text-center">
                  <p className="text-[11px] font-semibold text-[#5c4039] dark:text-muted-foreground">Thành công</p>
                  <p className="mt-1 text-base font-bold tabular-nums text-[#006b2f] dark:text-emerald-300">
                    {formatPercent(data.aiSla.successRate)}
                  </p>
                </div>
                <div className="rounded-xl bg-[#f9f9ff] dark:bg-muted/40 p-3 text-center">
                  <p className="text-[11px] font-semibold text-[#5c4039] dark:text-muted-foreground">Xử lý TB</p>
                  <p className="mt-1 text-base font-bold tabular-nums text-[#141b2c] dark:text-foreground">
                    {data.aiSla.avgProcessingSeconds == null ? '—' : `${data.aiSla.avgProcessingSeconds}s`}
                  </p>
                </div>
                <div className="rounded-xl bg-[#f9f9ff] dark:bg-muted/40 p-3 text-center">
                  <p className="text-[11px] font-semibold text-[#5c4039] dark:text-muted-foreground">P95 xử lý</p>
                  <p className="mt-1 text-base font-bold tabular-nums text-[#186392] dark:text-sky-300">
                    {data.aiSla.p95ProcessingSeconds == null ? '—' : `${data.aiSla.p95ProcessingSeconds}s`}
                  </p>
                </div>
                <div className="rounded-xl bg-[#f9f9ff] dark:bg-muted/40 p-3 text-center">
                  <p className="text-[11px] font-semibold text-[#5c4039] dark:text-muted-foreground">Suy giảm</p>
                  <p className="mt-1 text-base font-bold tabular-nums text-[#ad2c00] dark:text-amber-300">
                    {formatPercent(data.aiSla.degradedRate)}
                  </p>
                </div>
              </div>

              {data.aiSla.failureCodes.length > 0 ? (
                <div className="space-y-2">
                  <p className="text-xs font-semibold text-[#5c4039] dark:text-muted-foreground">
                    Phân bố mã lỗi ({data.aiSla.failedJobs} job thất bại)
                  </p>
                  {data.aiSla.failureCodes.map((failure) => (
                    <div
                      key={failure.code}
                      className="flex items-center justify-between gap-2 rounded-lg border border-[#ba1a1a]/15 bg-[#ffebe8]/60 dark:bg-red-950/35 px-3 py-2 text-xs"
                    >
                      <div className="min-w-0">
                        <span className="font-mono font-semibold text-[#ba1a1a] dark:text-red-300">{failure.code}</span>
                        <span className="ml-2 text-[#5c4039] dark:text-muted-foreground">
                          {queueFailure(failure.code) ?? 'Lỗi xử lý'}
                        </span>
                      </div>
                      <span className="shrink-0 font-semibold tabular-nums text-[#ba1a1a] dark:text-red-300">
                        {failure.count} ({failure.percentage}%)
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="flex items-center gap-2 rounded-xl border border-[#006b2f]/20 bg-[#daf8e0]/50 dark:bg-emerald-950/35 px-4 py-3 text-xs font-medium text-[#006b2f] dark:text-emerald-300">
                  <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
                  <span>Không có job phân tích AI nào thất bại trong kỳ này.</span>
                </div>
              )}

              <div className="flex items-center gap-1.5 text-[11px] text-[#5c4039] dark:text-muted-foreground">
                <Activity className="size-3.5" aria-hidden="true" />
                <span>Số liệu cập nhật trực tiếp từ PostgreSQL (múi giờ Việt Nam).</span>
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
