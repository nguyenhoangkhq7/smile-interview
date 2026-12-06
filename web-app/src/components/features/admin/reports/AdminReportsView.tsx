'use client';

import { useState } from 'react';
import {
  Activity,
  ArrowRight,
  Award,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Download,
  Gauge,
  MessageSquareText,
  Mic,
  Printer,
  RefreshCw,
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
          <h1 className="text-2xl font-semibold leading-8 tracking-tight text-text-primary">
            Báo cáo & Thống kê
          </h1>
          <p className="max-w-2xl text-sm leading-5 text-text-secondary">
            Phân tích phễu hành trình cohort, mức cải thiện điểm sẵn sàng, tiến độ kế hoạch ôn tập và SLA vận hành AI.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div
            role="tablist"
            aria-label="Kỳ báo cáo"
            className="flex items-center rounded-xl bg-recessed p-1 shadow-inner"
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
                      ? 'bg-surface font-semibold text-text-primary shadow-card-nested'
                      : 'font-medium text-text-secondary hover:text-text-primary'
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
            className="inline-flex items-center gap-1.5 rounded-lg border border-border-subtle bg-surface px-3 py-2 text-xs font-semibold text-text-primary shadow-card-nested transition-colors hover:bg-control-hover disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`size-3.5 ${!result ? 'animate-spin' : ''}`} aria-hidden="true" />
            Làm mới
          </button>

          <button
            type="button"
            onClick={() => void handleExportCsv()}
            disabled={!data || exporting}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border-subtle bg-surface px-3.5 py-2 text-xs font-semibold text-text-primary shadow-card-nested transition-colors hover:bg-control-hover disabled:opacity-50 cursor-pointer"
          >
            <Download className="size-3.5 text-status-info" aria-hidden="true" />
            {exporting ? 'Đang xuất…' : 'Xuất CSV'}
          </button>

          <button
            type="button"
            onClick={handlePrintPdf}
            disabled={!data}
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow-card-nested transition-colors hover:bg-primary-hover active:bg-primary-pressed disabled:opacity-50 cursor-pointer"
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
          className="flex items-center gap-2 rounded-xl border border-border-subtle bg-surface p-6 text-sm text-text-secondary shadow-card-nested"
        >
          <RefreshCw className="size-4 animate-spin" aria-hidden="true" />
          <span>Đang tổng hợp dữ liệu báo cáo…</span>
        </div>
      )}

      {result?.error && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-xl border border-destructive/30 bg-destructive-soft p-5 text-sm text-destructive"
        >
          <span>{result.error}</span>
          <button
            type="button"
            onClick={reload}
            className="rounded-lg bg-surface/80 px-3 py-1.5 text-xs font-semibold underline cursor-pointer"
          >
            Thử lại
          </button>
        </div>
      )}

      {data && (
        <>
          {/* Row 1: 4 Executive KPI Cards */}
          <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="flex items-center justify-between gap-3 rounded-xl border border-border-subtle bg-surface p-4 shadow-card-nested">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-text-secondary">
                  Điểm sẵn sàng TB
                </dt>
                <dd className="mt-1 text-2xl font-bold tabular-nums text-text-primary">
                  {formatPercent(data.readiness.avgReadiness)}
                </dd>
                <p className="mt-0.5 text-xs text-text-secondary">
                  {data.readiness.scoredSessions.toLocaleString('vi-VN')} phiên đã chấm điểm
                </p>
              </div>
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-status-info/10 text-status-info">
                <Award className="size-5" aria-hidden="true" />
              </span>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-xl border border-border-subtle bg-surface p-4 shadow-card-nested">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-text-secondary">
                  Cải thiện khi PV lại
                </dt>
                <dd
                  className={`mt-1 text-2xl font-bold tabular-nums ${
                    data.readiness.avgDelta != null && data.readiness.avgDelta > 0
                      ? 'text-emerald-soft-text'
                      : 'text-text-primary'
                  }`}
                >
                  {data.readiness.avgDelta == null
                    ? '—'
                    : `${data.readiness.avgDelta > 0 ? '+' : ''}${data.readiness.avgDelta.toLocaleString('vi-VN')}%`}
                </dd>
                <p className="mt-0.5 text-xs text-text-secondary">
                  {data.readiness.improvedProfiles}/{data.readiness.retakeProfiles} hồ sơ tăng điểm
                </p>
              </div>
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-emerald-soft text-emerald-soft-text">
                <TrendingUp className="size-5" aria-hidden="true" />
              </span>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-xl border border-border-subtle bg-surface p-4 shadow-card-nested">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-text-secondary">
                  Hoàn thành ôn tập
                </dt>
                <dd className="mt-1 text-2xl font-bold tabular-nums text-text-primary">
                  {formatPercent(data.studyPlans.taskCompletionRate)}
                </dd>
                <p className="mt-0.5 text-xs text-text-secondary">
                  {data.studyPlans.studyTasksDone}/{data.studyPlans.studyTasksTotal} đầu việc · {data.studyPlans.totalPlans} lộ trình
                </p>
              </div>
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-recessed text-status-info">
                <ClipboardCheck className="size-5" aria-hidden="true" />
              </span>
            </div>

            <div className="flex items-center justify-between gap-3 rounded-xl border border-border-subtle bg-surface p-4 shadow-card-nested">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wide text-text-secondary">
                  Thời lượng PV TB
                </dt>
                <dd className="mt-1 text-2xl font-bold tabular-nums text-text-primary">
                  {formatDuration(data.quality.avgDurationSeconds)}
                </dd>
                <p className="mt-0.5 text-xs text-text-secondary">
                  SLA AI: {formatPercent(data.aiSla.successRate)} thành công
                </p>
              </div>
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-orange-soft text-orange-soft-text">
                <Clock className="size-5" aria-hidden="true" />
              </span>
            </div>
          </dl>

          {/* Row 2: Cohort Conversion Funnel & Readiness Histogram */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <section className="space-y-4 rounded-2xl border border-border-subtle bg-surface p-5 shadow-card-nested lg:col-span-7">
              <div>
                <h2 className="text-base font-semibold text-text-primary">
                  Phễu hành trình ứng viên (Cohort)
                </h2>
                <p className="text-xs text-text-secondary">
                  Theo dõi nhóm ứng viên đăng ký mới trong kỳ ({rangeLabel.toLowerCase()}) đi qua từng bước khép kín từ tạo hồ sơ đến phỏng vấn lại.
                </p>
              </div>

              <div className="space-y-3">
                {data.funnel.map((step, index) => {
                  const width = Math.max(step.users > 0 ? 6 : 0, Math.round((step.users * 100) / maxFunnel));
                  return (
                    <div key={step.key} className="space-y-1">
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="font-medium text-text-primary">
                          <span className="mr-1.5 inline-grid size-5 place-items-center rounded-full bg-recessed text-[11px] font-bold text-status-info">
                            {index + 1}
                          </span>
                          {step.label}
                        </span>
                        <span className="tabular-nums text-text-secondary">
                          <strong className="font-semibold text-text-primary">
                            {step.users.toLocaleString('vi-VN')}
                          </strong>{' '}
                          ứng viên {step.conversionRate != null && `(${step.conversionRate}%)`}
                        </span>
                      </div>
                      <div className="h-2.5 w-full overflow-hidden rounded-full bg-recessed">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-status-info/10 to-emerald-text transition-all duration-500"
                          style={{ width: `${width}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>

            <section className="flex flex-col justify-between gap-4 rounded-2xl border border-border-subtle bg-surface p-5 shadow-card-nested lg:col-span-5">
              <div className="space-y-4">
                <div>
                  <h2 className="text-base font-semibold text-text-primary">
                    Phân bố điểm sẵn sàng
                  </h2>
                  <p className="text-xs text-text-secondary">
                    Tỷ trọng phiên phỏng vấn theo 4 nhóm mức sẵn sàng.
                  </p>
                </div>

                <div className="space-y-3">
                  {data.readiness.histogram.map((bucket, idx) => {
                    const colors = [
                      'bg-destructive-soft',
                      'bg-orange-soft',
                      'bg-status-info/10',
                      'bg-emerald-soft',
                    ];
                    return (
                      <div key={bucket.label} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-medium text-text-primary">{bucket.label}</span>
                          <span className="tabular-nums text-text-secondary">
                            <strong className="text-text-primary">{bucket.count}</strong> phiên ({bucket.percentage}%)
                          </span>
                        </div>
                        <div className="h-2.5 w-full overflow-hidden rounded-full bg-recessed">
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

              <div className="rounded-xl border border-border-subtle bg-canvas p-3.5">
                <p className="text-xs font-semibold text-text-secondary">
                  So sánh lần phỏng vấn đầu vs lần gần nhất ({data.readiness.retakeProfiles} hồ sơ PV lại)
                </p>
                <div className="mt-2 flex items-center justify-between gap-2 text-sm font-bold tabular-nums">
                  <span className="rounded-lg bg-surface px-3 py-1.5 text-text-secondary shadow-card-nested">
                    Lần đầu: {formatPercent(data.readiness.firstAttemptAvg)}
                  </span>
                  <ArrowRight className="size-4 text-status-info" aria-hidden="true" />
                  <span className="rounded-lg bg-surface px-3 py-1.5 text-emerald-soft-text shadow-card-nested">
                    Gần nhất: {formatPercent(data.readiness.latestAttemptAvg)}
                  </span>
                </div>
              </div>
            </section>
          </div>

          {/* Row 3: Text vs Voice Comparison & AI Operations SLA */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <section className="space-y-4 rounded-2xl border border-border-subtle bg-surface p-5 shadow-card-nested lg:col-span-6">
              <div>
                <h2 className="text-base font-semibold text-text-primary">
                  So sánh chế độ Văn bản (Text) & Giọng nói (Voice)
                </h2>
                <p className="text-xs text-text-secondary">
                  Đối chiếu tỷ lệ hoàn thành, điểm sẵn sàng và thời lượng giữa 2 hình thức phỏng vấn.
                </p>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full min-w-[440px] text-left text-xs">
                  <thead className="bg-recessed text-[11px] uppercase tracking-wide text-text-secondary">
                    <tr>
                      <th className="rounded-l-lg px-3.5 py-2.5">Chế độ</th>
                      <th className="px-3 py-2.5 text-right">Số phiên</th>
                      <th className="px-3 py-2.5 text-right">Hoàn thành</th>
                      <th className="px-3 py-2.5 text-right">Sẵn sàng TB</th>
                      <th className="rounded-r-lg px-3.5 py-2.5 text-right">Thời lượng TB</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border-strong">
                    {data.quality.modeComparison.map((m) => (
                      <tr key={m.mode}>
                        <td className="px-3.5 py-3 font-semibold text-text-primary">
                          <span className="inline-flex items-center gap-2">
                            {m.mode === 'TEXT' ? (
                              <MessageSquareText className="size-4 text-status-info" aria-hidden="true" />
                            ) : (
                              <Mic className="size-4 text-orange-soft-text" aria-hidden="true" />
                            )}
                            {m.mode === 'TEXT' ? 'Văn bản (Text)' : 'Giọng nói (Voice)'}
                          </span>
                        </td>
                        <td className="px-3 py-3 text-right font-semibold tabular-nums text-text-primary">
                          {m.sessions.toLocaleString('vi-VN')}
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-emerald-soft-text font-semibold">
                          {formatPercent(m.completionRate)}
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-text-primary">
                          {formatPercent(m.avgReadiness)}
                        </td>
                        <td className="px-3.5 py-3 text-right tabular-nums text-text-secondary">
                          {formatDuration(m.avgDurationSeconds)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="rounded-xl border border-border-subtle bg-canvas p-3.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-text-primary">Tiến độ Kế hoạch ôn tập</span>
                  <span className="rounded-lg bg-emerald-soft px-2.5 py-1 font-semibold text-emerald-soft-text">
                    {data.studyPlans.studyTasksDone}/{data.studyPlans.studyTasksTotal} đầu việc ({formatPercent(data.studyPlans.taskCompletionRate)})
                  </span>
                </div>
                <p className="mt-1.5 text-text-secondary">
                  Tổng số {data.studyPlans.totalPlans.toLocaleString('vi-VN')} lộ trình ôn tập được tạo trong kỳ.
                </p>
              </div>
            </section>

            <section className="space-y-4 rounded-2xl border border-border-subtle bg-surface p-5 shadow-card-nested lg:col-span-6">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h2 className="flex items-center gap-2 text-base font-semibold text-text-primary">
                    <Gauge className="size-4 text-status-info" aria-hidden="true" />
                    Vận hành & SLA hệ thống AI
                  </h2>
                  <p className="text-xs text-text-secondary">
                    Độ ổn định và tốc độ xử lý job thành công của hàng đợi phân tích CV–JD ({data.aiSla.totalJobs.toLocaleString('vi-VN')} jobs).
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-xl bg-canvas p-3 text-center">
                  <p className="text-[11px] font-semibold text-text-secondary">Thành công</p>
                  <p className="mt-1 text-base font-bold tabular-nums text-emerald-soft-text">
                    {formatPercent(data.aiSla.successRate)}
                  </p>
                </div>
                <div className="rounded-xl bg-canvas p-3 text-center">
                  <p className="text-[11px] font-semibold text-text-secondary">Xử lý TB</p>
                  <p className="mt-1 text-base font-bold tabular-nums text-text-primary">
                    {data.aiSla.avgProcessingSeconds == null ? '—' : `${data.aiSla.avgProcessingSeconds}s`}
                  </p>
                </div>
                <div className="rounded-xl bg-canvas p-3 text-center">
                  <p className="text-[11px] font-semibold text-text-secondary">P95 xử lý</p>
                  <p className="mt-1 text-base font-bold tabular-nums text-status-info">
                    {data.aiSla.p95ProcessingSeconds == null ? '—' : `${data.aiSla.p95ProcessingSeconds}s`}
                  </p>
                </div>
                <div className="rounded-xl bg-canvas p-3 text-center">
                  <p className="text-[11px] font-semibold text-text-secondary">Suy giảm</p>
                  <p className="mt-1 text-base font-bold tabular-nums text-orange-soft-text">
                    {formatPercent(data.aiSla.degradedRate)}
                  </p>
                </div>
              </div>

              {data.aiSla.failureCodes.length > 0 ? (
                <div className="space-y-2">
                  <p className="text-xs font-semibold text-text-secondary">
                    Phân bố mã lỗi ({data.aiSla.failedJobs} job thất bại)
                  </p>
                  {data.aiSla.failureCodes.map((failure) => (
                    <div
                      key={failure.code}
                      className="flex items-center justify-between gap-2 rounded-lg border border-destructive/30 bg-destructive-soft px-3 py-2 text-xs"
                    >
                      <div className="min-w-0">
                        <span className="font-mono font-semibold text-destructive">{failure.code}</span>
                        <span className="ml-2 text-text-secondary">
                          {queueFailure(failure.code) ?? 'Lỗi xử lý'}
                        </span>
                      </div>
                      <span className="shrink-0 font-semibold tabular-nums text-destructive">
                        {failure.count} ({failure.percentage}%)
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="flex items-center gap-2 rounded-xl border border-emerald-soft-border bg-emerald-soft px-4 py-3 text-xs font-medium text-emerald-soft-text">
                  <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
                  <span>Không có job phân tích AI nào thất bại trong kỳ này.</span>
                </div>
              )}

              <div className="flex items-center gap-1.5 text-[11px] text-text-secondary">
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
