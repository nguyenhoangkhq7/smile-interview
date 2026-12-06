'use client';

import { useState } from 'react';
import { ChevronRight, Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { modeLabels } from '@/lib/interviewPresets';
import { useInterviewPresets } from '@/hooks/useInterviewPresets';
import { questionModes, type QuestionMode } from '@/services/evidenceInterview';

const fieldClass = 'flex flex-col gap-1.5 text-xs font-semibold text-text-secondary';
const selectClass = 'h-10 w-full rounded-lg border border-border-subtle bg-canvas px-3 text-sm font-normal text-text-primary disabled:opacity-60';

function NumberField({ label, value, max, change }: { label: string; value: number; max: number; change: (value: number) => void }) {
  return (
    <label className={fieldClass}>
      {label}
      <Input
        className={selectClass}
        type="number"
        min={1}
        max={max}
        step={1}
        value={value || ''}
        onChange={e => change(Number(e.target.value))}
      />
    </label>
  );
}

export default function InterviewPresetsSection({ refreshKey = 0 }: { refreshKey?: number }) {
  const state = useInterviewPresets(refreshKey);
  const { config, update, limits } = state;
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const confirmingDelete = confirmDeleteId === state.presetId && !state.creating && !!state.activeEntry?.custom;

  return (
    <section aria-labelledby="admin-presets-title" className="grid gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
      <div
        role="group"
        aria-label="Chọn mẫu vòng phỏng vấn"
        className="flex flex-col gap-1.5 rounded-2xl border border-border-subtle bg-surface p-4 shadow-card-nested"
      >
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!state.editable}
          onClick={() => {
            setConfirmDeleteId(null);
            state.startCreate();
          }}
          className="mb-2 w-full justify-center gap-1.5"
        >
          <Plus size={15} aria-hidden="true" />
          Tạo mẫu mới
        </Button>

        {state.entries.map(item => {
          const active = !state.creating && state.presetId === item.id;
          return (
            <button
              key={item.id}
              type="button"
              aria-pressed={active}
              disabled={state.busy}
              onClick={() => {
                setConfirmDeleteId(null);
                state.select(item.id);
              }}
              className={`flex items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-left text-sm transition-colors disabled:opacity-50 cursor-pointer ${
                active
                  ? 'bg-accent font-semibold text-accent-foreground'
                  : 'text-text-primary hover:bg-control-hover'
              }`}
            >
              <span className="min-w-0 truncate">
                {item.label}
                {item.custom && (
                  <span className="ml-1.5 inline-block rounded bg-emerald-soft px-1.5 py-0.5 text-[10px] font-semibold text-emerald-soft-text">
                    Tùy chỉnh
                  </span>
                )}
              </span>
              <ChevronRight size={15} aria-hidden="true" className="shrink-0 opacity-60" />
            </button>
          );
        })}
      </div>

      <div className="space-y-5 rounded-2xl border border-border-subtle bg-surface p-6 shadow-card-nested">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle pb-3">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="admin-presets-title" className="text-lg font-semibold text-text-primary">
              {state.creating ? 'Tạo mẫu phỏng vấn tùy chỉnh mới' : (state.activeEntry?.label ?? 'Thông số của mẫu')}
            </h2>
            {!state.creating && state.activeEntry?.custom && (
              <span className="rounded-full bg-status-info/10 px-2.5 py-0.5 text-xs font-semibold text-status-info">
                Tùy chỉnh
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {!state.creating && state.revision != null && (
              <span className="rounded-full bg-recessed px-2.5 py-0.5 text-xs font-medium text-text-secondary">
                Đã lưu v{state.revision}
              </span>
            )}
            {state.creating && (
              <Button type="button" variant="ghost" size="sm" onClick={state.cancelCreate} disabled={state.busy}>
                Hủy
              </Button>
            )}
          </div>
        </div>

        <p className="text-xs text-text-secondary">
          Các mẫu vòng được xuất bản tại đây sẽ hiển thị thành nút chọn nhanh trên màn hình tạo phiên phỏng vấn của ứng viên và tự động tuân thủ giới hạn hiện hành của mục Chính sách AI.
        </p>

        {limits && !state.loadError && <fieldset disabled={!state.editable} className="grid min-w-0 items-start gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {(state.creating || state.activeEntry?.custom) && (
            <label className={fieldClass + ' sm:col-span-full'}>
              <span>Tên mẫu phỏng vấn <span className="text-destructive">*</span></span>
              <Input
                className={selectClass}
                type="text"
                maxLength={120}
                placeholder="Ví dụ: Phỏng vấn Backend Java Senior, Phỏng vấn Data Engineer..."
                value={state.labelValue}
                onChange={e => state.updateLabel(e.target.value)}
              />
            </label>
          )}

          <label className={fieldClass}>
            Dạng câu hỏi
            <select
              className={selectClass}
              value={config.focused_question_mode ?? 'MIXED'}
              onChange={e => {
                const mode = e.target.value === 'MIXED' ? null : (e.target.value as QuestionMode);
                update({
                  ...config,
                  focused_question_mode: mode,
                  include_behavioral_in_mixed: mode === null && config.include_behavioral_in_mixed,
                });
              }}
            >
              <option value="MIXED">Tổng hợp</option>
              {questionModes.map(mode => (
                <option key={mode} value={mode}>{modeLabels[mode]}</option>
              ))}
            </select>
          </label>

          <label className={fieldClass}>
            Hình thức
            <select
              className={selectClass}
              value={config.interaction_mode}
              onChange={e => update({ ...config, interaction_mode: e.target.value === 'VOICE' ? 'VOICE' : 'TEXT' })}
            >
              <option value="TEXT">Văn bản</option>
              <option value="VOICE" disabled={!limits?.voiceEnabled}>Giọng nói</option>
            </select>
          </label>

          <label className={fieldClass}>
            Mục đích phiên
            <select
              className={selectClass}
              value={config.session_purpose ?? 'ASSESSMENT'}
              onChange={e =>
                update({
                  ...config,
                  session_purpose: e.target.value === 'PRACTICE' ? 'PRACTICE' : 'ASSESSMENT',
                  include_mastered_skills: false,
                })
              }
            >
              <option value="ASSESSMENT">Đánh giá năng lực</option>
              <option value="PRACTICE">Luyện tập có hướng dẫn</option>
            </select>
          </label>

          <NumberField
            label="Thời lượng (phút)"
            value={config.duration_seconds / 60}
            max={Math.floor(limits.durationSeconds / 60)}
            change={n => update({ ...config, duration_seconds: n * 60 })}
          />
          <NumberField
            label="Số câu tối đa"
            value={config.max_questions}
            max={limits.maxQuestions}
            change={n =>
              update({
                ...config,
                max_questions: n,
                include_behavioral_in_mixed: n >= 4 && config.include_behavioral_in_mixed,
              })
            }
          />
          <NumberField
            label="Số câu tối đa mỗi mục tiêu"
            value={config.max_questions_per_objective}
            max={Math.min(config.max_questions, limits.maxQuestionsPerObjective)}
            change={n => update({ ...config, max_questions_per_objective: n })}
          />

          {!config.focused_question_mode && config.max_questions >= 4 && (
            <label className="flex items-center gap-2 rounded-xl border border-border-subtle bg-canvas px-3.5 py-2.5 text-sm sm:col-span-full">
              <input
                type="checkbox"
                className="accent-primary"
                checked={!!config.include_behavioral_in_mixed}
                onChange={e => update({ ...config, include_behavioral_in_mixed: e.target.checked })}
              />
              Kèm câu hỏi hành vi (STAR) trong vòng tổng hợp
            </label>
          )}
          {config.session_purpose === 'PRACTICE' && (
            <label className="flex items-center gap-2 rounded-xl border border-border-subtle bg-canvas px-3.5 py-2.5 text-sm sm:col-span-full">
              <input
                type="checkbox"
                className="accent-primary"
                checked={!!config.include_mastered_skills}
                onChange={e => update({ ...config, include_mastered_skills: e.target.checked })}
              />
              Ôn lại cả kỹ năng đã đạt
            </label>
          )}
        </fieldset>}

        <div className="flex flex-wrap items-center gap-3 border-t border-border-subtle pt-4">
          {state.invalid ? (
            <p role="alert" className="text-sm font-medium text-destructive">{state.invalid}</p>
          ) : state.notice ? (
            <p
              role={state.notice.ok ? 'status' : 'alert'}
              className={state.notice.ok ? 'text-sm text-emerald-soft-text' : 'text-sm font-medium text-destructive'}
            >
              {state.notice.text}
            </p>
          ) : state.loadError ? (
            <p role="alert" className="text-sm font-medium text-destructive">Chưa tải được cấu hình mẫu vòng.</p>
          ) : !limits ? (
            <p role="status" className="text-sm text-muted-foreground">Đang tải giới hạn hệ thống…</p>
          ) : null}

          <div className="ml-auto flex flex-wrap items-center gap-2">
            {(state.loadError || state.notice?.conflict) && (
              <Button type="button" variant="outline" onClick={state.retry}>Tải lại</Button>
            )}
            {!state.creating && state.activeEntry?.custom && (
              confirmingDelete ? (
                <>
                  <Button
                    type="button"
                    variant="destructive"
                    size="sm"
                    disabled={!state.editable}
                    onClick={() => {
                      setConfirmDeleteId(null);
                      void state.removeCurrent();
                    }}
                  >
                    Xác nhận xóa
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={state.busy}
                    onClick={() => setConfirmDeleteId(null)}
                  >
                    Hủy
                  </Button>
                </>
              ) : (
                <Button
                  type="button"
                  variant="outline"
                  disabled={!state.editable}
                  onClick={() => setConfirmDeleteId(state.presetId)}
                  className="text-destructive hover:text-destructive"
                >
                  <Trash2 size={15} aria-hidden="true" />
                  Xóa mẫu
                </Button>
              )
            )}
            <Button
              type="button"
              onClick={state.save}
              disabled={!state.editable || !state.dirty || !!state.invalid}
            >
              {state.busy
                ? 'Đang lưu…'
                : state.creating
                  ? 'Tạo mẫu phỏng vấn'
                  : 'Lưu mẫu phỏng vấn'}
            </Button>
          </div>
        </div>
      </div>
    </section>
  );
}
