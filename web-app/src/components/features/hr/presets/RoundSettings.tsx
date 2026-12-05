'use client';

import { useState } from 'react';
import { ChevronRight, Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { modeLabels } from '@/lib/interviewPresets';
import { useHrRoundSettings } from '@/hooks/useHrRoundSettings';
import { questionModes, type QuestionMode } from '@/services/evidenceInterview';
import styles from '../hr-workspace.module.css';

const field = styles.field;
const select = styles.control;

function NumberField({ label, value, max, change }: { label: string; value: number; max: number; change: (value: number) => void }) {
  return (
    <label className={field}>
      {label}
      <Input
        className={select}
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

export function RoundSettings() {
  const state = useHrRoundSettings();
  const { config, update, limits } = state;
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const confirmingDelete = confirmDeleteId === state.presetId && !state.creating && !!state.activeEntry?.custom;

  return (
    <section aria-labelledby="hr-round-title" className={styles.presetGrid}>
      <div role="group" aria-label="Chọn mẫu vòng phỏng vấn" className={styles.panel + ' ' + styles.presetRail}>
        <Button
          type="button"
          variant={state.creating ? 'default' : 'outline'}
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

        {state.entries.map(item => (
          <button
            key={item.id}
            type="button"
            aria-pressed={!state.creating && state.presetId === item.id}
            disabled={state.busy}
            onClick={() => {
              setConfirmDeleteId(null);
              state.select(item.id);
            }}
            className={styles.presetOption + ' justify-between gap-2 disabled:opacity-50'}
          >
            <span className="min-w-0 truncate text-left">
              {item.label}
              {item.custom && (
                <span className="ml-1.5 inline-block rounded bg-primary/15 px-1.5 py-0.5 text-[10px] font-semibold text-primary">
                  Tùy chỉnh
                </span>
              )}
            </span>
            <ChevronRight size={15} aria-hidden="true" className="shrink-0" />
          </button>
        ))}
      </div>

      <div className={styles.panel + ' space-y-4'}>
        <div className={styles.presetSelect + ' flex flex-wrap items-end gap-2'}>
          <label className={field + ' flex-1 min-w-[200px]'}>
            Mẫu vòng phỏng vấn
            <select
              className={select}
              disabled={state.busy}
              value={state.presetId}
              onChange={e => {
                setConfirmDeleteId(null);
                if (e.target.value === '__new__') state.startCreate();
                else state.select(e.target.value);
              }}
            >
              {state.entries.map(item => (
                <option key={item.id} value={item.id}>
                  {item.label}{item.custom ? ' (Tùy chỉnh)' : ''}
                </option>
              ))}
              {state.creating && <option value="__new__">+ Tạo mẫu tùy chỉnh mới</option>}
            </select>
          </label>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={!state.editable}
            onClick={() => {
              setConfirmDeleteId(null);
              state.startCreate();
            }}
          >
            <Plus size={15} aria-hidden="true" />
            Tạo mẫu mới
          </Button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-3">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="hr-round-title" className={styles.sectionTitle}>
              {state.creating ? 'Tạo mẫu phỏng vấn tùy chỉnh mới' : (state.activeEntry?.label ?? 'Thông số của mẫu')}
            </h2>
            {!state.creating && state.activeEntry?.custom && (
              <span className={styles.badge} data-tone="progress">Tùy chỉnh</span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {!state.creating && state.revision != null && (
              <span className={styles.badge}>Đã lưu v{state.revision}</span>
            )}
            {state.creating && (
              <Button type="button" variant="ghost" size="sm" onClick={state.cancelCreate} disabled={state.busy}>
                Hủy
              </Button>
            )}
          </div>
        </div>

        <fieldset disabled={!state.editable} className="grid min-w-0 items-start gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {(state.creating || state.activeEntry?.custom) && (
            <label className={field + ' sm:col-span-full'}>
              Tên mẫu phỏng vấn <span className="text-destructive">*</span>
              <Input
                className={select}
                type="text"
                maxLength={120}
                placeholder="Ví dụ: Phỏng vấn Backend Senior Java, Phỏng vấn Data Engineer..."
                value={state.labelValue}
                onChange={e => state.updateLabel(e.target.value)}
              />
            </label>
          )}

          <label className={field}>
            Dạng câu hỏi
            <select
              className={select}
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

          <label className={field}>
            Hình thức
            <select
              className={select}
              value={config.interaction_mode}
              onChange={e => update({ ...config, interaction_mode: e.target.value === 'VOICE' ? 'VOICE' : 'TEXT' })}
            >
              <option value="TEXT">Văn bản</option>
              <option value="VOICE" disabled={!limits?.voiceEnabled}>Giọng nói</option>
            </select>
          </label>

          <label className={field}>
            Mục đích phiên
            <select
              className={select}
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
            max={Math.floor((limits?.durationSeconds ?? 7200) / 60)}
            change={n => update({ ...config, duration_seconds: n * 60 })}
          />
          <NumberField
            label="Số câu tối đa"
            value={config.max_questions}
            max={limits?.maxQuestions ?? 40}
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
            max={Math.min(config.max_questions, limits?.maxQuestionsPerObjective ?? 40)}
            change={n => update({ ...config, max_questions_per_objective: n })}
          />

          {!config.focused_question_mode && config.max_questions >= 4 && (
            <label className={styles.inset + ' flex items-center gap-2 text-sm sm:col-span-full'}>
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
            <label className={styles.inset + ' flex items-center gap-2 text-sm sm:col-span-full'}>
              <input
                type="checkbox"
                className="accent-primary"
                checked={!!config.include_mastered_skills}
                onChange={e => update({ ...config, include_mastered_skills: e.target.checked })}
              />
              Ôn lại cả kỹ năng đã đạt
            </label>
          )}
        </fieldset>

        <div className={styles.actions}>
          {state.invalid ? (
            <p role="alert" className="text-sm font-medium text-destructive">{state.invalid}</p>
          ) : state.notice ? (
            <p
              role={state.notice.ok ? 'status' : 'alert'}
              className={state.notice.ok ? 'text-sm text-emerald-700 dark:text-emerald-300' : 'text-sm font-medium text-destructive'}
            >
              {state.notice.text}
            </p>
          ) : state.loadError ? (
            <p role="alert" className="text-sm font-medium text-destructive">Chưa tải được cấu hình.</p>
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
