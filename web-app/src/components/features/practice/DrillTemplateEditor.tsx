'use client';

import { useState } from 'react';
import { Loader2, Sparkles } from 'lucide-react';
import {
  drillError,
  drills,
  type DrillTemplate,
  type Scope,
  type TemplateInput,
} from '@/services/studyDrills';

const LETTERS = ['A', 'B', 'C', 'D'] as const;

const inputClass =
  'mt-1.5 w-full rounded-lg border border-[#dbe2f9] dark:border-border bg-[#f9f9ff] dark:bg-background px-3 py-2 text-sm text-[#141b2c] dark:text-foreground placeholder:text-[#907067] focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20';

const labelClass = 'block text-xs font-semibold text-[#5c4039] dark:text-muted-foreground';

function initialChoices(item?: DrillTemplate): [string, string, string, string] {
  const existing = item?.choices ?? [];
  return [existing[0] ?? '', existing[1] ?? '', existing[2] ?? '', existing[3] ?? ''];
}

export function DrillTemplateEditor({
  scope,
  item,
  busy,
  save,
  cancel,
}: {
  scope: Scope;
  item?: DrillTemplate;
  busy: boolean;
  save: (input: TemplateInput) => void;
  cancel: () => void;
}) {
  const [skill, setSkill] = useState(item?.skill ?? '');
  const [topic, setTopic] = useState('');
  const [question, setQuestion] = useState(item?.objective ?? '');
  const [choices, setChoices] = useState<[string, string, string, string]>(() => initialChoices(item));
  const [correctIndex, setCorrectIndex] = useState<number>(item?.correctIndex ?? 0);
  const [explanation, setExplanation] = useState(item?.explanation ?? '');
  const [published, setPublished] = useState(item ? item.published : true);
  const [suggesting, setSuggesting] = useState(false);
  const [localError, setLocalError] = useState('');

  async function handleSuggest() {
    const trimmedSkill = skill.trim();
    if (!trimmedSkill) {
      setLocalError('Hãy nhập kỹ năng trước khi dùng AI gợi ý câu hỏi.');
      return;
    }
    setLocalError('');
    setSuggesting(true);
    try {
      const suggestion = await drills.suggest(scope, trimmedSkill, topic.trim());
      setQuestion(suggestion.question);
      setChoices([
        suggestion.choices[0] ?? '',
        suggestion.choices[1] ?? '',
        suggestion.choices[2] ?? '',
        suggestion.choices[3] ?? '',
      ]);
      setCorrectIndex(suggestion.correctIndex);
      setExplanation(suggestion.explanation);
    } catch (e) {
      setLocalError(drillError(e));
    } finally {
      setSuggesting(false);
    }
  }

  function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const cleanedSkill = skill.trim();
    const cleanedQuestion = question.trim();
    const cleanedChoices = choices.map((c) => c.trim());

    if (!cleanedSkill || !cleanedQuestion) {
      setLocalError('Vui lòng nhập đầy đủ kỹ năng và nội dung câu hỏi.');
      return;
    }
    if (cleanedChoices.some((c) => !c)) {
      setLocalError('Vui lòng nhập đầy đủ cả 4 đáp án A, B, C, D.');
      return;
    }
    const uniqueCount = new Set(cleanedChoices.map((c) => c.toLowerCase())).size;
    if (uniqueCount !== cleanedChoices.length) {
      setLocalError('Các đáp án không được trùng nhau.');
      return;
    }

    setLocalError('');
    save({
      skill: cleanedSkill,
      objective: cleanedQuestion,
      kind: 'QUIZ',
      published,
      revision: item?.revision ?? 0,
      choices: cleanedChoices,
      correctIndex,
      explanation: explanation.trim() || null,
    });
  }

  const disabled = busy || suggesting;

  return (
    <form
      className="space-y-5 rounded-xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card p-6 shadow-xs"
      onSubmit={handleSubmit}
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#eef0ff] dark:border-border pb-4">
        <div>
          <h3 className="text-base font-semibold text-[#141b2c] dark:text-foreground">
            {item ? 'Chỉnh sửa câu hỏi ôn tập' : 'Tạo câu hỏi ôn tập mới'}
          </h3>
          <p className="mt-0.5 text-xs text-[#5c4039] dark:text-muted-foreground">
            Nhập thủ công hoặc chọn kỹ năng rồi bấm AI gợi ý để điền nhanh 4 đáp án và giải thích.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleSuggest()}
          disabled={disabled}
          className="inline-flex items-center gap-1.5 rounded-lg border border-primary/30 bg-[#eef2ff] dark:bg-primary/15 px-3.5 py-2 text-xs font-semibold text-primary shadow-xs transition-colors hover:bg-[#e0e8ff] dark:hover:bg-primary/25 disabled:cursor-not-allowed disabled:opacity-60 cursor-pointer"
        >
          {suggesting ? (
            <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
          ) : (
            <Sparkles className="size-3.5" aria-hidden="true" />
          )}
          {suggesting ? 'AI đang soạn câu hỏi…' : 'AI gợi ý câu hỏi'}
        </button>
      </div>

      {localError && (
        <p
          role="alert"
          className="rounded-lg border border-[#ba1a1a]/20 bg-[#ffebe8] dark:bg-red-950/55 px-3.5 py-2.5 text-xs font-medium text-[#ba1a1a] dark:text-red-300"
        >
          {localError}
        </p>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <label className={labelClass}>
          Kỹ năng trong JD <span className="text-[#ba1a1a] dark:text-red-400">*</span>
          <input
            value={skill}
            onChange={(e) => setSkill(e.target.value)}
            className={inputClass}
            required
            maxLength={128}
            disabled={disabled}
            placeholder="Ví dụ: airflow, sql, react, java..."
          />
        </label>

        <label className={labelClass}>
          Chủ đề gợi ý cho AI (tuỳ chọn)
          <input
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            className={inputClass}
            maxLength={500}
            disabled={disabled}
            placeholder="Ví dụ: xử lý lỗi task, tối ưu truy vấn index..."
          />
        </label>
      </div>

      <label className={labelClass}>
        Câu hỏi <span className="text-[#ba1a1a] dark:text-red-400">*</span>
        <textarea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          className={inputClass}
          required
          maxLength={1000}
          rows={3}
          disabled={disabled}
          placeholder="Nhập câu hỏi tình huống hoặc kiến thức cốt lõi cho kỹ năng này..."
        />
      </label>

      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <span className={labelClass}>
            4 đáp án (chọn 1 đáp án đúng) <span className="text-[#ba1a1a] dark:text-red-400">*</span>
          </span>
          <span className="text-[11px] font-medium text-[#006b2f] dark:text-emerald-300">
            Đáp án đúng hiện tại: {LETTERS[correctIndex]}
          </span>
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2">
          {LETTERS.map((letter, idx) => {
            const isCorrect = correctIndex === idx;
            return (
              <div
                key={letter}
                className={`flex items-center gap-2.5 rounded-xl border p-2.5 transition-colors ${
                  isCorrect
                    ? 'border-[#006b2f]/40 bg-[#daf8e0]/45 dark:border-emerald-500/40 dark:bg-emerald-950/30'
                    : 'border-[#dbe2f9] dark:border-border bg-[#f9f9ff] dark:bg-background'
                }`}
              >
                <label className="flex shrink-0 cursor-pointer items-center gap-1.5" title={`Chọn ${letter} là đáp án đúng`}>
                  <input
                    type="radio"
                    name="correctIndex"
                    checked={isCorrect}
                    onChange={() => setCorrectIndex(idx)}
                    disabled={disabled}
                    className="size-4 accent-[#006b2f]"
                  />
                  <span
                    className={`grid size-6 place-items-center rounded-md text-xs font-bold ${
                      isCorrect
                        ? 'bg-[#006b2f] text-white'
                        : 'bg-[#e9edff] dark:bg-muted text-[#141b2c] dark:text-foreground'
                    }`}
                  >
                    {letter}
                  </span>
                </label>

                <input
                  value={choices[idx]}
                  onChange={(e) => {
                    const next = [...choices] as [string, string, string, string];
                    next[idx] = e.target.value;
                    setChoices(next);
                  }}
                  required
                  maxLength={300}
                  disabled={disabled}
                  placeholder={`Nội dung đáp án ${letter}...`}
                  className="min-w-0 flex-1 bg-transparent text-sm text-[#141b2c] dark:text-foreground placeholder:text-[#907067] focus:outline-none"
                />
              </div>
            );
          })}
        </div>
      </div>

      <label className={labelClass}>
        Giải thích ngắn (hiển thị sau khi ứng viên nộp bài)
        <textarea
          value={explanation}
          onChange={(e) => setExplanation(e.target.value)}
          className={inputClass}
          maxLength={1000}
          rows={2}
          disabled={disabled}
          placeholder="Giải thích ngắn gọn vì sao đáp án này đúng..."
        />
      </label>

      <label className="flex w-fit cursor-pointer items-center gap-2.5 text-sm font-medium text-[#141b2c] dark:text-foreground">
        <input
          type="checkbox"
          checked={published}
          onChange={(e) => setPublished(e.target.checked)}
          disabled={disabled}
          className="size-4 rounded border-[#dbe2f9] accent-primary"
        />
        Phát hành ngay cho ứng viên có kỹ năng này
      </label>

      <div className="flex items-center gap-2.5 pt-1">
        <button
          type="submit"
          disabled={disabled}
          className="inline-flex items-center justify-center rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow-xs transition-colors hover:bg-primary-hover active:bg-primary-pressed disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
        >
          {busy ? 'Đang lưu…' : item ? 'Cập nhật câu hỏi' : 'Lưu câu hỏi'}
        </button>
        <button
          type="button"
          onClick={cancel}
          disabled={disabled}
          className="inline-flex items-center justify-center rounded-lg border border-[#dbe2f9] dark:border-border bg-white dark:bg-card px-4 py-2 text-xs font-semibold text-[#141b2c] dark:text-foreground transition-colors hover:bg-[#f1f3ff] dark:hover:bg-muted cursor-pointer"
        >
          Hủy
        </button>
      </div>
    </form>
  );
}
