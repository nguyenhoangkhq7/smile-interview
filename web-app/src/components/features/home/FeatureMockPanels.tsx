import type { ReactNode } from 'react';
import { CheckCircle2, ClipboardCheck, Code2, HelpCircle, ListChecks, TrendingUp } from 'lucide-react';
import {
  FEATURE_CV_ALIGNMENTS,
  FEATURE_PROGRESS_POINTS,
  FEATURE_REPORT_SKILLS,
} from './homeData';

function Panel({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <div
      className={`rounded-lg border border-border bg-card p-5 shadow-popover sm:p-6 ${className}`}
    >
      {children}
    </div>
  );
}

export function CvMatchPreviewPanel() {
  return (
    <Panel>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h4 className="text-sm font-semibold text-foreground">
            Đối sánh CV–JD · Backend Engineer
          </h4>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            Module 1 (SBERT + GNN) · Module 2 (Skill-Gap)
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-soft px-2.5 py-1 text-[10px] font-semibold text-emerald-soft-text">
          <ClipboardCheck size={12} /> Điều kiện ứng tuyển: Đạt 4/4
        </span>
      </div>

      <div className="space-y-2 text-xs">
        {FEATURE_CV_ALIGNMENTS.map((item) => (
          <div
            key={item.skill}
            className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-recessed px-3 py-2.5"
          >
            <span className="flex items-center gap-1.5 font-medium text-foreground">
              {item.skill}
              {item.core && (
                <span className="rounded bg-orange-soft px-1.5 py-0.5 text-[9px] font-bold uppercase text-orange-soft-text">
                  Cốt lõi
                </span>
              )}
            </span>
            <span className={`rounded-md px-2 py-0.5 text-[10px] font-medium ${item.tone}`}>
              {item.status}
            </span>
          </div>
        ))}
      </div>

      <div className="mt-4 grid gap-3 rounded-md bg-background p-3 text-[11px] leading-5 sm:grid-cols-2">
        <div className="border-l-2 border-orange-soft-border pl-2.5">
          <p className="font-semibold text-muted-foreground">Yêu cầu trong JD</p>
          <p className="mt-0.5 text-foreground">
            “Thiết kế rate limiting và xử lý truy vấn chậm trên dữ liệu lớn.”
          </p>
        </div>
        <div className="border-l-2 border-emerald-soft-border pl-2.5">
          <p className="font-semibold text-muted-foreground">Căn cứ trong CV</p>
          <p className="mt-0.5 text-foreground">
            “Tối ưu query giảm p95 latency API đơn hàng từ 840ms xuống 120ms.”
          </p>
        </div>
      </div>
    </Panel>
  );
}

export function InterviewSandboxPreviewPanel() {
  return (
    <Panel>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <span className="size-2.5 rounded-full bg-emerald-text" />
          Phòng phỏng vấn · Coding &amp; Giọng nói
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-semibold">
          <span className="rounded bg-secondary px-2 py-0.5 text-emerald-soft-text">
            Python 3.12
          </span>
          <span className="rounded bg-emerald-soft px-2 py-0.5 text-emerald-soft-text">
            L2 · Ứng dụng
          </span>
        </div>
      </div>

      <div className="space-y-2 text-xs leading-5">
        <div className="rounded-md bg-recessed p-3">
          <p className="text-[9px] font-semibold uppercase tracking-wide text-emerald-soft-text">
            Câu hỏi chuyên môn (AI Minh)
          </p>
          <p className="mt-1 text-foreground">
            “Triển khai rate limiter cho API đăng nhập dùng Redis (tối đa 5 lần/phút cho mỗi tài khoản).”
          </p>
        </div>

        <div className="rounded-md border border-border bg-background p-2.5 text-[11px]">
          <p className="flex items-center gap-1.5 font-semibold text-tertiary">
            <HelpCircle size={12} /> Hỏi làm rõ đề bài (còn 1/2 lượt · không trừ số câu)
          </p>
          <p className="mt-1 text-muted-foreground">
            “Có cần xử lý đồng thời nhiều request cùng user_id?” →{' '}
            <span className="text-foreground">
              Có, ưu tiên thao tác nguyên tử trên Redis.
            </span>
          </p>
        </div>

        <div className="overflow-hidden rounded-md border border-border-subtle bg-elevated text-text-primary">
          <div className="flex items-center justify-between border-b border-border-subtle px-3 py-1.5 text-[10px] text-text-muted">
            <span className="inline-flex items-center gap-1.5">
              <Code2 size={12} /> CodeMirror 6 · Sandbox cô lập
            </span>
            <span className="text-emerald-soft-text">fakeredis in-memory</span>
          </div>
          <pre className="overflow-x-auto px-3 py-2.5 font-mono text-[11px] leading-5">
            <code>{`def allow_request(redis_client, key: str, limit: int = 5) -> bool:
    count = redis_client.incr(key)
    if count == 1:
        redis_client.expire(key, 60)
    return count <= limit`}</code>
          </pre>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-recessed px-3 py-2 text-[11px]">
          <span className="inline-flex items-center gap-1.5 font-medium text-emerald-soft-text">
            <CheckCircle2 size={13} /> Chạy thử sample_tests: 3/3 đạt · 18ms
          </span>
          <span className="text-emerald-soft-text">
            Python · JS · SQL · Java · C++ · Go
          </span>
        </div>
      </div>
    </Panel>
  );
}

