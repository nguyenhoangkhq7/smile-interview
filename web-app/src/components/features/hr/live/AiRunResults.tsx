'use client';

import { useMemo, useState } from 'react';
import { ChevronDown, Eye, FileText, ScanSearch, Target, TriangleAlert } from 'lucide-react';
import type { AiAnalysis, ExtractedSkill, GeneratedQuestion } from '@/services/hrAiRuns';
import { alignmentLabels, number, percent } from './Present';
import { CaseRows } from './CaseRows';
import review from './case-review.module.css';
import styles from '../hr-workspace.module.css';

export type OpenDocFn = (kind: 'cv' | 'jd', highlight?: string) => void;

const questionModes: Record<string, string> = {
  CODING: 'Lập trình',
  DEBUGGING: 'Gỡ lỗi',
  DESIGN: 'Thiết kế',
  TECHNICAL_EXPLANATION: 'Giải thích kỹ thuật',
  BEHAVIORAL: 'Hành vi',
};

function Excerpts({
  excerpts,
  kind,
  onOpenDoc,
}: {
  excerpts: unknown;
  kind?: 'cv' | 'jd';
  onOpenDoc?: OpenDocFn;
}) {
  if (!Array.isArray(excerpts)) return null;
  const list = excerpts.filter((item): item is string => typeof item === 'string' && item.trim().length > 0);
  if (!list.length) return null;
  return (
    <div className="space-y-1">
      {list.map((item, index) => (
        <div key={index} className="group/quote flex items-start gap-1.5">
          <blockquote className={styles.quote + ' flex-1 text-xs leading-snug text-foreground/85'}>
            “{item}”
          </blockquote>
          {kind && onOpenDoc && (
            <button
              type="button"
              onClick={() => onOpenDoc(kind, item.slice(0, 60))}
              title={`Xem đoạn này trong ${kind.toUpperCase()}`}
              className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded text-muted-foreground opacity-70 transition-all hover:bg-primary/10 hover:text-primary hover:opacity-100 cursor-pointer"
            >
              <Eye size={12} aria-hidden="true" />
            </button>
          )}
        </div>
      ))}
    </div>
  );
}

function ExtractedSkills({
  title,
  kind,
  skills,
  onOpenDoc,
}: {
  title: string;
  kind: 'cv' | 'jd';
  skills: ExtractedSkill[] | null;
  onOpenDoc?: OpenDocFn;
}) {
  const groups = new Map<string, ExtractedSkill>();
  for (const skill of skills ?? []) {
    const key = (skill.skill_name || skill.skill_id).normalize('NFKC').trim().toLocaleLowerCase('vi');
    const previous = groups.get(key);
    if (!previous) groups.set(key, { ...skill });
    else {
      previous.evidence_spans = [...new Set([...(previous.evidence_spans ?? []), ...(skill.evidence_spans ?? [])])];
      if (skill.type === 'explicit') previous.type = skill.type;
    }
  }
  const items = Array.isArray(skills) ? [...groups.values()] : null;

  return (
    <div className={review.skillSource}>
      <div className={review.sourceHeading}>
        <FileText size={14} aria-hidden="true" />
        <span>{title}</span>
        {items && <span className={review.count}>{items.length}</span>}
        {onOpenDoc && (
          <button
            type="button"
            onClick={() => onOpenDoc(kind)}
            title={kind === 'cv' ? 'Mở cửa sổ xem CV gốc' : 'Mở cửa sổ xem JD gốc'}
            aria-label={kind === 'cv' ? 'Xem văn bản CV gốc' : 'Xem văn bản JD gốc'}
            className="inline-flex items-center gap-1 rounded-md border border-border bg-card px-2 py-0.5 text-[11px] font-medium text-foreground shadow-2xs transition-colors hover:border-primary/40 hover:bg-primary/10 hover:text-primary cursor-pointer"
          >
            <Eye size={13} aria-hidden="true" />
            <span>{kind === 'cv' ? 'Xem CV' : 'Xem JD'}</span>
          </button>
        )}
      </div>
      {items === null && <p className={review.empty}>Chưa lưu dữ liệu trích xuất.</p>}
      {items?.length === 0 && <p className={review.empty}>Không tìm thấy kỹ năng.</p>}
      <CaseRows preview={8}>
        {items?.map((skill, index) => (
          <details key={skill.skill_id + ':' + index} className={review.resultRow}>
            <summary>
              <span>{skill.skill_name || skill.skill_id}</span>
              <span className="text-[10px] font-medium text-muted-foreground">
                {skill.type === 'implicit' ? 'Suy ra' : 'Trực tiếp'}
              </span>
              <ChevronDown size={14} aria-hidden="true" />
            </summary>
            <div className={review.rowBody}>
              {skill.confidence != null && (
                <p className={styles.muted + ' text-[11px]'}>
                  Độ tin cậy trích xuất: <strong>{percent(skill.confidence)}</strong>
                </p>
              )}
              <Excerpts excerpts={skill.evidence_spans} kind={kind} onOpenDoc={onOpenDoc} />
              {(!skill.evidence_spans || skill.evidence_spans.length === 0) && (
                <p className="text-[11px] italic text-muted-foreground">Không có trích đoạn bằng chứng.</p>
              )}
            </div>
          </details>
        ))}
      </CaseRows>
    </div>
  );
}

