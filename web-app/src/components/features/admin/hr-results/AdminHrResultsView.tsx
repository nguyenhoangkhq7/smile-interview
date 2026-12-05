'use client';

import { useMemo, useState } from 'react';
import {
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  ClipboardCheck,
  Download,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
  Star,
} from 'lucide-react';
import { toast } from 'sonner';
import { useAdminHrResults } from '@/hooks/useAdminHrResults';
import { adminHrResults } from '@/services/adminHrResults';

type TabKey = 'evaluations' | 'presets' | 'drills';
type StageFilter =
  | 'ALL'
  | 'SKILL_EXTRACTION'
  | 'SKILL_GAP'
  | 'QUESTION_GENERATION'
  | 'INTERVIEW_PERFORMANCE';
type ScoreFilter = 'ALL' | 'LOW' | 'MID' | 'HIGH';

interface AdminHrResultsViewProps {
  onNavigateToDrills?: () => void;
}

const STAGE_META: Record<string, { label: string; short: string; badgeClass: string }> = {
  SKILL_EXTRACTION: {
    label: '1. Trích xuất kỹ năng',
    short: 'Trích xuất skill',
    badgeClass: 'bg-[#e0e8ff] text-[#1d4ed8] dark:bg-blue-950/60 dark:text-blue-300',
  },
  SKILL_GAP: {
    label: '2. Phân tích Skill Gap',
    short: 'Skill Gap',
    badgeClass: 'bg-[#ede9fe] text-[#6d28d9] dark:bg-violet-950/60 dark:text-violet-300',
  },
  QUESTION_GENERATION: {
    label: '3. Tạo câu hỏi',
    short: 'Tạo câu hỏi',
    badgeClass: 'bg-[#ffefd6] text-[#9a4d00] dark:bg-amber-950/60 dark:text-amber-300',
  },
  INTERVIEW_PERFORMANCE: {
    label: '4. Phỏng vấn AI',
    short: 'Phỏng vấn AI',
    badgeClass: 'bg-[#daf8e0] text-[#006b2f] dark:bg-emerald-950/60 dark:text-emerald-300',
  },
};

const MODE_LABELS: Record<string, string> = {
  CODING: 'Lập trình',
  DEBUGGING: 'Gỡ lỗi',
  DESIGN: 'Thiết kế hệ thống',
  TECHNICAL_EXPLANATION: 'Giải thích kỹ thuật',
  BEHAVIORAL: 'Hành vi',
};

const LETTERS = ['A', 'B', 'C', 'D'] as const;

function scoreBadgeClass(score: number): string {
  if (score >= 4) return 'bg-[#daf8e0] text-[#006b2f] dark:bg-emerald-950/60 dark:text-emerald-300';
  if (score === 3) return 'bg-[#ffefd6] text-[#9a4d00] dark:bg-amber-950/60 dark:text-amber-300';
  return 'bg-[#ffebe8] text-[#ba1a1a] dark:bg-red-950/60 dark:text-red-300';
}

