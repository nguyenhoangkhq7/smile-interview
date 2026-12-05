'use client';

import { useMemo, useRef, useState } from 'react';
import {
  CheckCircle2,
  CircleCheck,
  FileEdit,
  FileText,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Tags,
  Trash2,
} from 'lucide-react';
import { useDrillManagement } from '@/hooks/useDrillManagement';
import { drills, kindNames, type DrillTemplate, type Scope } from '@/services/studyDrills';
import { DrillTemplateEditor } from './DrillTemplateEditor';

const LETTERS = ['A', 'B', 'C', 'D'] as const;

export function DrillManagement({ scope }: { scope: Scope }) {
  const state = useDrillManagement(scope);
  const [editor, setEditor] = useState<DrillTemplate | 'new' | null>(null);
  const [query, setQuery] = useState('');
  const [skillFilter, setSkillFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'PUBLISHED' | 'DRAFT'>('ALL');
  const editorContainerRef = useRef<HTMLDivElement>(null);

  function openEditor(target: DrillTemplate | 'new') {
    setEditor(target);
    window.requestAnimationFrame(() => {
      editorContainerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }

  const item = editor && editor !== 'new' ? editor : undefined;

  const skills = useMemo(() => {
    const map = new Map<string, string>();
    for (const t of state.templates) {
      const key = t.skill.trim().toLowerCase();
      if (key && !map.has(key)) map.set(key, t.skill.trim());
    }
    return Array.from(map.entries())
      .sort((a, b) => a[1].localeCompare(b[1]))
      .map(([key, label]) => ({ key, label }));
  }, [state.templates]);

  const stats = useMemo(() => {
    const published = state.templates.filter((t) => t.published).length;
    return {
      total: state.templates.length,
      published,
      draft: state.templates.length - published,
      skills: skills.length,
    };
  }, [state.templates, skills.length]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return state.templates.filter((t) => {
      if (skillFilter !== 'ALL' && t.skill.trim().toLowerCase() !== skillFilter) return false;
      if (statusFilter === 'PUBLISHED' && !t.published) return false;
      if (statusFilter === 'DRAFT' && t.published) return false;
      if (q) {
        const hay = `${t.skill} ${t.objective} ${(t.choices ?? []).join(' ')} ${t.explanation ?? ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [state.templates, query, skillFilter, statusFilter]);

  const kpiTiles = [
    ['Tổng câu hỏi', stats.total, FileText, 'bg-[#e5f1ff] dark:bg-sky-950 text-[#186392] dark:text-sky-300'],
    ['Đã phát hành', stats.published, CircleCheck, 'bg-[#daf8e0] dark:bg-emerald-950 text-[#006b2f] dark:text-emerald-300'],
    ['Bản nháp', stats.draft, FileEdit, 'bg-[#f1f3ff] dark:bg-muted text-[#5c4039] dark:text-muted-foreground'],
    ['Số kỹ năng', stats.skills, Tags, 'bg-[#ffdfd1]/60 dark:bg-amber-950/60 text-[#722600] dark:text-amber-300'],
  ] as const;

  async function handleDelete(t: DrillTemplate) {
    if (!window.confirm(`Xóa câu hỏi thuộc kỹ năng "${t.skill}" khỏi ngân hàng?`)) return;
    const ok = await state.run(() => drills.remove(scope, t.id), 'Đã xóa câu hỏi.');
    if (ok && item?.id === t.id) setEditor(null);
  }

  return (
    <div className="flex w-full flex-col gap-6 pb-8">
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold leading-8 tracking-tight text-[#141b2c] dark:text-foreground">
            Quản lý Luyện ngay
          </h1>
          <p className="max-w-2xl text-sm leading-5 text-[#5c4039] dark:text-muted-foreground">
            Ngân hàng câu hỏi trắc nghiệm ngắn theo kỹ năng JD để ứng viên ôn tập và kiểm tra nhanh ngay trong lộ trình.
          </p>
        </div>

        <button
          type="button"
          onClick={() => openEditor('new')}
          className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground shadow-sm transition-all hover:bg-primary-hover active:bg-primary-pressed sm:self-auto cursor-pointer"
        >
          <Plus className="size-4" aria-hidden="true" />
          Tạo câu hỏi
        </button>
      </div>

      {/* KPI Bento */}
      <dl className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {kpiTiles.map(([label, count, Icon, color]) => (
          <div
            key={label}
            className="flex items-center justify-between gap-2 rounded-xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-4 shadow-xs"
          >
            <div>
              <dt className="text-xs font-semibold uppercase tracking-wide text-[#5c4039] dark:text-muted-foreground">
                {label}
              </dt>
              <dd className="mt-1 text-2xl font-bold tabular-nums text-[#141b2c] dark:text-foreground">
                {count.toLocaleString('vi-VN')}
              </dd>
            </div>
            <span className={`grid size-10 shrink-0 place-items-center rounded-xl ${color}`}>
              <Icon className="size-5" aria-hidden="true" />
            </span>
          </div>
        ))}
      </dl>

      {/* Alerts & Status */}
      {state.error && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#ba1a1a]/20 bg-[#ffebe8] dark:bg-red-950/55 px-4 py-3 text-sm text-[#ba1a1a] dark:text-red-300"
        >
          <span>{state.error}</span>
          <button
            type="button"
            onClick={state.reload}
            className="inline-flex items-center gap-1.5 rounded-lg bg-white/80 dark:bg-card px-3 py-1.5 text-xs font-semibold text-[#ba1a1a] dark:text-red-300 transition-colors hover:bg-white dark:hover:bg-card/80 cursor-pointer"
          >
            <RefreshCw className="size-3.5" aria-hidden="true" />
            Tải lại
          </button>
        </div>
      )}

      {state.notice && (
        <div
          role="status"
          className="rounded-xl border border-[#006b2f]/20 bg-[#daf8e0] dark:bg-emerald-950/55 px-4 py-3 text-sm font-medium text-[#006b2f] dark:text-emerald-300"
        >
          {state.notice}
        </div>
      )}

      {/* Create / Edit Form */}
      <div ref={editorContainerRef} className="scroll-mt-6">
        {editor && (
          <DrillTemplateEditor
            key={item?.id ?? 'new'}
            scope={scope}
            item={item}
            busy={state.busy}
            cancel={() => setEditor(null)}
            save={async (data) => {
              if (
                await state.run(
                  () => drills.save(scope, data, item?.id),
                  item ? 'Đã cập nhật câu hỏi.' : 'Đã thêm câu hỏi mới vào ngân hàng.',
                )
              ) {
                setEditor(null);
              }
            }}
          />
        )}
      </div>

      {/* Filter Bar */}
      <div className="flex flex-col gap-3 rounded-xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-3.5 shadow-xs sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-[#907067]"
            aria-hidden="true"
          />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Tìm theo câu hỏi, đáp án hoặc kỹ năng..."
            className="w-full rounded-lg border border-[#dbe2f9] dark:border-border bg-[#f9f9ff] dark:bg-background py-2 pl-9 pr-3 text-sm text-[#141b2c] dark:text-foreground placeholder:text-[#907067] focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Lọc theo kỹ năng"
            value={skillFilter}
            onChange={(e) => setSkillFilter(e.target.value)}
            className="rounded-lg border border-[#dbe2f9] dark:border-border bg-[#f9f9ff] dark:bg-background px-3 py-2 text-xs font-medium text-[#141b2c] dark:text-foreground"
          >
            <option value="ALL">Tất cả kỹ năng ({skills.length})</option>
            {skills.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Lọc theo trạng thái"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as 'ALL' | 'PUBLISHED' | 'DRAFT')}
            className="rounded-lg border border-[#dbe2f9] dark:border-border bg-[#f9f9ff] dark:bg-background px-3 py-2 text-xs font-medium text-[#141b2c] dark:text-foreground"
          >
            <option value="ALL">Tất cả trạng thái</option>
            <option value="PUBLISHED">Đã phát hành</option>
            <option value="DRAFT">Bản nháp</option>
          </select>
        </div>
      </div>

      {/* Loading */}
      {state.loading && (
        <div className="flex items-center gap-2 rounded-xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-5 text-sm text-[#5c4039] dark:text-muted-foreground shadow-xs">
          <RefreshCw className="size-4 animate-spin" aria-hidden="true" />
          <span>Đang tải ngân hàng câu hỏi…</span>
        </div>
      )}

      {/* Question Cards */}
      <div className="space-y-3">
        {filtered.map((t) => {
          const hasQuiz = Array.isArray(t.choices) && t.choices.length > 0;
          return (
            <article
              key={t.id}
              className="space-y-3.5 rounded-xl border border-[#e0e8ff]/70 dark:border-border bg-white dark:bg-card p-5 shadow-xs transition-shadow hover:shadow-sm"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1 space-y-2">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="rounded-md bg-[#f1f3ff] dark:bg-muted px-2.5 py-0.5 font-mono font-semibold text-[#141b2c] dark:text-foreground">
                      {t.skill}
                    </span>
                    <span
                      className={`rounded-md px-2.5 py-0.5 font-medium ${
                        t.published
                          ? 'bg-[#daf8e0] dark:bg-emerald-950 text-[#006b2f] dark:text-emerald-300'
                          : 'bg-[#f1f3ff] dark:bg-muted text-[#5c4039] dark:text-muted-foreground'
                      }`}
                    >
                      {t.published ? 'Đã phát hành' : 'Bản nháp'}
                    </span>
                    {!hasQuiz && (
                      <span className="rounded-md bg-[#e5f1ff] dark:bg-sky-950 px-2.5 py-0.5 font-medium text-[#186392] dark:text-sky-300">
                        {kindNames[t.kind]} · Mẫu cũ
                      </span>
                    )}
                  </div>

                  <h2 className="text-base font-semibold leading-snug text-[#141b2c] dark:text-foreground">
                    {t.objective}
                  </h2>
                </div>

                {t.editable ? (
                  <div className="flex shrink-0 items-center gap-2">
                    <button
                      type="button"
                      onClick={() => openEditor(t)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-[#dbe2f9] dark:border-border bg-white dark:bg-card px-3 py-1.5 text-xs font-semibold text-[#141b2c] dark:text-foreground shadow-xs transition-colors hover:bg-[#f1f3ff] dark:hover:bg-muted cursor-pointer"
                    >
                      <Pencil className="size-3.5" aria-hidden="true" />
                      Sửa
                    </button>
                    <button
                      type="button"
                      disabled={state.busy}
                      onClick={() => void handleDelete(t)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-[#ba1a1a]/25 bg-white dark:bg-card px-3 py-1.5 text-xs font-semibold text-[#ba1a1a] dark:text-red-300 shadow-xs transition-colors hover:bg-[#ffebe8] dark:hover:bg-red-950/50 disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
                    >
                      <Trash2 className="size-3.5" aria-hidden="true" />
                      Xóa
                    </button>
                  </div>
                ) : (
                  <span className="shrink-0 rounded-md bg-[#f1f3ff] dark:bg-muted px-2.5 py-1 text-xs font-medium text-[#5c4039] dark:text-muted-foreground">
                    Chỉ xem
                  </span>
                )}
              </div>

              {hasQuiz && (
                <div className="grid gap-2 sm:grid-cols-2">
                  {t.choices!.map((choice, idx) => {
                    const isCorrect = t.correctIndex === idx;
                    return (
                      <div
                        key={idx}
                        className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-xs leading-5 ${
                          isCorrect
                            ? 'border-[#006b2f]/30 bg-[#daf8e0]/50 dark:border-emerald-500/30 dark:bg-emerald-950/35 font-medium text-[#004d21] dark:text-emerald-200'
                            : 'border-[#eef0ff] dark:border-border bg-[#f9f9ff] dark:bg-muted/40 text-[#5c4039] dark:text-muted-foreground'
                        }`}
                      >
                        <span className="mt-0.5 shrink-0 font-bold">{LETTERS[idx] ?? idx + 1}.</span>
                        <span className="min-w-0 flex-1">{choice}</span>
                        {isCorrect && (
                          <CheckCircle2
                            className="mt-0.5 size-4 shrink-0 text-[#006b2f] dark:text-emerald-400"
                            aria-label="Đáp án đúng"
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {t.explanation && (
                <p className="rounded-lg bg-[#f9f9ff] dark:bg-muted/40 px-3.5 py-2 text-xs leading-5 text-[#5c4039] dark:text-muted-foreground">
                  <strong className="font-semibold text-[#141b2c] dark:text-foreground">Giải thích:</strong>{' '}
                  {t.explanation}
                </p>
              )}
            </article>
          );
        })}
      </div>

      {!state.loading && !filtered.length && (
        <div className="rounded-xl border border-dashed border-[#dbe2f9] dark:border-border bg-white/70 dark:bg-card/50 p-10 text-center text-sm text-[#5c4039] dark:text-muted-foreground">
          {state.templates.length === 0 ? (
            <>
              Chưa có câu hỏi nào trong ngân hàng. Nhấn <strong>Tạo câu hỏi</strong> để bắt đầu.
            </>
          ) : (
            'Không tìm thấy câu hỏi phù hợp với bộ lọc hiện tại.'
          )}
        </div>
      )}
    </div>
  );
}