export function AiSkillExtractionResults({
  analysis,
  onOpenDoc,
}: {
  analysis: AiAnalysis;
  onOpenDoc?: OpenDocFn;
}) {
  return (
    <section className={review.stage}>
      <header className={review.stageHeader}>
        <ScanSearch aria-hidden="true" />
        <h3>Kỹ năng AI trích xuất từ CV & JD</h3>
        <span className="text-[11px] text-muted-foreground">
          Nhấn biểu tượng mắt để mở cửa sổ CV/JD kéo thả tự do
        </span>
      </header>
      <div className={review.sourcesGrid}>
        <ExtractedSkills title="Kỹ năng CV" kind="cv" skills={analysis.cvSkills} onOpenDoc={onOpenDoc} />
        <ExtractedSkills title="Kỹ năng JD" kind="jd" skills={analysis.jdSkills} onOpenDoc={onOpenDoc} />
      </div>
    </section>
  );
}

type AlignmentFilter = 'ALL' | 'MATCH' | 'PARTIAL' | 'MISSING';

const ALIGNMENT_STYLE: Record<string, string> = {
  MATCH: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  PARTIAL: 'border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  MISSING: 'border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300',
};

export function AiSkillGapResults({
  analysis,
  onOpenDoc,
}: {
  analysis: AiAnalysis;
  onOpenDoc?: OpenDocFn;
}) {
  const [filter, setFilter] = useState<AlignmentFilter>('ALL');
  const [showAll, setShowAll] = useState(false);

  const { skillItems, dutyItem, counts } = useMemo(() => {
    const raw = Array.isArray(analysis.gaps) ? analysis.gaps : null;
    if (!raw) return { skillItems: null, dutyItem: null, counts: { MATCH: 0, PARTIAL: 0, MISSING: 0 } };
    let duty = null as (typeof raw)[number] | null;
    const list: typeof raw = [];
    const c = { MATCH: 0, PARTIAL: 0, MISSING: 0 };
    for (const item of raw) {
      if (item.jd_skill_id === 'jd-source-duties') {
        duty = item;
        continue;
      }
      list.push(item);
      if (item.semantic_alignment === 'MATCH') c.MATCH += 1;
      else if (item.semantic_alignment === 'PARTIAL') c.PARTIAL += 1;
      else c.MISSING += 1;
    }
    return { skillItems: list, dutyItem: duty, counts: c };
  }, [analysis.gaps]);

  const filtered = useMemo(() => {
    if (!skillItems) return [];
    if (filter === 'ALL') return skillItems;
    return skillItems.filter((item) => item.semantic_alignment === filter);
  }, [skillItems, filter]);

  const visible = showAll || filter !== 'ALL' ? filtered : filtered.slice(0, 8);
  const hiddenCount = filtered.length - visible.length;

  return (
    <section className={review.stage}>
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border/70 pb-2.5">
        <div className="flex items-center gap-2">
          <Target size={16} className="shrink-0 text-primary" aria-hidden="true" />
          <h3 className="text-sm font-semibold">Phân tích khoảng trống kỹ năng (Skill Gap)</h3>
          {analysis.matchingScore != null && (
            <span className={review.stageScore} aria-label={'Điểm so khớp ' + percent(analysis.matchingScore)}>
              Khớp {percent(analysis.matchingScore)}
            </span>
          )}
          {analysis.degraded && (
            <span className="inline-flex items-center gap-1 rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-300">
              <TriangleAlert size={12} aria-hidden="true" />
              Cảnh báo chất lượng dữ liệu
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {onOpenDoc && (
            <>
              <button
                type="button"
                onClick={() => onOpenDoc('cv')}
                className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-1 text-[11px] font-medium hover:border-primary/40 hover:text-primary cursor-pointer"
              >
                <Eye size={12} aria-hidden="true" />
                CV
              </button>
              <button
                type="button"
                onClick={() => onOpenDoc('jd')}
                className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-1 text-[11px] font-medium hover:border-primary/40 hover:text-primary cursor-pointer"
              >
                <Eye size={12} aria-hidden="true" />
                JD
              </button>
            </>
          )}
        </div>
      </header>

      {skillItems === null ? (
        <p className={review.empty}>Lượt này chưa có kết quả khoảng trống kỹ năng.</p>
      ) : skillItems.length === 0 ? (
        <p className={review.empty}>Không có kết quả theo kỹ năng.</p>
      ) : (
        <div className="space-y-2.5">
          {/* Compact Filter Strip */}
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ['ALL', `Tất cả (${skillItems.length})`],
                ['MATCH', `Khớp (${counts.MATCH})`],
                ['PARTIAL', `Một phần (${counts.PARTIAL})`],
                ['MISSING', `Thiếu (${counts.MISSING})`],
              ] as const
            ).map(([key, label]) => {
              const active = filter === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setFilter(key)}
                  className={`rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer ${
                    active
                      ? 'border-primary bg-primary text-primary-foreground'
                      : 'border-border bg-muted/40 text-muted-foreground hover:bg-muted hover:text-foreground'
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>

          {/* Open, Transparent Skill Gap Cards */}
          <div className="grid gap-2">
            {visible.map((gap, index) => {
              const values = analysis.scoring?.skills?.[gap.jd_skill_id];
              const coveragePct =
                values?.coverage != null ? Math.max(0, Math.min(100, Math.round(values.coverage * 100))) : null;
              const jdSpans = [
                ...(Array.isArray(gap.jd_evidence_spans) ? gap.jd_evidence_spans : []),
                ...(gap.job_tasks ?? []).flatMap((t) => t.evidence_spans ?? []),
              ].filter((s, idx, arr) => typeof s === 'string' && s.trim().length > 0 && arr.indexOf(s) === idx);
              const cvSpans = (Array.isArray(gap.cv_evidence_spans) ? gap.cv_evidence_spans : []).filter(
                (s) => typeof s === 'string' && s.trim().length > 0,
              );

              return (
                <article
                  key={gap.jd_skill_id + ':' + index}
                  className="rounded-xl border border-border/85 bg-background/60 p-3 space-y-2"
                >
                  {/* Skill Title + Alignment + Inline Analysis Metrics */}
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                      <h4 className="text-[13px] font-semibold text-foreground break-words">
                        {gap.jd_skill_name || gap.jd_skill_id}
                      </h4>
                      {gap.matched_cv_skill_name && (
                        <span className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground">
                          ↔ CV: <strong className="font-medium text-foreground">{gap.matched_cv_skill_name}</strong>
                        </span>
                      )}
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                          ALIGNMENT_STYLE[gap.semantic_alignment] ?? 'border-border bg-muted text-muted-foreground'
                        }`}
                      >
                        {alignmentLabels[gap.semantic_alignment] ?? gap.semantic_alignment}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 text-[11px] tabular-nums">
                      <span className="rounded bg-muted/70 px-1.5 py-0.5 text-muted-foreground">
                        JD <strong className="text-foreground">{number(gap.required_proficiency)}/5</strong>
                      </span>
                      <span className="rounded bg-muted/70 px-1.5 py-0.5 text-muted-foreground">
                        CV <strong className="text-foreground">{number(values?.estimated ?? null)}/5</strong>
                      </span>
                      <span className="rounded bg-muted/70 px-1.5 py-0.5 text-muted-foreground">
                        Bao phủ <strong className="text-foreground">{percent(values?.coverage ?? null)}</strong>
                      </span>
                      <span className="rounded bg-muted/70 px-1.5 py-0.5 text-muted-foreground">
                        Gap <strong className="text-foreground">{percent(values?.gap ?? null)}</strong>
                      </span>
                      <span className="rounded bg-muted/70 px-1.5 py-0.5 text-muted-foreground">
                        Trọng số <strong className="text-foreground">{number(gap.importance_weight)}</strong>
                      </span>
                      <span className="rounded bg-muted/70 px-1.5 py-0.5 text-muted-foreground">
                        Ưu tiên <strong className="text-foreground">{number(gap.priority)}</strong>
                      </span>
                    </div>
                  </div>

                  {/* Thin Coverage Progress Bar + Similarity/Transfer Note */}
                  {coveragePct != null && (
                    <div className="flex items-center gap-2.5">
                      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
                        <div
                          className={`h-full rounded-full ${
                            gap.semantic_alignment === 'MATCH'
                              ? 'bg-emerald-500'
                              : gap.semantic_alignment === 'PARTIAL'
                                ? 'bg-amber-500'
                                : 'bg-red-500/70'
                          }`}
                          style={{ width: `${coveragePct}%` }}
                        />
                      </div>
                      {(values?.similarity != null || values?.transfer != null) && (
                        <span className="shrink-0 text-[10px] tabular-nums text-muted-foreground">
                          Tương đồng {number(values?.similarity ?? null)} · Chuyển đổi {number(values?.transfer ?? null)}
                        </span>
                      )}
                    </div>
                  )}

                  {/* Side-by-side JD & CV Evidence */}
                  <div className="grid gap-2 sm:grid-cols-2">
                    <div className="rounded-lg bg-muted/45 px-2.5 py-2 space-y-1">
                      <p className="text-[11px] font-semibold text-muted-foreground">
                        Bằng chứng yêu cầu (JD)
                      </p>
                      {jdSpans.length > 0 ? (
                        <Excerpts excerpts={jdSpans.slice(0, 3)} kind="jd" onOpenDoc={onOpenDoc} />
                      ) : (
                        <p className="text-[11px] italic text-muted-foreground">Không có trích đoạn JD.</p>
                      )}
                    </div>
                    <div className="rounded-lg bg-muted/45 px-2.5 py-2 space-y-1">
                      <p className="text-[11px] font-semibold text-muted-foreground">
                        Bằng chứng trong CV
                      </p>
                      {cvSpans.length > 0 ? (
                        <Excerpts excerpts={cvSpans.slice(0, 3)} kind="cv" onOpenDoc={onOpenDoc} />
                      ) : (
                        <p className="text-[11px] italic text-muted-foreground">
                          Chưa tìm thấy bằng chứng tương ứng trong CV.
                        </p>
                      )}
                    </div>
                  </div>
                </article>
              );
            })}
          </div>

          {hiddenCount > 0 && (
            <button
              type="button"
              onClick={() => setShowAll(true)}
              className="w-full rounded-lg border border-dashed border-border py-2 text-xs font-semibold text-primary transition-colors hover:bg-primary/5 cursor-pointer"
            >
              Xem thêm {hiddenCount} kỹ năng khác
            </button>
          )}
          {showAll && filter === 'ALL' && filtered.length > 8 && (
            <button
              type="button"
              onClick={() => setShowAll(false)}
              className="w-full rounded-lg border border-dashed border-border py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted/50 cursor-pointer"
            >
              Thu gọn danh sách
            </button>
          )}

          {dutyItem && (
            <details className="rounded-xl border border-border/70 bg-muted/30 px-3 py-2 text-xs">
              <summary className="cursor-pointer font-medium text-muted-foreground">
                Nhiệm vụ JD chưa gắn kỹ năng cụ thể ({(dutyItem.job_tasks ?? []).length})
              </summary>
              <div className="mt-2">
                <Excerpts
                  excerpts={(dutyItem.job_tasks ?? []).flatMap((task) => task.evidence_spans ?? [])}
                  kind="jd"
                  onOpenDoc={onOpenDoc}
                />
              </div>
            </details>
          )}
        </div>
      )}
    </section>
  );
}

