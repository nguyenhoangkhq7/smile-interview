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
      && Boolean(current.include_behavioral_in_mixed) === Boolean(target.include_behavioral_in_mixed)
      && Boolean(current.include_mastered_skills) === Boolean(target.include_mastered_skills)));
}

export function PublishedRoundPicker({ config, limits, busy, apply, applyDefault }: Props) {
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

  return <div className="space-y-2">
    <p className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
      <SlidersHorizontal size={13} aria-hidden="true" />Chọn nhanh mẫu vòng phỏng vấn
    </p>
    {failed && <p className="text-xs text-muted-foreground">Chưa tải được mẫu dùng chung — đang dùng mẫu mặc định. <button type="button" className="underline"
      onClick={() => { setFailed(false); setAttempt(n => n + 1); }}>Thử lại</button></p>}
    <div className="flex flex-wrap gap-2">
      {INTERVIEW_PRESETS.map(preset => {
        const published = rows?.find(row => row.preset === preset.id);
        const target = published?.config ?? defaultRound(preset, limits);
        const issue = published && limits ? roundError(target, limits) : '';
        const active = matches(config, target, !!published);
        const waitingForRemote = !rows && !failed;
        return <button key={preset.id} type="button" aria-pressed={active}
          disabled={busy || waitingForRemote || !!issue || (!!published && !limits)}
          onClick={() => published ? apply(target) : applyDefault(preset)}
          className={cn('rounded-lg border px-2.5 py-1.5 text-left text-xs transition-colors disabled:opacity-50',
            active ? 'border-primary bg-primary/10' : 'bg-background hover:bg-muted/40')}>
          <span className="block font-semibold">{preset.label}</span>
          <span className="block text-xs text-muted-foreground">
            {target.focused_question_mode ? modeLabels[target.focused_question_mode] : 'Tổng hợp'} · {target.duration_seconds / 60} phút · {target.max_questions} câu
          </span>
          {issue && <span className="block text-destructive">{issue}</span>}
        </button>;
      })}
      {customRows.map(published => {
        const target = published.config;
        const issue = limits ? roundError(target, limits) : '';
        const active = matches(config, target, true);
        return <button key={published.preset} type="button" aria-pressed={active}
          disabled={busy || !!issue || !limits}
          onClick={() => apply(target)}
          className={cn('rounded-lg border px-2.5 py-1.5 text-left text-xs transition-colors disabled:opacity-50',
            active ? 'border-primary bg-primary/10' : 'bg-background hover:bg-muted/40')}>
          <span className="flex items-center gap-1.5 font-semibold">
            <span>{published.label || published.preset}</span>
            <span className="rounded bg-primary/15 px-1 py-0.5 text-[10px] font-medium text-primary">Tùy chỉnh</span>
          </span>
          <span className="block text-xs text-muted-foreground">
            {target.focused_question_mode ? modeLabels[target.focused_question_mode] : 'Tổng hợp'} · {target.duration_seconds / 60} phút · {target.max_questions} câu
          </span>
          {issue && <span className="block text-destructive">{issue}</span>}
        </button>;
      })}
    </div>
  </div>;
}