export function EvidenceReportPreviewPanel() {
  return (
    <Panel>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h4 className="text-sm font-semibold text-foreground">
            Báo cáo Năng lực · Lượt 2 (Đánh giá)
          </h4>
          <p className="mt-1 text-[11px] text-muted-foreground">
            Độ phủ phiên: đã kiểm tra 6/6 tiêu chí bắt buộc
          </p>
        </div>
        <span className="rounded-md bg-emerald-soft px-3 py-1.5 font-sans text-base font-semibold text-emerald-soft-text">
          Sẵn sàng: 80% (Core 2×)
        </span>
      </div>

      <div className="space-y-2 text-xs">
        {FEATURE_REPORT_SKILLS.map((skill) => (
          <div
            key={skill.name}
            className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-recessed px-3 py-2.5"
          >
            <div>
              <p className="font-semibold text-foreground">{skill.name}</p>
              <p className="text-[10px] text-muted-foreground">{skill.meta}</p>
            </div>
            <span className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${skill.tone}`}>
              {skill.status}
            </span>
          </div>
        ))}
      </div>

      <div className="mt-4 rounded-md bg-background p-3 text-[11px] leading-5 text-foreground">
        <p className="font-semibold text-emerald-soft-text">
          Trích dẫn bằng chứng gốc (Lượt #2)
        </p>
        <p className="mt-1">
          “Dùng Lua script hoặc pipeline trên Redis để kiểm tra ngưỡng và tăng bộ đếm nguyên tử…”
        </p>
        <p className="mt-1.5 text-[10px] text-muted-foreground">
          Kèm Coaching tổng hợp, đáp án tham khảo cho từng câu và nút tải tài liệu ôn tập (.md).
        </p>
      </div>
    </Panel>
  );
}

export function PracticeRecheckPreviewPanel() {
  return (
    <Panel>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <ListChecks size={17} /> Kế hoạch ôn tập &amp; Kiểm chứng lại
        </span>
        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-soft px-2.5 py-1 text-[10px] font-semibold text-emerald-soft-text">
          <TrendingUp size={12} /> 45% → 80% (+35%)
        </span>
      </div>

      <div className="mb-3 flex flex-wrap gap-1.5 text-[10px] font-medium text-emerald-soft-text">
        <span className="rounded bg-secondary px-2 py-0.5">Bảng Kanban</span>
        <span className="rounded bg-secondary px-2 py-0.5">Mind Map (xuất PNG)</span>
        <span className="rounded bg-secondary px-2 py-0.5">Checklist theo tiêu chí</span>
      </div>

      <div className="grid gap-2.5 text-[11px] leading-5 sm:grid-cols-2">
        <div className="rounded-md bg-recessed p-3">
          <span className="inline-block rounded bg-orange-soft px-2 py-0.5 text-[9px] font-semibold text-orange-soft-text">
            Trước khi ôn · Dưới yêu cầu
          </span>
          <p className="mt-1.5 text-foreground">
            “Chưa nêu được thứ tự cột tối ưu trong B-Tree composite index.”
          </p>
        </div>
        <div className="rounded-md bg-recessed p-3">
          <span className="inline-block rounded bg-emerald-soft px-2 py-0.5 text-[9px] font-semibold text-emerald-soft-text">
            Sau khi ôn · Đạt yêu cầu
          </span>
          <p className="mt-1.5 text-foreground">
            “Đặt cột lọc bằng (=) trước cột điều kiện khoảng (range) để tránh quét thừa.”
          </p>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-background px-3 py-2.5 text-[11px]">
        <span className="font-medium text-foreground">
          Tiến bộ qua các lượt:
        </span>
        <div className="flex flex-wrap items-center gap-2">
          {FEATURE_PROGRESS_POINTS.map((point, idx) => (
            <span key={point.label} className="inline-flex items-center gap-1.5">
              {idx > 0 && <span className="text-text-muted">→</span>}
              <span
                className={`rounded px-2 py-0.5 font-semibold tabular-nums ${
                  point.recheck
                    ? 'bg-orange-soft text-orange-soft-text'
                    : 'bg-emerald-soft text-emerald-soft-text'
                }`}
              >
                {point.label}: {point.percent}%
              </span>
            </span>
          ))}
        </div>
      </div>
    </Panel>
  );
}
