import { ChevronDown, Circle, CircleCheck, LoaderCircle, Workflow } from 'lucide-react';
import type { AnalysisPhase, AnalysisProgress } from '@/services/cvJdMatching';

const stages = [
  {
    id: 'matching',
    module: 'Module 1 · matching_cv',
    title: 'Đối sánh CV và JD',
    steps: [
      { id: 'VALIDATE_INPUT', label: 'Kiểm tra dữ liệu đầu vào từ CV và JD' },
      { id: 'EXTRACT_SKILLS', label: 'Trích xuất, chuẩn hóa và loại kỹ năng trùng lặp' },
      { id: 'RETRIEVE_SKILLS', label: 'Dùng SBERT tìm các cặp kỹ năng tương đồng' },
      { id: 'WEIGHT_REQUIREMENTS', label: 'Tính trọng số kỹ năng theo JD' },
      { id: 'BUILD_GRAPH', label: 'Dựng và kiểm tra đồ thị CV, JD và kỹ năng' },
      { id: 'SCORE_MATCH', label: 'Kiểm tra mô hình GNN để dự đoán điểm phù hợp' },
      { id: 'ASSEMBLE_MATCH', label: 'Tổng hợp đối sánh và điều kiện ứng tuyển' },
    ],
  },
  {
    id: 'skill-gaps',
    module: 'Module 2 · skill_gap',
    title: 'Đánh giá khoảng trống kỹ năng',
    note: 'Hai bước đầu chạy song song.',
    steps: [
      { id: 'PREPARE_EVIDENCE', label: 'Tách CV thành các đoạn bằng chứng' },
      { id: 'PREPARE_EVIDENCE', label: 'Phân tích mức kỹ năng JD yêu cầu' },
      { id: 'ESTIMATE_PROFICIENCY', label: 'Ước tính năng lực từ bằng chứng trong CV' },
      { id: 'DETECT_GAPS', label: 'Tính độ thiếu hụt và mức ưu tiên của từng kỹ năng' },
    ],
  },
] as const;

const progressText: Record<AnalysisPhase, string> = {
  submitting: 'Đang gửi hồ sơ',
  restoring: 'Đang tải tiến độ',
  queued: 'Đang chờ xử lý',
  running: 'Đang xử lý hồ sơ',
  matching: 'Đang đối sánh CV và JD',
  'skill-gaps': 'Đang đánh giá khoảng trống kỹ năng',
};

type WorkflowStage = (typeof stages)[number];

