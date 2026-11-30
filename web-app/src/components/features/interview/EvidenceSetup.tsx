'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { ChevronDown, Clock3, Compass, LoaderCircle, MessageSquareText, Mic, Play, ShieldCheck, SlidersHorizontal } from 'lucide-react';
import { Button, buttonVariants } from '@/components/ui/button';
import { studyPlans } from '@/services/studyPlans';
import { applicationProfiles } from '@/services/applicationProfiles';
import { Input } from '@/components/ui/input';
import { skillLabel } from '@/components/features/applications/applicationUi';
import { InterviewLimits, InterviewStartConfig, QuestionMode, SessionPurpose, defaultConfig, evidenceInterview, questionModes } from '@/services/evidenceInterview';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { recheckChecklistHref } from '@/lib/studyRecheck';
import { RecheckAttemptEvidence } from './RecheckAttemptEvidence';

export const modeLabels: Record<QuestionMode, string> = {
  CODING: 'Lập trình', DEBUGGING: 'Tìm và sửa lỗi', DESIGN: 'Thiết kế hệ thống',
  TECHNICAL_EXPLANATION: 'Giải thích kỹ thuật', BEHAVIORAL: 'Kinh nghiệm và cách ứng xử',
};

interface InterviewPreset {
  id: string;
  label: string;
  detail: string;
  focused_question_mode: QuestionMode | null;
  minutes: number;
  questions: number;
  include_behavioral_in_mixed: boolean;
}

const INTERVIEW_PRESETS: readonly InterviewPreset[] = [
  {
    id: 'screening',
    label: 'Sàng lọc nhanh',
    detail: 'Tổng hợp · 15p · 6 câu',
    focused_question_mode: null,
    minutes: 15,
    questions: 6,
    include_behavioral_in_mixed: true,
  },
  {
    id: 'coding',
    label: 'Luyện Coding',
    detail: 'Lập trình · 30p · 4 câu',
    focused_question_mode: 'CODING',
    minutes: 30,
    questions: 4,
    include_behavioral_in_mixed: false,
  },
  {
    id: 'design',
    label: 'Thiết kế hệ thống',
    detail: 'Design · 30p · 5 câu',
    focused_question_mode: 'DESIGN',
    minutes: 30,
    questions: 5,
    include_behavioral_in_mixed: false,
  },
  {
    id: 'behavioral',
    label: 'Hành vi STAR',
    detail: 'Behavioral · 20p · 6 câu',
    focused_question_mode: 'BEHAVIORAL',
    minutes: 20,
    questions: 6,
    include_behavioral_in_mixed: false,
  },
  {
    id: 'full-mock',
    label: 'Phỏng vấn đầy đủ',
    detail: 'Tổng hợp · 40p · 12 câu',
    focused_question_mode: null,
    minutes: 40,
    questions: 12,
    include_behavioral_in_mixed: true,
  },
];

interface FocusableSkill {
  id: string;
  label: string;
  isCore: boolean;
}

const interactionOptions = [
  {
    value: 'TEXT',
    title: 'Bằng văn bản',
    description: 'Đọc câu hỏi, viết câu trả lời và code theo nhịp của bạn.',
    icon: MessageSquareText,
  },
  {
    value: 'VOICE',
    title: 'Bằng giọng nói',
    description: 'Trò chuyện với người phỏng vấn ảo, giải thích bằng lời và có phụ đề.',
    icon: Mic,
  },
] as const;

const selectClass =
  'h-10 w-full appearance-none rounded-lg border border-input bg-background px-3 pr-9 text-sm transition-colors outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50';

interface Props { busy: boolean; profileId?: string | null; onStart: (config: InterviewStartConfig) => void }

