import { Button } from '@/components/ui/button';
import { LoaderCircle, TriangleAlert } from 'lucide-react';
import type { Decision, Finding, HrAnalysis } from '@/services/hrCases';
import type { ReactNode } from 'react';
import styles from '../hr-workspace.module.css';

export const decisionLabels: Record<Decision, string> = {
  NEXT_ROUND: 'Mời vòng tiếp theo', MORE_ASSESSMENT: 'Cần đánh giá thêm', STOP: 'Dừng quy trình',
};
export const findingLabels: Record<Finding, string> = {
  SUFFICIENT: 'Đủ bằng chứng', VERIFY: 'Cần xác minh', REANALYZE: 'Cần phân tích lại',
};
export const alignmentLabels: Record<string, string> = { MATCH: 'Tương đương', PARTIAL: 'Khớp một phần', MISSING: 'Thiếu kỹ năng tương ứng' };
const stepLabels: Record<string, string> = {
  VALIDATE_INPUT: 'Kiểm tra CV/JD', EXTRACT_SKILLS: 'Đang trích xuất kỹ năng',
  EXTRACTION_READY: 'Đã trích xuất kỹ năng',
  RETRIEVE_SKILLS: 'Đang tìm cặp kỹ năng', WEIGHT_REQUIREMENTS: 'Đang tính trọng số JD',
  BUILD_GRAPH: 'Đang dựng đồ thị', SCORE_MATCH: 'Đang tính độ khớp', ASSEMBLE_MATCH: 'Đang tổng hợp đối sánh',
  PREPARE_EVIDENCE: 'Đang chuẩn bị bằng chứng', ESTIMATE_PROFICIENCY: 'Đang ước tính năng lực',
  DETECT_GAPS: 'Đang tính khoảng trống kỹ năng',
};
export function analysisLabel(progress: HrAnalysis) {
  switch (progress.status) {
    case 'WAITING': return 'Chưa bắt đầu phân tích';
    case 'PENDING': return 'Đang chờ phân tích';
    case 'FAILED': return 'Phân tích gặp lỗi';
    case 'READY': return 'Đã phân tích';
    case 'RUNNING':
      return stepLabels[progress.step ?? ''] ?? (progress.phase === 'SKILL_GAPS' ? 'Đang đánh giá khoảng trống kỹ năng' : 'Đang phân tích CV/JD');
  }
}
const percentage = new Intl.NumberFormat('vi-VN', { style: 'percent', maximumFractionDigits: 2 });
const decimal = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 4 });
export const percent = (value: number | null) => value == null ? '—' : percentage.format(value);
export const number = (value: number | null) => value == null ? '—' : decimal.format(value);
export const selectClass = styles.control;

export function initials(name: string) {
  return name.trim().split(/\s+/).slice(-2).map(part => Array.from(part)[0]).join('').toLocaleUpperCase('vi-VN') || '–';
}

const analysisTones = { WAITING: 'neutral', PENDING: 'progress', RUNNING: 'progress', READY: 'success', FAILED: 'error' } as const;

export function AnalysisBadge({ analysis }: { analysis: HrAnalysis }) {
  return <span className={styles.badge} data-tone={analysisTones[analysis.status]}>{analysisLabel(analysis)}</span>;
}

export function LoadingPanel({ children }: { children: ReactNode }) {
  return <p role="status" className={styles.message}>
    <LoaderCircle size={16} className="motion-safe:animate-spin" aria-hidden="true" />{children}
  </p>;
}

export function RequestError({ title, retry }: { title: string; retry: () => void }) {
  return <div role="alert" className={styles.message}>
    <TriangleAlert size={16} className="shrink-0 text-destructive" aria-hidden="true" /><span>{title}</span>
    <Button className="ml-auto" variant="outline" onClick={retry}>Thử lại</Button>
  </div>;
}
