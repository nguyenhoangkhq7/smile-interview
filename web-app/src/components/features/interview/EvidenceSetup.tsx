'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { ChevronDown, Clock3, Compass, Info, LoaderCircle, MessageSquareText, Mic, Play, ShieldCheck } from 'lucide-react';
import { Button, buttonVariants } from '@/components/ui/button';
import { BrandLoading } from '@/components/common/BrandLoading';
import { studyPlans } from '@/services/studyPlans';
import { applicationProfiles, type ApplicationProfile } from '@/services/applicationProfiles';
import { Input } from '@/components/ui/input';
import { skillLabel } from '@/components/features/applications/applicationUi';
import { InterviewLimits, InterviewStartConfig, QuestionMode, SessionPurpose, defaultConfig, evidenceInterview, questionModes } from '@/services/evidenceInterview';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { useInterviewCompetency } from '@/hooks/useInterviewCompetency';
import { recheckChecklistHref, type RecheckRef } from '@/lib/studyRecheck';
import { RecheckAttemptEvidence } from './RecheckAttemptEvidence';

import { modeAvailability, modeLabels, type InterviewPreset } from '@/lib/interviewPresets';
import { MIN_INTERVIEW_MINUTES, MIN_INTERVIEW_QUESTIONS } from '@/services/interviewPresetsApi';
import { PublishedRoundPicker } from './PublishedRoundPicker';
export { modeLabels } from '@/lib/interviewPresets';

interface FocusableSkill {
  id: string;
  label: string;
  isCore: boolean;
}

function focusableSkills(profile: ApplicationProfile) {
  const mapped = profile.skills
    .filter(s => typeof s?.jd_skill_id === 'string' && s.jd_skill_id.trim())
    .map(s => ({
      id: s.jd_skill_id.trim(),
      label: skillLabel(s.jd_skill_id, s.jd_skill_name ?? null, s.jd_evidence_spans ?? []),
      isCore: (s.importance_weight ?? 0) >= 0.7,
      importance: s.importance_weight ?? 0,
    }))
    .sort((a, b) => b.importance - a.importance || a.id.localeCompare(b.id));
  const deduped: FocusableSkill[] = [];
  const seen = new Set<string>();
  for (const item of mapped) {
    if (seen.has(item.id)) continue;
    seen.add(item.id);
    deduped.push({ id: item.id, label: item.label, isCore: item.isCore });
  }
  return deduped;
}

const UNMET_CRITERION_STATUSES = new Set([
  'DEMONSTRATED_BELOW_TARGET',
  'NOT_DEMONSTRATED',
  'NEEDS_VERIFICATION',
]);
const UNASSESSED_CRITERION_STATUSES = new Set([
  'NOT_ASSESSED',
  'INSUFFICIENT_EVIDENCE',
]);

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

interface Props {
  busy: boolean;
  profileId?: string | null;
  target?: RecheckRef;
  unavailableRound?: InterviewStartConfig;
  onStart: (config: InterviewStartConfig) => void;
}