export function AiQuestionResults({ questions }: { questions: GeneratedQuestion[] }) {
  const items = Array.isArray(questions) ? questions : [];
  if (!items.length) return <p className={review.empty}>Phiên này chưa có câu hỏi đã lưu.</p>;
  return (
    <ol className="grid gap-2">
      {items.map((question) => (
        <li
          key={question.id}
          className="rounded-xl border border-border/85 bg-background/60 p-3 space-y-1.5 text-sm"
        >
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="rounded-md bg-primary/12 px-2 py-0.5 font-bold text-primary">
              Câu {question.number}
            </span>
            {question.mode && (
              <span className="rounded-md bg-muted px-2 py-0.5 font-medium text-foreground">
                {questionModes[question.mode] ?? question.mode}
              </span>
            )}
            {question.depth != null && (
              <span className="rounded-md bg-muted/60 px-2 py-0.5 text-muted-foreground">
                Độ sâu {question.depth}
              </span>
            )}
          </div>
          <p className="text-[13px] leading-relaxed whitespace-pre-wrap break-words text-foreground">
            {question.text}
          </p>
          {question.objective && (
            <p className="text-[11px] text-muted-foreground">
              <strong className="font-medium">Mục tiêu:</strong> {question.objective}
            </p>
          )}
        </li>
      ))}
    </ol>
  );
}
