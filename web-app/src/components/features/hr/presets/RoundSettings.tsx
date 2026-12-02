'use client';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { INTERVIEW_PRESETS, modeLabels } from '@/lib/interviewPresets';
import { useHrRoundSettings } from '@/hooks/useHrRoundSettings';
import { questionModes, type QuestionMode } from '@/services/evidenceInterview';
import { ChevronRight } from 'lucide-react';
import styles from '../hr-workspace.module.css';

const field = styles.field;
const select = styles.control;

function NumberField({ label, value, max, change }: { label: string; value: number; max: number; change: (value: number) => void }) {
  return <label className={field}>{label}
    <Input className={select} type="number" min={1} max={max} step={1} value={value || ''} onChange={e => change(Number(e.target.value))} />
  </label>;
}

export function RoundSettings() {
  const state = useHrRoundSettings();
  const { config, update, limits } = state;
  const preset = INTERVIEW_PRESETS.find(item => item.id === state.presetId);
  return <section aria-labelledby="hr-round-title" className={styles.presetGrid}>
    <div role="group" aria-label="Chọn mẫu vòng phỏng vấn" className={styles.panel + ' ' + styles.presetRail}>
      {INTERVIEW_PRESETS.map(item => <button key={item.id} type="button" aria-pressed={state.presetId === item.id}
        disabled={state.busy} onClick={() => state.select(item.id)}
        className={styles.presetOption + ' justify-between disabled:opacity-50'}>
        {item.label}<ChevronRight size={15} aria-hidden="true" className="shrink-0" />
      </button>)}
    </div>
    <div className={styles.panel + ' space-y-4'}>
      <label className={field + ' ' + styles.presetSelect}>Mẫu vòng phỏng vấn
        <select className={select} disabled={state.busy} value={state.presetId} onChange={e => state.select(e.target.value)}>
          {INTERVIEW_PRESETS.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-3">
        <h2 id="hr-round-title" className={styles.sectionTitle}>{preset?.label ?? 'Thông số của mẫu'}</h2>
        {state.revision != null && <span className={styles.badge}>Đã lưu v{state.revision}</span>}
      </div>
      <fieldset disabled={!state.editable} className="grid min-w-0 items-start gap-3 sm:grid-cols-2 xl:grid-cols-3">
        <label className={field}>Dạng câu hỏi
          <select className={select} value={config.focused_question_mode ?? 'MIXED'} onChange={e => {
            const mode = e.target.value === 'MIXED' ? null : e.target.value as QuestionMode;
            update({ ...config, focused_question_mode: mode, include_behavioral_in_mixed: mode === null && config.include_behavioral_in_mixed });
          }}>
            <option value="MIXED">Tổng hợp</option>
            {questionModes.map(mode => <option key={mode} value={mode}>{modeLabels[mode]}</option>)}
          </select>
        </label>
        <label className={field}>Hình thức
          <select className={select} value={config.interaction_mode} onChange={e => update({ ...config, interaction_mode: e.target.value === 'VOICE' ? 'VOICE' : 'TEXT' })}>
            <option value="TEXT">Văn bản</option><option value="VOICE" disabled={!limits?.voiceEnabled}>Giọng nói</option>
          </select>
        </label>
        <label className={field}>Mục đích phiên
          <select className={select} value={config.session_purpose ?? 'ASSESSMENT'} onChange={e => update({ ...config,
            session_purpose: e.target.value === 'PRACTICE' ? 'PRACTICE' : 'ASSESSMENT', include_mastered_skills: false })}>
            <option value="ASSESSMENT">Đánh giá năng lực</option><option value="PRACTICE">Luyện tập có hướng dẫn</option>
          </select>
        </label>
        <NumberField label="Thời lượng (phút)" value={config.duration_seconds / 60} max={Math.floor((limits?.durationSeconds ?? 7200) / 60)}
          change={n => update({ ...config, duration_seconds: n * 60 })} />
        <NumberField label="Số câu tối đa" value={config.max_questions} max={limits?.maxQuestions ?? 40}
          change={n => update({ ...config, max_questions: n, include_behavioral_in_mixed: n >= 4 && config.include_behavioral_in_mixed })} />
        <NumberField label="Số câu tối đa mỗi mục tiêu" value={config.max_questions_per_objective} max={Math.min(config.max_questions, limits?.maxQuestionsPerObjective ?? 40)}
          change={n => update({ ...config, max_questions_per_objective: n })} />
        {!config.focused_question_mode && config.max_questions >= 4 && <label className={styles.inset + ' flex items-center gap-2 text-sm sm:col-span-full'}>
          <input type="checkbox" className="accent-primary" checked={!!config.include_behavioral_in_mixed} onChange={e => update({ ...config, include_behavioral_in_mixed: e.target.checked })} />
          Kèm câu hỏi hành vi (STAR) trong vòng tổng hợp
        </label>}
        {config.session_purpose === 'PRACTICE' && <label className={styles.inset + ' flex items-center gap-2 text-sm sm:col-span-full'}>
          <input type="checkbox" className="accent-primary" checked={!!config.include_mastered_skills} onChange={e => update({ ...config, include_mastered_skills: e.target.checked })} />
          Ôn lại cả kỹ năng đã đạt
        </label>}
      </fieldset>
      <div className={styles.actions}>
        <p aria-live="polite" className="text-sm text-muted-foreground">{state.invalid || state.notice ||
          (state.loadError ? 'Chưa tải được cấu hình.' : !limits ? 'Đang tải giới hạn hệ thống…' : '')}</p>
        {state.loadError && <Button variant="outline" onClick={state.retry}>Thử lại</Button>}
        <Button className="ml-auto" onClick={state.save} disabled={!state.editable || !state.dirty || !!state.invalid}>{state.busy ? 'Đang lưu…' : 'Lưu mẫu phỏng vấn'}</Button>
    </div>
    </div>
  </section>;
}