export function EvidenceSetup({ busy, profileId, target, unavailableRound, onStart }: Props) {
  const [query] = useState(() => new URLSearchParams(typeof window === 'undefined' ? '' : window.location.search));
  const taskId = target?.taskId ?? Number(query.get('task'));
  const checklistItemId = target?.checklistItemId ?? Number(query.get('item'));
  const recheck = taskId > 0 && checklistItemId > 0;
  const [config, setConfig] = useState<InterviewStartConfig>(() => recheck ? {
    ...defaultConfig, max_questions: 3, max_questions_per_objective: 3, duration_seconds: 300,
    interaction_mode: query.get('channel') === 'VOICE' ? 'VOICE' : 'TEXT', recheck: { taskId, checklistItemId },
  } : { ...defaultConfig });
  const loadPreview = useCallback((signal: AbortSignal) => recheck && profileId
    ? studyPlans.recheckPreview(profileId, taskId, checklistItemId, signal) : Promise.resolve(null),
    [profileId, recheck, taskId, checklistItemId]);
  const previewRequest = usePracticeRequest(loadPreview);
  const preview = previewRequest.state.status === 'ready' ? previewRequest.state.data : null;
  const checklistHref = recheck && profileId ? recheckChecklistHref(profileId, { taskId, checklistItemId }) : null;
  const [limits, setLimits] = useState<InterviewLimits>();
  const [ready, setReady] = useState(false);
  const loadSkills = useCallback(async (signal: AbortSignal) => !recheck && profileId
    ? focusableSkills(await applicationProfiles.get(profileId, signal)) : [], [profileId, recheck]);
  const skillsRequest = usePracticeRequest(loadSkills);
  const availableSkills = skillsRequest.state.status === 'ready' ? skillsRequest.state.data : [];
  const { state: competencyState, retry: retryCompetency } = useInterviewCompetency(recheck ? null : profileId);
  const competency = competencyState.status === 'ready' ? competencyState.data : null;
  const [includeUnmetChoice, setIncludeUnmetChoice] = useState<boolean | null>(null);
  const maxQuestions = limits?.maxQuestions ?? 40;
  const maxMinutes = Math.floor((limits?.durationSeconds ?? 7200) / 60);
  const minQuestions = recheck ? 1 : Math.min(MIN_INTERVIEW_QUESTIONS, maxQuestions);
  const minMinutes = recheck ? 1 : Math.min(MIN_INTERVIEW_MINUTES, maxMinutes);
  const durationMinutes = config.duration_seconds / 60;
  const invalidDuration = !Number.isInteger(durationMinutes) || durationMinutes < minMinutes || durationMinutes > maxMinutes;
  const invalidQuestions = !Number.isInteger(config.max_questions) || config.max_questions < minQuestions || config.max_questions > maxQuestions;
  const invalidLimits = invalidDuration || invalidQuestions;

  const selectedFocusSkills = config.focus_skill_ids ?? [];
  const { matchesSkill, unavailableReason } = modeAvailability(competency, selectedFocusSkills, unavailableRound);
  const visibleSkills = availableSkills.filter(skill => matchesSkill(config.focused_question_mode, skill.id));
  const modeIssue = unavailableReason(config.focused_question_mode);
  const applyRound = (changes: Partial<InterviewStartConfig>) => {
    setConfig(previous => {
      const next = { ...previous, ...changes, include_behavioral_in_mixed: false };
      const retained = previous.focus_skill_ids?.filter(id => matchesSkill(next.focused_question_mode, id));
      if (retained?.length) next.focus_skill_ids = retained;
      else delete next.focus_skill_ids;
      return next;
    });
  };
  const selectMode = (mode: QuestionMode | null) => applyRound({ focused_question_mode: mode });
  const applyPreset = (preset: InterviewPreset) => applyRound({
    interaction_mode: 'TEXT',
    session_purpose: 'ASSESSMENT',
    focused_question_mode: preset.focused_question_mode,
    duration_seconds: Math.max(minMinutes, Math.min(preset.minutes, maxMinutes)) * 60,
    max_questions: Math.max(minQuestions, Math.min(preset.questions, maxQuestions)),
    max_questions_per_objective: undefined,
    include_mastered_skills: false,
  });
  const { unmetCriteriaCount, unassessedCriteriaCount } = (() => {
    if (!competency || competency.completedAttempts <= 0) {
      return { unmetCriteriaCount: 0, unassessedCriteriaCount: 0 };
    }
    const focusSet = selectedFocusSkills.length > 0 ? new Set(selectedFocusSkills) : null;
    let unmet = 0;
    let unassessed = 0;
    for (const skill of competency.skills) {
      if (focusSet && !focusSet.has(skill.skillId)) continue;
      for (const objective of skill.objectives) {
        for (const criterion of objective.criteria) {
          if (!criterion.essential) continue;
          if (config.focused_question_mode && criterion.questionModes
            && !criterion.questionModes.includes(config.focused_question_mode)) continue;
          if (UNMET_CRITERION_STATUSES.has(criterion.assessment)) unmet++;
          else if (UNASSESSED_CRITERION_STATUSES.has(criterion.assessment)) unassessed++;
        }
      }
    }
    return { unmetCriteriaCount: unmet, unassessedCriteriaCount: unassessed };
  })();
  const showUnmetToggle = !recheck
    && (config.session_purpose ?? 'ASSESSMENT') === 'ASSESSMENT'
    && config.focused_question_mode !== 'BEHAVIORAL'
    && unmetCriteriaCount > 0;
  const mustIncludeUnmet = showUnmetToggle && unassessedCriteriaCount === 0;
  const includeUnmetChecked = mustIncludeUnmet ? true : (includeUnmetChoice ?? false);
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

  if (profileId && !recheck && competencyState.status !== 'ready') {
    if (competencyState.status === 'loading') {
      return <BrandLoading className="min-h-[55vh]" label="Đang tải nội dung phỏng vấn…" />;
    }
    if (competencyState.status === 'waiting') {
      return <BrandLoading className="min-h-[55vh]" label="Đang chuẩn bị nội dung phỏng vấn…"
        description="Hệ thống đang xác định các dạng câu hỏi và kỹ năng phù hợp với hồ sơ. Màn hình chọn mẫu sẽ tự mở khi sẵn sàng." />;
    }
    return (
      <section className="space-y-4 rounded-2xl border bg-card p-8 text-center">
        <h1 className="text-lg font-semibold" role="status">
          {competencyState.status === 'timeout' ? 'Nội dung phỏng vấn chưa sẵn sàng' : 'Chưa tải được nội dung phỏng vấn'}
        </h1>
        <p className="text-sm text-muted-foreground">Lượt phỏng vấn chưa bắt đầu. Bạn có thể thử lại hoặc quay về hồ sơ.</p>
        <div className="flex flex-wrap justify-center gap-3">
          <Link href={`/applications/${profileId}`} className={buttonVariants({ variant: 'outline' })}>Về hồ sơ</Link>
          <Button type="button" onClick={retryCompetency}>Thử lại</Button>
        </div>
      </section>
    );
  }

  return (
    <section aria-busy={busy} className="space-y-6 rounded-2xl border bg-card p-6 shadow-card-nested sm:p-8">
      <header className="space-y-1.5 border-b pb-5">
        <h1 className="text-2xl font-semibold tracking-tight">{recheck ? 'Kiểm chứng lại tiêu chí' : 'Chuẩn bị phỏng vấn'}</h1>
        {recheck ? <p className="text-sm text-muted-foreground">Tối đa {config.max_questions} câu trong {Math.floor(config.duration_seconds / 60)} phút.</p>
          : <p className="max-w-2xl text-sm leading-6 text-muted-foreground">Câu hỏi được chọn theo JD và kỹ năng cần kiểm chứng. AI sẽ hỏi tiếp khi cần làm rõ trong thời lượng và số câu bạn chọn.</p>}
      </header>

      {recheck && (preview ? (
        <div className="space-y-3">
          <section className="rounded-lg border bg-muted/25 p-3">
            <h2 className="text-xs font-semibold text-muted-foreground">Tiêu chí cần đạt</h2>
            <p className="mt-1 whitespace-pre-line text-sm font-semibold">{preview.goal}</p>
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
          {showUnmetToggle && (
            <label className={`flex items-start gap-2.5 rounded-lg border bg-muted/20 px-3.5 py-2.5 text-sm ${mustIncludeUnmet ? 'cursor-default' : 'cursor-pointer'}`}>
              <input
                type="checkbox"
                className="mt-0.5 size-4 shrink-0 accent-brand-green"
                disabled={busy || mustIncludeUnmet}
                checked={includeUnmetChecked}
                onChange={e => setIncludeUnmetChoice(e.target.checked)}
              />
              <span className="space-y-0.5">
                <span className="block font-medium text-foreground">
                  Hỏi lại cả {unmetCriteriaCount} tiêu chí chưa đạt
                </span>
                <span className="block text-xs text-muted-foreground">
                  {mustIncludeUnmet
                    ? 'Các tiêu chí còn lại trong phạm vi đã chọn đều là tiêu chí chưa đạt nên sẽ tự động được hỏi lại.'
                    : 'Bỏ chọn để tập trung phỏng vấn các tiêu chí chưa được đánh giá trước.'}
                </span>
              </span>
            </label>
          )}
        </fieldset>
      )}

      {!recheck && <div className="space-y-4 rounded-xl border bg-muted/25 p-4 sm:p-5">
        <PublishedRoundPicker config={config} limits={limits} busy={busy || !ready}
          unavailableReason={unavailableReason}
          apply={applyRound}
          applyDefault={applyPreset} />

        <div className="grid gap-4 sm:grid-cols-12">
          <label className="grid gap-1.5 sm:col-span-6">
            <span className="text-sm font-medium text-foreground">Dạng phỏng vấn</span>
            <span className="relative">
              <select
                className={selectClass}
                disabled={busy}
                value={config.focused_question_mode ?? 'MIXED'}
                onChange={e => selectMode(e.target.value === 'MIXED' ? null : e.target.value as QuestionMode)}
              >
                <option value="MIXED">Tổng hợp</option>
                {questionModes.map(mode => {
                  const reason = unavailableReason(mode);
                  return <option key={mode} value={mode} disabled={!!reason}>
                    {modeLabels[mode]}{reason && mode !== config.focused_question_mode && ' · Chưa có câu hỏi'}
                  </option>;
                })}
              </select>
              <ChevronDown size={16} aria-hidden="true" className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-muted-foreground" />
            </span>
          </label>

          <label className="grid gap-1.5 sm:col-span-3">
            <span className="text-sm font-medium text-foreground">Thời lượng (phút)</span>
            <Input
              aria-label="Thời lượng"
              aria-invalid={invalidDuration || undefined}
              className="h-10 bg-background px-3 tabular-nums"
              type="number"
              min={minMinutes}
              max={maxMinutes}
              disabled={busy}
              value={durationMinutes || ''}
              onChange={e => setConfig({ ...config, duration_seconds: Number(e.target.value) * 60 })}
            />
          </label>

          <label className="grid gap-1.5 sm:col-span-3">
            <span className="text-sm font-medium text-foreground">Tối đa số câu hỏi</span>
            <Input
              aria-label="Số câu hỏi"
              aria-invalid={invalidQuestions || undefined}
              className="h-10 bg-background px-3 tabular-nums"
              type="number"
              min={minQuestions}
              max={maxQuestions}
              disabled={busy}
              value={config.max_questions || ''}
              onChange={e => setConfig({ ...config, max_questions: Number(e.target.value) })}
            />
          </label>
        </div>

        {invalidLimits && (
          <p role="alert" className="text-xs font-medium text-destructive">
            {invalidDuration && invalidQuestions
              ? `Thời lượng phải từ ${minMinutes} đến ${maxMinutes} phút và số câu hỏi phải từ ${minQuestions} đến ${maxQuestions} câu.`
              : invalidDuration
                ? `Thời lượng phải từ ${minMinutes} đến ${maxMinutes} phút.`
                : `Số câu hỏi phải từ ${minQuestions} đến ${maxQuestions} câu.`}
          </p>
        )}

        {!modeIssue && (config.focused_question_mode === 'CODING' || config.focused_question_mode === 'DESIGN')
          && config.max_questions > 0
          && (config.duration_seconds / config.max_questions) < 120 && (
          <p className="text-xs text-orange-soft-text">
            Gợi ý: với dạng {modeLabels[config.focused_question_mode]}, nên dành ít nhất 2–3 phút mỗi câu để đủ thời gian suy nghĩ, viết code hoặc phân tích đánh đổi.
          </p>
        )}

        {visibleSkills.length > 0 && (
          <div className="space-y-2 border-t border-border/60 pt-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-foreground">
                Kỹ năng muốn tập trung <span className="text-muted-foreground">
                  {config.focused_question_mode ? `(tuỳ chọn · chỉ hiện kỹ năng có câu hỏi dạng ${modeLabels[config.focused_question_mode]})`
                    : '(tuỳ chọn · chỉ hiện kỹ năng có câu hỏi trong hồ sơ)'}
                </span>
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
              {visibleSkills.map(skillItem => {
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
                      <span className="rounded bg-orange-soft px-1 py-0.2 text-[10px] font-bold text-orange-soft-text">
                        Core
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        )}
        {profileId && config.focused_question_mode !== 'BEHAVIORAL' && skillsRequest.state.status === 'error' && (
          <p role="status" className="border-t pt-3 text-xs text-muted-foreground">
            Chưa tải được danh sách kỹ năng.{' '}
            <button type="button" disabled={busy} className="underline" onClick={skillsRequest.retry}>Tải lại kỹ năng</button>
          </p>
        )}
      </div>}

      <footer className="flex flex-wrap items-center justify-between gap-4 border-t pt-5">
        {modeIssue && config.focused_question_mode ? (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span role="status" className="flex items-start gap-2">
              <Info size={16} aria-hidden="true" className="mt-0.5 shrink-0 text-muted-foreground" />
              <span>{modeLabels[config.focused_question_mode]} · {modeIssue}</span>
            </span>
            <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => selectMode(null)}>
              Chuyển sang Tổng hợp
            </Button>
          </div>
        ) : checklistHref ? <Link href={checklistHref} className={buttonVariants({ variant: 'outline' })}>Về checklist</Link>
        : <p role={busy ? 'status' : undefined} className="flex items-center gap-2 text-sm text-muted-foreground">
          <Clock3 size={15} aria-hidden="true" className="shrink-0" />
          Lần phỏng vấn đầu tiên có thể mất vài phút để chuẩn bị câu hỏi.
        </p>}
        <Button size="lg" className="w-full px-5 sm:w-auto" disabled={busy || !ready || !!modeIssue || invalidLimits || (recheck && !preview?.goal)} onClick={() => {
          if (recheck && !limits?.voiceEnabled) {
            onStart({ ...config, interaction_mode: 'TEXT' });
            return;
          }
          if (showUnmetToggle) {
            onStart({ ...config, include_unmet_criteria: includeUnmetChecked });
            return;
          }
          const next = { ...config };
          delete next.include_unmet_criteria;
          onStart(next);
        }}>
          {busy ? <LoaderCircle aria-hidden="true" className="animate-spin" /> : <Play aria-hidden="true" />}
          {busy ? 'Đang chuẩn bị mục tiêu và câu hỏi…' : recheck ? 'Bắt đầu kiểm chứng' : 'Bắt đầu phỏng vấn'}
        </Button>
      </footer>
    </section>
  );
}
