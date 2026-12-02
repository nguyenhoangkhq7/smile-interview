'use client';

import { useState, type CSSProperties } from 'react';
import { ChevronDown } from 'lucide-react';
import styles from './scoring-guide.module.css';

const floor = 0.4;
const cap = 0.99;
const percent = new Intl.NumberFormat('vi-VN', { style: 'percent', maximumFractionDigits: 2 });
const decimals = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });

function RangeField({ label, min, max, step, value, change }: {
  label: string; min: number; max: number; step: number; value: number; change: (next: number) => void;
}) {
  return <label className="grid">
    <span className="flex items-center justify-between gap-2 text-sm">
      <span>{label}</span><span aria-hidden="true" className="min-w-10 rounded-md bg-muted px-1.5 py-0.5 text-center font-semibold tabular-nums">{decimals.format(value)}</span>
    </span>
    <input type="range" min={min} max={max} step={step} value={value}
      style={{ '--range-progress': ((value - min) / (max - min)) * 100 + '%' } as CSSProperties}
      onChange={event => change(event.target.valueAsNumber)} className={styles.range} />
  </label>;
}

function calculate(required: number, estimated: number, weight: number, similarity: number, equivalent: boolean) {
  const missing = !equivalent && similarity < floor;
  const transfer = equivalent ? 1 : missing ? 0 : Math.min(similarity, cap);
  const effective = estimated * transfer;
  const gap = missing ? 1 : Math.min(1, Math.max(0, required - effective) / 4);
  return { transfer, effective, gap, priority: weight * (required / 5) * gap };
}

export function GapCalculator() {
  const [required, setRequired] = useState(4);
  const [estimated, setEstimated] = useState(3);
  const [weight, setWeight] = useState(0.8);
  const [similarity, setSimilarity] = useState(0.65);
  const [equivalent, setEquivalent] = useState(false);
  const result = calculate(required, estimated, weight, similarity, equivalent);
  const alignment = equivalent ? 'Tương đương đã xác minh' : similarity < floor ? 'Thiếu kỹ năng tương ứng' : 'Khớp một phần';

  return <div className="space-y-4">
    <div className="space-y-1">
      <h2 className="text-xl font-semibold tracking-tight">Khoảng trống kỹ năng</h2>
      <p className={styles.description}>Thay đổi thông số SQL để xem mức thiếu hụt và thứ tự ưu tiên hỏi thay đổi thế nào.</p>
    </div>
    <div className={styles.twoColumns}>
      <div className={styles.panel}>
        <h3 className="mb-3 font-semibold">Thông số ví dụ</h3>
        <div className="grid gap-x-5 gap-y-3 sm:grid-cols-2">
          <RangeField label="Mức JD yêu cầu" min={1} max={5} step={0.5} value={required} change={setRequired} />
          <RangeField label="Mức ước tính từ CV" min={1} max={5} step={0.5} value={estimated} change={setEstimated} />
          <RangeField label="Trọng số trong JD" min={0} max={1} step={0.05} value={weight} change={setWeight} />
          <RangeField label="Độ tương đồng" min={0} max={1} step={0.01} value={similarity} change={setSimilarity} />
        </div>
        <label className="mt-3 flex items-start gap-2 border-t pt-3 text-sm"><input type="checkbox" checked={equivalent}
          onChange={event => setEquivalent(event.target.checked)} className="mt-0.5 size-4 accent-primary" />
          Hai kỹ năng đã được xác minh tương đương
        </label>
      </div>
      <div className={styles.result}>
        <h3 className="font-semibold">{alignment}</h3>
        <dl className="grid grid-cols-2 gap-3 border-b pb-3">
          <div className="space-y-1"><dt className={styles.description}>Khoảng trống</dt><dd className={styles.metric} data-gap>{percent.format(result.gap)}</dd></div>
          <div className="space-y-1"><dt className={styles.description}>Chỉ số ưu tiên</dt><dd className={styles.metric} data-priority>{decimals.format(result.priority)}</dd></div>
        </dl>
        <dl className="grid grid-cols-[1fr_auto] gap-2 tabular-nums">
          <dt>Hệ số chuyển đổi</dt><dd>{decimals.format(result.transfer)}</dd>
          <dt>Mức CV sau điều chỉnh</dt><dd>{decimals.format(result.effective)}</dd>
        </dl>
      </div>
    </div>
    <details className={styles.disclosure}>
      <summary><span>Công thức và ngưỡng mặc định</span><ChevronDown size={16} aria-hidden="true" /></summary>
      <div className="space-y-2 px-4 pb-4">
        <p><strong>Khoảng trống</strong> = max(0, mức JD yêu cầu − mức CV ước tính × hệ số chuyển đổi) ÷ 4, giới hạn từ 0 đến 1.</p>
        <p><strong>Ưu tiên</strong> = trọng số JD × (mức JD yêu cầu ÷ 5) × khoảng trống.</p>
        <p className={styles.description}>Ngưỡng khớp một phần trong ví dụ là 0,40. Khi thiếu cặp kỹ năng phù hợp, khoảng trống được đặt bằng 1.</p>
      </div>
    </details>
  </div>;
}
