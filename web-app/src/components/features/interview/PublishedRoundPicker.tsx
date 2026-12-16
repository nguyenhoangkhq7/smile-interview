import { useEffect, useState } from 'react';
import { SlidersHorizontal } from 'lucide-react';
import { INTERVIEW_PRESETS, modeLabels, type InterviewPreset } from '@/lib/interviewPresets';
import { defaultRound, interviewPresetsApi, roundError, type PublishedRound, type RoundConfig } from '@/services/interviewPresetsApi';
import type { InterviewLimits, InterviewStartConfig } from '@/services/evidenceInterview';
import { cn } from '@/lib/utils';

interface Props {
  config: InterviewStartConfig;
  limits?: InterviewLimits;
  busy: boolean;
  unavailableReason: (mode: RoundConfig['focused_question_mode']) => string;
  apply: (config: RoundConfig) => void;
  applyDefault: (preset: InterviewPreset) => void;
}

function matches(current: InterviewStartConfig, target: RoundConfig, published: boolean) {
  return current.focused_question_mode === target.focused_question_mode
    && current.duration_seconds === target.duration_seconds
    && current.max_questions === target.max_questions
    && (!published || (
      current.interaction_mode === target.interaction_mode
      && (current.session_purpose ?? 'ASSESSMENT') === (target.session_purpose ?? 'ASSESSMENT')
      && current.max_questions_per_objective === target.max_questions_per_objective
      && Boolean(current.include_mastered_skills) === Boolean(target.include_mastered_skills)));
}

export function PublishedRoundPicker({ config, limits, busy, unavailableReason, apply, applyDefault }: Props) {
  const [rows, setRows] = useState<PublishedRound[]>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    interviewPresetsApi.list(request.signal).then(data => {
      if (!request.signal.aborted) setRows(Array.isArray(data) ? data : []);
    }).catch(() => { if (!request.signal.aborted) setFailed(true); });
    return () => request.abort();
  }, [attempt]);

  const builtinIds = new Set(INTERVIEW_PRESETS.map(p => p.id));
  const customRows = (rows ?? []).filter(row => row.custom || !builtinIds.has(row.preset));
  const rounds = [
    ...INTERVIEW_PRESETS.map(preset => {
      const row = rows?.find(item => item.preset === preset.id);
      return {
        id: preset.id, label: preset.label, target: row?.config ?? defaultRound(preset, limits),
        published: !!row, custom: false, onSelect: () => row ? apply(row.config) : applyDefault(preset),
      };
    }),
    ...customRows.map(row => ({
      id: row.preset, label: row.label || row.preset, target: row.config,
      published: true, custom: true, onSelect: () => apply(row.config),
    })),
  ];

  return <div className="space-y-2">
    <p className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
      <SlidersHorizontal size={13} aria-hidden="true" />Chọn nhanh mẫu vòng phỏng vấn
    </p>
    {failed && <p className="text-xs text-muted-foreground">Chưa tải được mẫu dùng chung — đang dùng mẫu mặc định. <button type="button" className="underline"
      onClick={() => { setFailed(false); setAttempt(n => n + 1); }}>Thử lại</button></p>}
    <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
      {rounds.map(({ id, label, target, published, custom, onSelect }) => {
        const issue = published && limits ? roundError(target, limits) : '';
        const unavailable = unavailableReason(target.focused_question_mode);
        const active = !unavailable && matches(config, target, published);
        return <button key={id} type="button" aria-pressed={active}
          disabled={busy || (!rows && !failed) || !!issue || !!unavailable || (published && !limits)}
          onClick={onSelect}
          className={cn('rounded-lg border px-2.5 py-1.5 text-left text-xs transition-colors disabled:cursor-not-allowed',
            active ? 'border-primary bg-primary/10' : 'bg-background enabled:hover:bg-muted/40',
            unavailable ? 'border-dashed bg-muted/30 text-muted-foreground' : 'disabled:opacity-50')}>
          <span className="flex items-center gap-1.5 font-semibold">
            <span>{label}</span>
            {custom && <span className="rounded bg-primary/15 px-1 py-0.5 text-[10px] font-medium text-primary">Tùy chỉnh</span>}
          </span>
          <span className="block text-xs text-muted-foreground">
            {unavailable || `${target.focused_question_mode ? modeLabels[target.focused_question_mode] : 'Tổng hợp'} · ${target.duration_seconds / 60} phút · ${target.max_questions} câu`}
          </span>
          {!unavailable && issue && <span className="block text-destructive">{issue}</span>}
        </button>;
      })}
    </div>
  </div>;
}
