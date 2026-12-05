'use client';

import { useState } from 'react';
import { CheckCircle2, Star } from 'lucide-react';
import { Button } from '@/components/ui/button';
import type { HrStageEvaluation, HrStageKey } from '@/services/hrCases';
import styles from '../hr-workspace.module.css';

const STAGE_COPY: Record<HrStageKey, { title: string; subtitle: string; placeholder: string }> = {
  SKILL_EXTRACTION: {
    title: 'Đánh giá Trích xuất kỹ năng (CV/JD)',
    subtitle: 'Chấm mức độ chính xác của danh sách kỹ năng AI tách từ CV & JD và ghi nhận xét gửi về Admin.',
    placeholder: 'Ví dụ: AI trích xuất đúng các kỹ năng chính nhưng bỏ sót Docker trong phần dự án...',
  },
  SKILL_GAP: {
    title: 'Đánh giá Phân tích Skill Gap',
    subtitle: 'Chấm mức độ hợp lý của điểm so khớp, ước tính năng lực CV và khoảng trống kỹ năng.',
    placeholder: 'Ví dụ: Điểm so khớp và bằng chứng hợp lý, nhưng mức yêu cầu SQL đang đánh giá hơi cao...',
  },
  QUESTION_GENERATION: {
    title: 'Đánh giá Phần tạo câu hỏi',
    subtitle: 'Chấm độ sát thực tế, độ sâu và tính phân loại của các câu hỏi phỏng vấn AI sinh ra.',
    placeholder: 'Ví dụ: Câu hỏi đúng trọng tâm kỹ năng thiếu, độ sâu hợp lý; cần thêm tình huống thực tế...',
  },
  INTERVIEW_PERFORMANCE: {
    title: 'Đánh giá Phiên phỏng vấn AI',
    subtitle: 'Chấm cách AI dẫn dắt phỏng vấn qua từng lượt hỏi-đáp và tính thuyết phục của điểm chấm.',
    placeholder: 'Ví dụ: Luồng hỏi tự nhiên, bám sát câu trả lời ứng viên và lập luận rubric rõ ràng...',
  },
};

const SCORE_LABELS: Record<number, string> = {
  1: 'Rất kém',
  2: 'Chưa đạt',
  3: 'Trung bình',
  4: 'Tốt',
  5: 'Xuất sắc',
};

const dateTime = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short' });

interface Props {
  stage: HrStageKey;
  existing?: HrStageEvaluation;
  busy: boolean;
  onSave: (score: number, comment: string) => Promise<boolean>;
}

export function StageRatingCard({ stage, existing, busy, onSave }: Props) {
  const copy = STAGE_COPY[stage];
  const [score, setScore] = useState<number>(existing?.score ?? 0);
  const [comment, setComment] = useState<string>(existing?.comment ?? '');
  const [savedFlag, setSavedFlag] = useState(false);

  const unchanged = existing != null && score === existing.score && comment.trim() === (existing.comment ?? '').trim();

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (score < 1 || score > 5 || busy) return;
    setSavedFlag(false);
    const ok = await onSave(score, comment.trim());
    if (ok) setSavedFlag(true);
  }

  return (
    <form onSubmit={handleSubmit} className={styles.panel + ' space-y-3 border-primary/25 py-3.5!'}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-foreground">{copy.title}</h3>
          <p className="text-xs text-muted-foreground">{copy.subtitle}</p>
        </div>
        {existing && (
          <span className={styles.badge} data-tone="success">
            <CheckCircle2 size={12} aria-hidden="true" />
            Đã chấm {existing.score}/5
          </span>
        )}
      </div>

      <fieldset disabled={busy} className="space-y-2.5">
        <div role="radiogroup" aria-label="Thang điểm đánh giá (1–5)" className="grid grid-cols-5 gap-1.5">
          {[1, 2, 3, 4, 5].map((value) => {
            const active = score === value;
            return (
              <button
                key={value}
                type="button"
                role="radio"
                aria-checked={active}
                onClick={() => {
                  setScore(value);
                  setSavedFlag(false);
                }}
                className={`flex flex-col items-center justify-center gap-0.5 rounded-lg border px-1.5 py-2 text-center transition-colors cursor-pointer ${
                  active
                    ? 'border-primary bg-primary/12 text-primary font-semibold'
                    : 'border-border bg-background text-foreground hover:bg-muted/60'
                }`}
              >
                <span className="flex items-center gap-1 text-xs font-bold">
                  <Star
                    size={12}
                    aria-hidden="true"
                    className={active ? 'fill-primary text-primary' : 'text-muted-foreground'}
                  />
                  {value}
                </span>
                <span className="text-[10px] leading-tight text-muted-foreground">{SCORE_LABELS[value]}</span>
              </button>
            );
          })}
        </div>

        <label className="grid gap-1 text-xs font-medium text-foreground">
          Nhận xét của chuyên gia HR
          <textarea
            rows={2}
            maxLength={2000}
            value={comment}
            onChange={(e) => {
              setComment(e.target.value);
              setSavedFlag(false);
            }}
            placeholder={copy.placeholder}
            className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-ring"
          />
        </label>
      </fieldset>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
        <div className="text-[11px] text-muted-foreground">
          {existing?.reviewedAt ? (
            <span>
              Cập nhật bởi <strong>{existing.reviewerName}</strong> lúc{' '}
              <time dateTime={existing.reviewedAt}>{dateTime.format(new Date(existing.reviewedAt))}</time>
            </span>
          ) : (
            <span>Chưa chấm giai đoạn này · Kết quả sẽ tự động gửi về Admin.</span>
          )}
        </div>
        <div className="flex items-center gap-2.5">
          {savedFlag && (
            <span role="status" className="text-xs font-medium text-emerald-700 dark:text-emerald-300">
              Đã lưu & gửi về Admin.
            </span>
          )}
          <Button type="submit" size="sm" className="h-8 text-xs" disabled={busy || score < 1 || score > 5 || unchanged}>
            {busy ? 'Đang lưu…' : existing ? 'Cập nhật đánh giá' : 'Lưu đánh giá'}
          </Button>
        </div>
      </div>
    </form>
  );
}