function StageChecklist({ stage, status, step }: {
  stage: WorkflowStage;
  status: 'complete' | 'active' | 'pending' | 'unknown';
  step?: string | null;
}) {
  const activeIndex = status === 'active' ? stage.steps.findIndex(item => item.id === step) : -1;
  return (
    <section aria-label={stage.title} className={`rounded-xl border p-3 sm:p-4 ${status === 'active' ? 'border-brand-orange/35' : 'border-border/75'}`}>
      <p className="text-xs font-medium text-muted-foreground">{stage.module}</p>
      <h3 className="mt-1 text-base font-semibold">{stage.title}</h3>
      {'note' in stage && <p className="mt-0.5 text-xs text-muted-foreground">{stage.note}</p>}
      <ol className="mt-3 space-y-0.5">
        {stage.steps.map(({ id, label }, index) => {
          const active = status === 'active' && id === step;
          const done = status === 'complete' || index < activeIndex;
          const Icon = done ? CircleCheck : active ? LoaderCircle : Circle;
          const state = done ? 'Đã hoàn tất' : active ? 'Đang xử lý' : status === 'unknown' || (status === 'active' && activeIndex < 0) ? 'Chưa có trạng thái chi tiết' : 'Chờ thực hiện';

          return (
            <li key={label} aria-current={index === activeIndex ? 'step' : undefined}
              className={`flex min-h-9 items-start gap-2.5 rounded-md px-2 py-2 text-sm leading-5 ${active ? 'bg-tertiary-container font-medium text-tertiary-container-foreground' : 'text-muted-foreground'}`}>
              <Icon size={16} aria-hidden="true" className={`mt-0.5 shrink-0 ${done ? 'text-primary' : active ? 'motion-safe:animate-spin' : 'text-muted-foreground/60'}`} />
              <span>{label}<span className="sr-only">. {state}</span></span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function WorkflowStages({ progress }: { progress: AnalysisProgress | 'complete' }) {
  const phase = progress === 'complete' ? 'complete' : progress.phase;
  const step = progress === 'complete' ? undefined : progress.step;
  const activeIndex = stages.findIndex(stage => stage.id === phase);
  const fallback = phase === 'running' || phase === 'restoring' ? 'unknown' : 'pending';

  return <div className="grid items-start gap-3 md:grid-cols-2">
    {stages.map((stage, index) => (
      <StageChecklist key={stage.id} stage={stage} step={step}
        status={phase === 'complete' || index < activeIndex ? 'complete' : index === activeIndex ? 'active' : fallback} />
    ))}
  </div>;
}

export function CompletedAnalysisSteps() {
  return (
    <details className="group/steps rounded-xl border border-border/80 bg-card">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-xl px-4 py-3 text-sm font-semibold focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-orange [&::-webkit-details-marker]:hidden">
        Xem các bước phân tích
        <ChevronDown size={16} aria-hidden="true" className="shrink-0 text-muted-foreground motion-safe:transition-transform group-open/steps:rotate-180" />
      </summary>
      <div className="border-t border-border/70 p-3 sm:p-4"><WorkflowStages progress="complete" /></div>
    </details>
  );
}

export function AnalysisMethod() {
  return (
    <details className="group/method rounded-xl border border-border/80 bg-card">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-xl px-4 py-3 text-sm font-semibold focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-orange [&::-webkit-details-marker]:hidden">
        Thuật toán tính điểm như thế nào?
        <ChevronDown size={16} aria-hidden="true" className="shrink-0 text-muted-foreground motion-safe:transition-transform group-open/method:rotate-180" />
      </summary>
      <dl className="grid gap-4 border-t border-border/70 px-4 py-4 text-sm leading-relaxed sm:grid-cols-2 sm:gap-6">
        <div className="space-y-1">
          <dt className="font-semibold">Điểm phù hợp CV–JD</dt>
          <dd className="text-muted-foreground">SBERT biểu diễn kỹ năng theo ngữ nghĩa. Mạng nơ-ron đồ thị (GNN) dùng các liên kết giữa kỹ năng và tài liệu để dự đoán điểm phù hợp. Giao diện hiển thị điểm trên thang 0–100% khi mô hình trả về điểm hợp lệ.</dd>
        </div>
        <div className="space-y-1">
          <dt className="font-semibold">Mức ưu tiên của từng kỹ năng</dt>
          <dd className="text-muted-foreground">Mức ưu tiên = trọng số kỹ năng trong JD × (mức yêu cầu ÷ 5) × độ thiếu hụt đã chuẩn hóa. Với kỹ năng liên quan, hệ thống điều chỉnh năng lực ước tính theo độ tương đồng trước khi tính phần thiếu hụt.</dd>
        </div>
      </dl>
    </details>
  );
}

export function AnalysisWorkflow({ progress, accepted }: { progress: AnalysisProgress; accepted: boolean }) {
  const activeStepLabels = stages.find(stage => stage.id === progress.phase)?.steps
    .filter(step => step.id === progress.step).map(step => step.label);
  return (
    <section aria-labelledby="analysis-workflow-title" className="overflow-hidden rounded-2xl border border-border bg-card shadow-card-nested">
      <header className="flex items-start gap-3 border-b border-border/70 p-4 sm:gap-4 sm:p-6">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-tertiary-container text-tertiary-container-foreground">
          <Workflow size={22} aria-hidden="true" />
        </span>
        <div className="min-w-0 space-y-1">
          <h2 id="analysis-workflow-title" className="text-lg font-bold tracking-tight sm:text-xl">Quy trình phân tích CV và JD</h2>
          <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
            <LoaderCircle size={14} aria-hidden="true" className="shrink-0 text-brand-orange motion-safe:animate-spin" />
            {progressText[progress.phase]}
            {activeStepLabels?.length ? <span className="sr-only">. {activeStepLabels.join('. ')}</span> : null}
          </p>
        </div>
      </header>
      <div className="p-4 sm:p-6"><WorkflowStages progress={progress} /></div>
      <footer className="space-y-3 border-t border-border/70 bg-muted/25 p-4 sm:px-6">
        <AnalysisMethod />
        {accepted && <p className="text-sm text-muted-foreground">Đã nhận hồ sơ. Bạn có thể đóng trang và quay lại xem kết quả.</p>}
      </footer>
    </section>
  );
}