export function EvidenceSetup({ busy, profileId, onStart }: Props) {
  const [query] = useState(() => new URLSearchParams(typeof window === 'undefined' ? '' : window.location.search));
  const taskId = Number(query.get('task')), checklistItemId = Number(query.get('item'));
  const recheck = taskId > 0 && checklistItemId > 0;
  const [config, setConfig] = useState<InterviewStartConfig>(() => recheck ? {
    ...defaultConfig, max_questions: 3, max_questions_per_objective: 3, duration_seconds: 300,
    interaction_mode: query.get('channel') === 'VOICE' ? 'VOICE' : 'TEXT', recheck: { taskId, checklistItemId },
  } : { ...defaultConfig, include_behavioral_in_mixed: true });
  const loadPreview = useCallback((signal: AbortSignal) => recheck && profileId
    ? studyPlans.recheckPreview(profileId, taskId, checklistItemId, signal) : Promise.resolve(null),
    [profileId, recheck, taskId, checklistItemId]);
  const previewRequest = usePracticeRequest(loadPreview);
  const preview = previewRequest.state.status === 'ready' ? previewRequest.state.data : null;
  const checklistHref = recheck && profileId ? recheckChecklistHref(profileId, { taskId, checklistItemId }) : null;
  const [limits, setLimits] = useState<InterviewLimits>();
  const [ready, setReady] = useState(false);
  const [availableSkills, setAvailableSkills] = useState<FocusableSkill[]>([]);
  const maxQuestions = limits?.maxQuestions ?? 40;
  const maxMinutes = Math.floor((limits?.durationSeconds ?? 7200) / 60);
  const invalidLimits = config.max_questions < 1 || config.max_questions > maxQuestions
    || config.duration_seconds < 60 || config.duration_seconds > maxMinutes * 60;

  useEffect(() => {
    if (recheck || !profileId) return;
    const ac = new AbortController();
    void applicationProfiles.get(profileId, ac.signal)
      .then(profile => {
        if (ac.signal.aborted || !Array.isArray(profile?.skills)) return;
        const mapped = profile.skills
          .filter(s => typeof s?.jd_skill_id === 'string' && s.jd_skill_id.trim())
          .map(s => ({
            id: s.jd_skill_id.trim(),
            label: skillLabel(s.jd_skill_id, s.jd_skill_name ?? null, s.jd_evidence_spans ?? []),
            isCore: (s.importance_weight ?? 0) >= 0.7,
            priority: s.priority ?? 0,
            importance: s.importance_weight ?? 0,
          }))
          .sort((a, b) => Number(b.isCore) - Number(a.isCore) || b.priority - a.priority || b.importance - a.importance);
        const deduped: FocusableSkill[] = [];
        const seen = new Set<string>();
        for (const item of mapped) {
          if (seen.has(item.id)) continue;
          seen.add(item.id);
          deduped.push({ id: item.id, label: item.label, isCore: item.isCore });
        }
        setAvailableSkills(deduped);
      })
      .catch(() => {});
    return () => ac.abort();
  }, [profileId, recheck]);

  const applyPreset = (preset: InterviewPreset) => {
    const minutes = Math.max(1, Math.min(preset.minutes, maxMinutes));
    const questions = Math.max(1, Math.min(preset.questions, maxQuestions));
    setConfig(previous => ({
      ...previous,
      focused_question_mode: preset.focused_question_mode,
      duration_seconds: minutes * 60,
      max_questions: questions,
      include_behavioral_in_mixed: preset.focused_question_mode === null ? preset.include_behavioral_in_mixed : false,
    }));
  };

  const selectedFocusSkills = config.focus_skill_ids ?? [];
  const toggleFocusSkill = (skillId: string) => {
    setConfig(previous => {
      const current = previous.focus_skill_ids ?? [];
      const next = current.includes(skillId)
        ? current.filter(id => id !== skillId)
        : [...current, skillId];
      if (!next.length) {
        const updated = { ...previous };
        delete updated.focus_skill_ids;
        return updated;
      }
      return { ...previous, focus_skill_ids: next };
    });
  };
  const clearFocusSkills = () => {
    setConfig(previous => {
      const updated = { ...previous };
      delete updated.focus_skill_ids;
      return updated;
    });
  };

  useEffect(() => {
    const request = new AbortController();
    void evidenceInterview.limits(request.signal).then((current) => {
      if (request.signal.aborted) return;
      setLimits(current);
      setConfig((previous) => ({
        ...previous,
        interaction_mode: current.voiceEnabled ? previous.interaction_mode : 'TEXT',
        max_questions: Math.min(previous.max_questions, current.maxQuestions),
        duration_seconds: Math.min(previous.duration_seconds, Math.floor(current.durationSeconds / 60) * 60),
        max_questions_per_objective: Math.min(previous.max_questions_per_objective ?? 8, current.maxQuestionsPerObjective),
      }));
    }).catch(() => {}).finally(() => {
      if (!request.signal.aborted) setReady(true);
    });
    return () => request.abort();
  }, []);

  return (
    <section aria-busy={busy} className="space-y-6 rounded-2xl border bg-card p-6 shadow-xs sm:p-8">
      <header className="space-y-1.5 border-b pb-5">
        <h1 className="text-2xl font-semibold tracking-tight">{recheck ? 'Kiểm chứng lại tiêu chí' : 'Chuẩn bị phỏng vấn'}</h1>
        {recheck ? <p className="text-sm text-muted-foreground">Tối đa {config.max_questions} câu trong {Math.floor(config.duration_seconds / 60)} phút.</p>
          : <p className="max-w-2xl text-sm leading-6 text-muted-foreground">Câu hỏi được chọn theo JD và kỹ năng cần kiểm chứng. AI sẽ hỏi tiếp khi cần làm rõ trong thời lượng và số câu bạn chọn.</p>}
      </header>

      {recheck && (preview ? (
        <div className="space-y-3">
          <section className="rounded-lg border bg-muted/25 p-3">
            <h2 className="text-xs font-semibold text-muted-foreground">Tiêu chí cần đạt</h2>
            <p className="mt-1 text-sm font-semibold">{preview.description}</p>
            {preview.goal?.trim() && <p className="mt-1 whitespace-pre-line text-sm text-muted-foreground">{preview.goal}</p>}
          </section>
          <RecheckAttemptEvidence attempt={preview.before} label="Trước khi ôn" empty="Chưa có câu trả lời cho tiêu chí này." />
        </div>
      ) : previewRequest.state.status === 'error' || !profileId ? (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm text-destructive">
          Không thể tải tiêu chí kiểm chứng.
          {profileId && <Button type="button" size="sm" variant="outline" onClick={previewRequest.retry}>Thử lại</Button>}
        </div>
      ) : <p role="status" className="text-sm text-muted-foreground">Đang tải tiêu chí kiểm chứng…</p>)}

      <fieldset disabled={busy} className="space-y-3">
        <legend className="text-sm font-semibold text-foreground">{recheck ? 'Hình thức kiểm chứng' : 'Hình thức phỏng vấn'}</legend>
        <div className="grid gap-3 sm:grid-cols-2">
          {interactionOptions.map(({ value, title, description, icon: Icon }) => {
            if (value === 'VOICE' && (recheck ? !limits?.voiceEnabled : limits?.voiceEnabled === false)) return null;
            const selected = config.interaction_mode === value;
            return (
              <label
                key={value}
                className={`flex cursor-pointer items-start gap-3.5 rounded-xl border p-4 transition-colors ${
                  selected
                    ? 'border-brand-orange bg-brand-orange/5 ring-1 ring-brand-orange/20'
                    : 'bg-background hover:border-foreground/20 hover:bg-muted/30'
                }`}
              >
                <input
                  className="mt-1 size-4 shrink-0 accent-brand-orange"
                  type="radio"
                  name="interaction-mode"
                  value={value}
                  checked={selected}
                  onChange={() => setConfig({ ...config, interaction_mode: value })}
                />
                <span className="min-w-0 space-y-1.5">
                  <span className="flex items-center gap-2 text-sm font-semibold text-foreground">
                    <Icon size={17} aria-hidden="true" className={selected ? 'text-brand-orange' : 'text-muted-foreground'} />
                    {title}
                  </span>
                  <span className="block text-sm leading-5 text-muted-foreground">{description}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      {!recheck && (
        <fieldset disabled={busy} className="space-y-3">
          <legend className="text-sm font-semibold text-foreground">Mục tiêu phiên</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            {([
              {
                value: 'ASSESSMENT' as SessionPurpose,
                title: 'Đánh giá chuẩn năng lực',
                description: 'Nghiêm ngặt theo rubric JD, cập nhật hồ sơ năng lực và lộ trình ôn tập.',
                icon: ShieldCheck,
              },
              {
                value: 'PRACTICE' as SessionPurpose,
                title: 'Luyện tập có hướng dẫn',
                description: 'Được hỏi làm rõ mọi dạng câu, xin gợi ý nhỏ và ôn tổng duyệt không ảnh hưởng điểm chuẩn.',
                icon: Compass,
              },
            ]).map(({ value, title, description, icon: Icon }) => {
              const selected = (config.session_purpose ?? 'ASSESSMENT') === value;
              return (
                <label
                  key={value}
                  className={`flex cursor-pointer items-start gap-3.5 rounded-xl border p-4 transition-colors ${
                    selected
                      ? 'border-brand-green bg-brand-green/5 ring-1 ring-brand-green/20'
                      : 'bg-background hover:border-foreground/20 hover:bg-muted/30'
                  }`}
                >
                  <input
                    className="mt-1 size-4 shrink-0 accent-brand-green"
                    type="radio"
                    name="session-purpose"
                    value={value}
                    checked={selected}
                    onChange={() => {
                      if (value === 'ASSESSMENT') {
                        const next = { ...config };
                        delete next.session_purpose;
                        delete next.include_mastered_skills;
                        setConfig(next);
                      } else {
                        setConfig({ ...config, session_purpose: 'PRACTICE' });
                      }
                    }}
                  />
                  <span className="min-w-0 space-y-1">
                    <span className="flex items-center gap-2 text-sm font-semibold text-foreground">
                      <Icon size={17} aria-hidden="true" className={selected ? 'text-brand-green' : 'text-muted-foreground'} />
                      {title}
                    </span>
                    <span className="block text-xs leading-5 text-muted-foreground">{description}</span>
                  </span>
                </label>
              );
            })}
          </div>
          {config.session_purpose === 'PRACTICE' && (
            <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border bg-muted/20 px-3.5 py-2.5 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-brand-green"
                checked={Boolean(config.include_mastered_skills)}
                onChange={e => setConfig({ ...config, include_mastered_skills: e.target.checked })}
              />
              <span>Bao gồm cả các kỹ năng đã từng đạt ở lượt trước (ôn tổng duyệt)</span>
            </label>
          )}
        </fieldset>
      )}

      {!recheck && <div className="space-y-4 rounded-xl border bg-muted/25 p-4 sm:p-5">
        <div className="space-y-2">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
            <SlidersHorizontal size={13} aria-hidden="true" />
            Chọn nhanh mẫu vòng phỏng vấn
          </p>
          <div className="flex flex-wrap gap-2">
            {INTERVIEW_PRESETS.map(preset => {
              const clampedMinutes = Math.max(1, Math.min(preset.minutes, maxMinutes));
              const clampedQuestions = Math.max(1, Math.min(preset.questions, maxQuestions));
              const active = config.focused_question_mode === preset.focused_question_mode
                && config.duration_seconds === clampedMinutes * 60
                && config.max_questions === clampedQuestions;
              return (
                <button
                  key={preset.id}
                  type="button"
                  disabled={busy}
                  aria-pressed={active}
                  onClick={() => applyPreset(preset)}
                  className={`cursor-pointer rounded-lg border px-2.5 py-1.5 text-left text-xs transition-colors disabled:pointer-events-none disabled:opacity-50 ${
                    active
                      ? 'border-brand-orange bg-brand-orange/10 text-foreground ring-1 ring-brand-orange/25'
                      : 'border-border/80 bg-background text-foreground hover:border-foreground/25 hover:bg-muted/40'
                  }`}
                >
                  <span className="block font-semibold">{preset.label}</span>
                  <span className="block text-[11px] text-muted-foreground">
                    {preset.focused_question_mode ? modeLabels[preset.focused_question_mode] : 'Tổng hợp'} · {clampedMinutes}p · {clampedQuestions} câu
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-12">
          <label className="grid gap-1.5 sm:col-span-6">
            <span className="text-sm font-medium text-foreground">Dạng phỏng vấn</span>
            <span className="relative">
              <select
                className={selectClass}
                disabled={busy}
                value={config.focused_question_mode ?? 'MIXED'}
                onChange={e => {
                  const nextFocus = e.target.value === 'MIXED' ? null : e.target.value as QuestionMode;
                  setConfig({
                    ...config,
                    focused_question_mode: nextFocus,
                    include_behavioral_in_mixed: nextFocus === null ? (config.include_behavioral_in_mixed ?? true) : false,
                  });
                }}
              >
                <option value="MIXED">Tổng hợp</option>
                {questionModes.map(mode => <option key={mode} value={mode}>{modeLabels[mode]}</option>)}
              </select>
              <ChevronDown size={16} aria-hidden="true" className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-muted-foreground" />
            </span>
          </label>

          <label className="grid gap-1.5 sm:col-span-3">
            <span className="text-sm font-medium text-foreground">Thời lượng (phút)</span>
            <Input
              aria-label="Thời lượng"
              className="h-10 bg-background px-3 tabular-nums"
              type="number"
              min={1}
              max={maxMinutes}
              disabled={busy}
              value={config.duration_seconds / 60}
              onChange={e => setConfig({ ...config, duration_seconds: Number(e.target.value) * 60 })}
            />
          </label>

          <label className="grid gap-1.5 sm:col-span-3">
            <span className="text-sm font-medium text-foreground">Tối đa số câu hỏi</span>
            <Input
              aria-label="Số câu hỏi"
              className="h-10 bg-background px-3 tabular-nums"
              type="number"
              min={1}
              max={maxQuestions}
              disabled={busy}
              value={config.max_questions}
              onChange={e => setConfig({ ...config, max_questions: Number(e.target.value) })}
            />
          </label>
        </div>

        {config.focused_question_mode === null && config.max_questions >= 4 && (
          <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border bg-background px-3 py-2 text-xs text-foreground">
            <input
              type="checkbox"
              className="size-4 accent-brand-orange"
              disabled={busy}
              checked={Boolean(config.include_behavioral_in_mixed)}
              onChange={e => setConfig({ ...config, include_behavioral_in_mixed: e.target.checked })}
            />
            <span>Kèm 1 câu tình huống &amp; hành vi (STAR) ngay cả khi JD thuần kỹ thuật</span>
          </label>
        )}

        {(config.focused_question_mode === 'CODING' || config.focused_question_mode === 'DESIGN')
          && config.max_questions > 0
          && (config.duration_seconds / config.max_questions) < 120 && (
          <p className="text-xs text-amber-700 dark:text-amber-300">
            Gợi ý: với dạng {modeLabels[config.focused_question_mode]}, nên dành ít nhất 2–3 phút mỗi câu để đủ thời gian suy nghĩ, viết code hoặc phân tích đánh đổi.
          </p>
        )}

        {availableSkills.length > 1 && config.focused_question_mode !== 'BEHAVIORAL' && (
          <div className="space-y-2 border-t border-border/60 pt-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-foreground">
                Kỹ năng muốn tập trung <span className="text-muted-foreground">(tuỳ chọn · mặc định theo ưu tiên JD)</span>
              </span>
              {selectedFocusSkills.length > 0 && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={clearFocusSkills}
                  className="cursor-pointer text-xs font-medium text-brand-orange underline-offset-4 hover:underline disabled:opacity-50"
                >
                  Đặt lại tất cả ({selectedFocusSkills.length})
                </button>
              )}
            </div>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Chọn kỹ năng muốn tập trung">
              {availableSkills.slice(0, 14).map(skillItem => {
                const active = selectedFocusSkills.includes(skillItem.id);
                return (
                  <button
                    key={skillItem.id}
                    type="button"
                    disabled={busy}
                    aria-pressed={active}
                    onClick={() => toggleFocusSkill(skillItem.id)}
                    className={`inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors disabled:pointer-events-none disabled:opacity-50 ${
                      active
                        ? 'border-brand-green bg-brand-green/10 text-brand-green'
                        : 'border-border/80 bg-background text-muted-foreground hover:border-foreground/25 hover:text-foreground'
                    }`}
                  >
                    <span>{skillItem.label}</span>
                    {skillItem.isCore && (
                      <span className="rounded bg-orange-500/15 px-1 py-0.2 text-[10px] font-bold text-orange-800 dark:text-orange-300">
                        Core
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>}

      <footer className="flex flex-wrap items-center justify-between gap-4 border-t pt-5">
        {checklistHref ? <Link href={checklistHref} className={buttonVariants({ variant: 'outline' })}>Về checklist</Link>
        : <p role={busy ? 'status' : undefined} className="flex items-center gap-2 text-sm text-muted-foreground">
          <Clock3 size={15} aria-hidden="true" className="shrink-0" />
          Lần phỏng vấn đầu tiên có thể mất vài phút để chuẩn bị câu hỏi.
        </p>}
        <Button size="lg" className="w-full px-5 sm:w-auto" disabled={busy || !ready || invalidLimits || (recheck && !preview?.description)} onClick={() => onStart(recheck && !limits?.voiceEnabled
          ? { ...config, interaction_mode: 'TEXT' } : config)}>
          {busy ? <LoaderCircle aria-hidden="true" className="animate-spin" /> : <Play aria-hidden="true" />}
          {busy ? 'Đang chuẩn bị mục tiêu và câu hỏi…' : recheck ? 'Bắt đầu kiểm chứng' : 'Bắt đầu phỏng vấn'}
        </Button>
      </footer>
    </section>
  );
}