function formatDateTime(value: string | null): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleString('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export default function AdminHrResultsView({ onNavigateToDrills }: AdminHrResultsViewProps) {
  const { result, reload } = useAdminHrResults();
  const [activeTab, setActiveTab] = useState<TabKey>('evaluations');
  const [stageFilter, setStageFilter] = useState<StageFilter>('ALL');
  const [scoreFilter, setScoreFilter] = useState<ScoreFilter>('ALL');
  const [search, setSearch] = useState('');
  const [exporting, setExporting] = useState(false);

  const data = result?.data;
  const query = search.trim().toLowerCase();

  const filteredEvaluations = useMemo(() => {
    const list = data?.evaluations ?? [];
    return list.filter((item) => {
      if (stageFilter !== 'ALL' && item.stage !== stageFilter) return false;
      if (scoreFilter === 'LOW' && item.score > 2) return false;
      if (scoreFilter === 'MID' && item.score !== 3) return false;
      if (scoreFilter === 'HIGH' && item.score < 4) return false;
      if (!query) return true;
      const haystack = [
        item.roleTitle,
        item.profileTitle,
        item.company ?? '',
        item.candidateName,
        item.candidateEmail ?? '',
        item.comment,
        item.reviewerName,
        item.reviewerEmail ?? '',
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(query);
    });
  }, [data?.evaluations, stageFilter, scoreFilter, query]);

  const filteredDrills = useMemo(() => {
    const list = data?.hrDrills ?? [];
    if (!query) return list;
    return list.filter((item) => {
      const haystack = [item.skill, item.objective, item.ownerName, item.ownerEmail ?? '']
        .join(' ')
        .toLowerCase();
      return haystack.includes(query);
    });
  }, [data?.hrDrills, query]);

  async function handleExportCsv() {
    setExporting(true);
    try {
      const blob = await adminHrResults.exportEvaluationsCsv();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'hr-ai-evaluations.csv';
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast.success('Đã xuất danh sách đánh giá AI từ HR ra CSV.');
    } catch {
      toast.error('Không thể xuất CSV. Vui lòng thử lại.');
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="flex w-full flex-col gap-6 pb-8">
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 xl:flex-row xl:items-end">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold leading-8 tracking-tight text-[#141b2c] dark:text-foreground">
            Kết quả đánh giá từ HR
          </h1>
          <p className="max-w-2xl text-sm leading-5 text-[#5c4039] dark:text-muted-foreground">
            Tổng hợp điểm đánh giá (1–5) kèm nhận xét chi tiết của chuyên gia HR theo 4 giai đoạn AI, các mẫu phỏng vấn tùy chỉnh và câu hỏi Luyện ngay.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={exporting || !data || data.evaluations.length === 0}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#e0e8ff] dark:border-border bg-white dark:bg-card px-3 text-xs font-semibold text-[#141b2c] dark:text-foreground shadow-xs transition-colors hover:bg-[#f1f3ff] dark:hover:bg-secondary disabled:opacity-50"
          >
            <Download className="size-3.5" aria-hidden="true" />
            {exporting ? 'Đang xuất...' : 'Xuất CSV đánh giá HR'}
          </button>
          <button
            type="button"
            onClick={reload}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#141b2c] dark:bg-primary px-3.5 text-xs font-semibold text-white dark:text-primary-foreground shadow-xs transition-opacity hover:opacity-90"
          >
            <RefreshCw className="size-3.5" aria-hidden="true" />
            Làm mới
          </button>
        </div>
      </div>

      {/* Loading / Error */}
      {!result && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <div
              key={i}
              className="h-28 animate-pulse rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card"
            />
          ))}
        </div>
      )}

      {result?.error && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#ba1a1a]/25 bg-[#ffebe8] dark:bg-red-950/50 px-5 py-4 text-sm text-[#ba1a1a] dark:text-red-300"
        >
          <span>{result.error}</span>
          <button
            type="button"
            onClick={reload}
            className="rounded-lg border border-current px-3 py-1.5 text-xs font-semibold hover:bg-black/5 dark:hover:bg-white/10"
          >
            Thử lại
          </button>
        </div>
      )}

      {data && (
        <>
          {/* Summary KPI Bento */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card p-5 shadow-xs">
              <div className="flex items-center justify-between text-xs font-semibold text-[#5c4039] dark:text-muted-foreground">
                <span>Tổng lượt đánh giá HR</span>
                <ClipboardCheck className="size-4 text-[#006b2f] dark:text-emerald-400" aria-hidden="true" />
              </div>
              <p className="mt-2 text-2xl font-bold text-[#141b2c] dark:text-foreground">
                {data.summary.totalEvaluations.toLocaleString('vi-VN')}
              </p>
              <p className="mt-1 text-xs text-[#5c4039] dark:text-muted-foreground">
                Trên {data.summary.evaluatedProfiles} hồ sơ ứng tuyển
              </p>
            </div>

            <div className="rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card p-5 shadow-xs">
              <div className="flex items-center justify-between text-xs font-semibold text-[#5c4039] dark:text-muted-foreground">
                <span>Điểm trung bình AI (HR chấm)</span>
                <Star className="size-4 text-[#d97706] dark:text-amber-400" aria-hidden="true" />
              </div>
              <p className="mt-2 text-2xl font-bold text-[#141b2c] dark:text-foreground">
                {data.summary.overallAvgScore != null ? `${data.summary.overallAvgScore} / 5` : '—'}
              </p>
              <p className="mt-1 text-xs text-[#5c4039] dark:text-muted-foreground">
                Trung bình cộng cả 4 giai đoạn AI
              </p>
            </div>

            <div className="rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card p-5 shadow-xs">
              <div className="flex items-center justify-between text-xs font-semibold text-[#5c4039] dark:text-muted-foreground">
                <span>Mẫu phỏng vấn hệ thống</span>
                <SlidersHorizontal className="size-4 text-[#7c3aed] dark:text-violet-400" aria-hidden="true" />
              </div>
              <p className="mt-2 text-2xl font-bold text-[#141b2c] dark:text-foreground">
                {data.summary.systemPresets.toLocaleString('vi-VN')}
              </p>
              <p className="mt-1 text-xs text-[#5c4039] dark:text-muted-foreground">
                Trong đó có {data.summary.customPresets} mẫu tùy chỉnh do HR tạo
              </p>
            </div>

            <div className="rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card p-5 shadow-xs">
              <div className="flex items-center justify-between text-xs font-semibold text-[#5c4039] dark:text-muted-foreground">
                <span>Câu hỏi Luyện ngay từ HR</span>
                <BookOpenCheck className="size-4 text-[#b45309] dark:text-amber-400" aria-hidden="true" />
              </div>
              <p className="mt-2 text-2xl font-bold text-[#141b2c] dark:text-foreground">
                {data.summary.hrDrillsTotal.toLocaleString('vi-VN')}
              </p>
              <p className="mt-1 text-xs text-[#5c4039] dark:text-muted-foreground">
                Đã xuất bản: {data.summary.hrDrillsPublished} · Nháp:{' '}
                {Math.max(0, data.summary.hrDrillsTotal - data.summary.hrDrillsPublished)}
              </p>
            </div>
          </div>

          {/* 4-Stage Average Breakdown */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {data.summary.stageAverages.map((row) => {
              const meta = STAGE_META[row.stage] ?? {
                label: row.stage,
                short: row.stage,
                badgeClass: 'bg-[#f1f3ff] text-[#141b2c]',
              };
              const widthPct = row.avgScore != null ? Math.round((row.avgScore / 5) * 100) : 0;
              return (
                <div
                  key={row.stage}
                  className="rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card p-4 shadow-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ${meta.badgeClass}`}>
                      {meta.short}
                    </span>
                    <span className="text-xs font-bold tabular-nums text-[#141b2c] dark:text-foreground">
                      {row.avgScore != null ? `${row.avgScore}/5` : '—'}
                    </span>
                  </div>
                  <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-[#eef1ff] dark:bg-secondary">
                    <div
                      className="h-full rounded-full bg-[#006b2f] dark:bg-emerald-500 transition-all"
                      style={{ width: `${widthPct}%` }}
                    />
                  </div>
                  <p className="mt-1.5 text-[11px] text-[#5c4039] dark:text-muted-foreground">
                    {row.count} lượt đánh giá
                  </p>
                </div>
              );
            })}
          </div>

          {/* Tab Navigation + Filters */}
          <div className="flex flex-col justify-between gap-3 rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card p-4 shadow-xs lg:flex-row lg:items-center">
            <div role="tablist" aria-label="Nhóm kết quả HR" className="flex flex-wrap gap-1.5">
              {(
                [
                  { key: 'evaluations', label: `Đánh giá AI (${data.evaluations.length})`, icon: Sparkles },
                  { key: 'presets', label: `Cấu hình phỏng vấn (${data.presets.length})`, icon: SlidersHorizontal },
                  { key: 'drills', label: `Luyện ngay từ HR (${data.hrDrills.length})`, icon: BookOpenCheck },
                ] as const
              ).map(({ key, label, icon: Icon }) => {
                const active = activeTab === key;
                return (
                  <button
                    key={key}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setActiveTab(key)}
                    className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition-colors ${
                      active
                        ? 'bg-[#141b2c] text-white dark:bg-primary dark:text-primary-foreground'
                        : 'bg-[#f1f3ff] text-[#5c4039] hover:bg-[#e0e8ff] dark:bg-secondary dark:text-muted-foreground dark:hover:bg-secondary/80'
                    }`}
                  >
                    <Icon className="size-3.5" aria-hidden="true" />
                    {label}
                  </button>
                );
              })}
            </div>

            {activeTab !== 'presets' && (
              <div className="flex flex-wrap items-center gap-2">
                {activeTab === 'evaluations' && (
                  <>
                    <select
                      aria-label="Lọc theo giai đoạn AI"
                      value={stageFilter}
                      onChange={(e) => setStageFilter(e.target.value as StageFilter)}
                      className="h-9 rounded-lg border border-[#e0e8ff] dark:border-border bg-[#f9f9ff] dark:bg-background px-2.5 text-xs font-medium text-[#141b2c] dark:text-foreground"
                    >
                      <option value="ALL">Tất cả giai đoạn</option>
                      <option value="SKILL_EXTRACTION">1. Trích xuất kỹ năng</option>
                      <option value="SKILL_GAP">2. Phân tích Skill Gap</option>
                      <option value="QUESTION_GENERATION">3. Tạo câu hỏi</option>
                      <option value="INTERVIEW_PERFORMANCE">4. Phỏng vấn AI</option>
                    </select>
                    <select
                      aria-label="Lọc theo mức điểm"
                      value={scoreFilter}
                      onChange={(e) => setScoreFilter(e.target.value as ScoreFilter)}
                      className="h-9 rounded-lg border border-[#e0e8ff] dark:border-border bg-[#f9f9ff] dark:bg-background px-2.5 text-xs font-medium text-[#141b2c] dark:text-foreground"
                    >
                      <option value="ALL">Tất cả mức điểm</option>
                      <option value="LOW">1–2 điểm (Cần cải thiện)</option>
                      <option value="MID">3 điểm (Trung bình)</option>
                      <option value="HIGH">4–5 điểm (Tốt / Xuất sắc)</option>
                    </select>
                  </>
                )}
                <div className="relative min-w-[210px] flex-1 sm:flex-initial">
                  <Search
                    className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-[#907067] dark:text-muted-foreground"
                    aria-hidden="true"
                  />
                  <input
                    type="search"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Tìm nhận xét, ứng viên, HR..."
                    className="h-9 w-full rounded-lg border border-[#e0e8ff] dark:border-border bg-[#f9f9ff] dark:bg-background pl-8 pr-3 text-xs text-[#141b2c] dark:text-foreground placeholder:text-[#907067] dark:placeholder:text-muted-foreground"
                  />
                </div>
              </div>
            )}
          </div>

          {/* TAB 1: 4-Stage AI Evaluations */}
          {activeTab === 'evaluations' && (
            <section className="overflow-hidden rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card shadow-xs">
              {filteredEvaluations.length === 0 ? (
                <div className="px-6 py-12 text-center text-sm text-[#5c4039] dark:text-muted-foreground">
                  Chưa có đánh giá nào từ HR khớp với bộ lọc hiện tại.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[820px] text-left text-xs">
                    <thead className="border-b border-[#e0e8ff] dark:border-border bg-[#f4f6ff] dark:bg-secondary/60 text-[11px] font-semibold uppercase tracking-wide text-[#5c4039] dark:text-muted-foreground">
                      <tr>
                        <th className="px-4 py-3">Giai đoạn & Điểm</th>
                        <th className="px-4 py-3">Hồ sơ / Ứng viên</th>
                        <th className="px-4 py-3">Nhận xét từ HR</th>
                        <th className="px-4 py-3">Chuyên gia HR</th>
                        <th className="px-4 py-3 text-right">Thời gian</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#eef1ff] dark:divide-border">
                      {filteredEvaluations.map((item) => {
                        const meta = STAGE_META[item.stage] ?? {
                          label: item.stage,
                          short: item.stage,
                          badgeClass: 'bg-[#f1f3ff] text-[#141b2c]',
                        };
                        return (
                          <tr
                            key={item.id}
                            className="align-top transition-colors hover:bg-[#f9faff] dark:hover:bg-secondary/30"
                          >
                            <td className="px-4 py-3">
                              <div className="flex flex-col items-start gap-1.5">
                                <span className={`inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${meta.badgeClass}`}>
                                  {meta.label}
                                </span>
                                <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-bold ${scoreBadgeClass(item.score)}`}>
                                  <Star className="size-3 fill-current" aria-hidden="true" />
                                  {item.score} / 5
                                </span>
                              </div>
                            </td>
                            <td className="px-4 py-3">
                              <p className="font-medium text-[#141b2c] dark:text-foreground">
                                {item.roleTitle}
                                {item.company ? ` · ${item.company}` : ''}
                              </p>
                              <p className="mt-0.5 text-[11px] text-[#5c4039] dark:text-muted-foreground">
                                {item.candidateName}
                                {item.candidateEmail ? ` (${item.candidateEmail})` : ''}
                              </p>
                            </td>
                            <td className="max-w-md px-4 py-3 text-[#141b2c] dark:text-foreground">
                              {item.comment ? (
                                <p className="whitespace-pre-wrap break-words leading-relaxed">{item.comment}</p>
                              ) : (
                                <span className="italic text-[#907067] dark:text-muted-foreground">Không có nhận xét kèm theo</span>
                              )}
                            </td>
                            <td className="px-4 py-3">
                              <p className="font-medium text-[#141b2c] dark:text-foreground">{item.reviewerName}</p>
                              {item.reviewerEmail && (
                                <p className="text-[11px] text-[#5c4039] dark:text-muted-foreground">{item.reviewerEmail}</p>
                              )}
                            </td>
                            <td className="px-4 py-3 text-right tabular-nums text-[#5c4039] dark:text-muted-foreground">
                              {formatDateTime(item.reviewedAt)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {/* TAB 2: Interview Presets (Built-in + Custom HR) */}
          {activeTab === 'presets' && (
            <section className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {data.presets.length === 0 ? (
                <div className="col-span-full rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card px-6 py-12 text-center text-sm text-[#5c4039] dark:text-muted-foreground shadow-xs">
                  Chưa có mẫu cấu hình phỏng vấn nào được lưu.
                </div>
              ) : (
                data.presets.map((preset) => (
                  <article
                    key={preset.presetKey}
                    className="flex flex-col justify-between gap-4 rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card p-5 shadow-xs"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h2 className="text-sm font-semibold text-[#141b2c] dark:text-foreground">
                            {preset.label}
                          </h2>
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                              preset.custom
                                ? 'bg-[#ede9fe] text-[#6d28d9] dark:bg-violet-950/60 dark:text-violet-300'
                                : 'bg-[#f1f3ff] text-[#5c4039] dark:bg-secondary dark:text-muted-foreground'
                            }`}
                          >
                            {preset.custom ? 'Mẫu tùy chỉnh HR' : 'Mẫu mặc định'}
                          </span>
                        </div>
                        <p className="mt-0.5 text-[11px] font-mono text-[#5c4039] dark:text-muted-foreground">
                          Mã: {preset.presetKey}
                        </p>
                      </div>
                      <span className="shrink-0 rounded-full bg-[#e9edff] px-2.5 py-0.5 text-[11px] font-semibold text-[#141b2c] dark:bg-secondary dark:text-foreground">
                        v{preset.revision}
                      </span>
                    </div>

                    <dl className="grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-3">
                      <div className="rounded-xl bg-[#f9faff] dark:bg-secondary/50 p-2.5">
                        <dt className="text-[11px] text-[#5c4039] dark:text-muted-foreground">Thời lượng</dt>
                        <dd className="mt-0.5 font-semibold text-[#141b2c] dark:text-foreground">
                          {Math.round(preset.durationSeconds / 60)} phút
                        </dd>
                      </div>
                      <div className="rounded-xl bg-[#f9faff] dark:bg-secondary/50 p-2.5">
                        <dt className="text-[11px] text-[#5c4039] dark:text-muted-foreground">Số câu tối đa</dt>
                        <dd className="mt-0.5 font-semibold text-[#141b2c] dark:text-foreground">
                          {preset.maxQuestions} câu
                        </dd>
                      </div>
                      <div className="rounded-xl bg-[#f9faff] dark:bg-secondary/50 p-2.5">
                        <dt className="text-[11px] text-[#5c4039] dark:text-muted-foreground">Câu / mục tiêu</dt>
                        <dd className="mt-0.5 font-semibold text-[#141b2c] dark:text-foreground">
                          Tối đa {preset.maxQuestionsPerObjective}
                        </dd>
                      </div>
                      <div className="rounded-xl bg-[#f9faff] dark:bg-secondary/50 p-2.5">
                        <dt className="text-[11px] text-[#5c4039] dark:text-muted-foreground">Hình thức</dt>
                        <dd className="mt-0.5 font-semibold text-[#141b2c] dark:text-foreground">
                          {preset.interactionMode === 'VOICE' ? 'Giọng nói (Voice)' : 'Văn bản (Text)'}
                        </dd>
                      </div>
                      <div className="rounded-xl bg-[#f9faff] dark:bg-secondary/50 p-2.5">
                        <dt className="text-[11px] text-[#5c4039] dark:text-muted-foreground">Trọng tâm</dt>
                        <dd className="mt-0.5 font-semibold text-[#141b2c] dark:text-foreground">
                          {preset.focusedQuestionMode
                            ? MODE_LABELS[preset.focusedQuestionMode] ?? preset.focusedQuestionMode
                            : 'Tổng hợp'}
                        </dd>
                      </div>
                      <div className="rounded-xl bg-[#f9faff] dark:bg-secondary/50 p-2.5">
                        <dt className="text-[11px] text-[#5c4039] dark:text-muted-foreground">Mục đích</dt>
                        <dd className="mt-0.5 font-semibold text-[#141b2c] dark:text-foreground">
                          {preset.sessionPurpose === 'PRACTICE' ? 'Luyện tập' : 'Đánh giá năng lực'}
                        </dd>
                      </div>
                    </dl>
                  </article>
                ))
              )}
            </section>
          )}

          {/* TAB 3: HR Study Drills */}
          {activeTab === 'drills' && (
            <section className="space-y-4">
              {onNavigateToDrills && (
                <div className="flex items-center justify-between rounded-2xl border border-[#e0e8ff] dark:border-border bg-[#f4f6ff] dark:bg-secondary/40 px-4 py-3 text-xs">
                  <span className="text-[#5c4039] dark:text-muted-foreground">
                    Bạn có thể chỉnh sửa, duyệt xuất bản hoặc xóa các câu hỏi này trực tiếp trong trang Quản lý Luyện ngay.
                  </span>
                  <button
                    type="button"
                    onClick={onNavigateToDrills}
                    className="inline-flex shrink-0 items-center gap-1 font-semibold text-[#006b2f] dark:text-emerald-400 hover:underline"
                  >
                    Mở Quản lý Luyện ngay
                    <ArrowRight className="size-3.5" aria-hidden="true" />
                  </button>
                </div>
              )}

              {filteredDrills.length === 0 ? (
                <div className="rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card px-6 py-12 text-center text-sm text-[#5c4039] dark:text-muted-foreground shadow-xs">
                  Chưa có câu hỏi Luyện ngay nào do tài khoản HR tạo khớp với bộ lọc.
                </div>
              ) : (
                <div className="grid grid-cols-1 gap-4">
                  {filteredDrills.map((drill) => {
                    const choices = [drill.choiceA, drill.choiceB, drill.choiceC, drill.choiceD];
                    return (
                      <article
                        key={drill.id}
                        className="rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card p-5 shadow-xs"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="rounded-md bg-[#e9edff] dark:bg-secondary px-2 py-0.5 text-[11px] font-semibold uppercase text-[#141b2c] dark:text-foreground">
                                {drill.skill}
                              </span>
                              <span
                                className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                                  drill.published
                                    ? 'bg-[#daf8e0] text-[#006b2f] dark:bg-emerald-950/60 dark:text-emerald-300'
                                    : 'bg-[#f1f3ff] text-[#5c4039] dark:bg-secondary dark:text-muted-foreground'
                                }`}
                              >
                                {drill.published ? 'Đã xuất bản' : 'Bản nháp'}
                              </span>
                              <span className="text-[11px] text-[#5c4039] dark:text-muted-foreground">
                                rev {drill.revision} · {drill.attempts} lượt làm
                              </span>
                            </div>
                            <h3 className="text-sm font-semibold text-[#141b2c] dark:text-foreground">
                              {drill.objective}
                            </h3>
                          </div>

                          <div className="text-right text-[11px] text-[#5c4039] dark:text-muted-foreground">
                            <p className="font-medium text-[#141b2c] dark:text-foreground">{drill.ownerName}</p>
                            {drill.ownerEmail && <p>{drill.ownerEmail}</p>}
                          </div>
                        </div>

                        {choices.some(Boolean) && (
                          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                            {choices.map((text, idx) => {
                              if (!text) return null;
                              const isCorrect = drill.correctIndex === idx;
                              return (
                                <div
                                  key={LETTERS[idx]}
                                  className={`flex items-start gap-2 rounded-xl border px-3 py-2 text-xs ${
                                    isCorrect
                                      ? 'border-[#006b2f]/40 bg-[#daf8e0]/50 text-[#005224] dark:border-emerald-500/40 dark:bg-emerald-950/35 dark:text-emerald-200'
                                      : 'border-[#eef1ff] dark:border-border bg-[#f9faff] dark:bg-background text-[#141b2c] dark:text-foreground'
                                  }`}
                                >
                                  <span className="font-bold">{LETTERS[idx]}.</span>
                                  <span className="flex-1">{text}</span>
                                  {isCorrect && (
                                    <CheckCircle2 className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}

                        {drill.explanation && (
                          <p className="mt-3 rounded-xl bg-[#f9faff] dark:bg-secondary/40 px-3 py-2 text-xs text-[#5c4039] dark:text-muted-foreground">
                            <span className="font-semibold text-[#141b2c] dark:text-foreground">Giải thích: </span>
                            {drill.explanation}
                          </p>
                        )}
                      </article>
                    );
                  })}
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
