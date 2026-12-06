import { ChevronDown, Circle, CircleAlert, CircleCheck, CircleMinus, CircleQuestionMark, LoaderCircle, Workflow } from 'lucide-react';
import { isCvJdMatchingScore } from '@/components/features/applications/applicationUi';
import type { AnalysisPhase, AnalysisProgress, SkillGapReport } from '@/services/cvJdMatching';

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
      { id: 'SCORE_MATCH', label: 'Tính điểm phù hợp bằng GNN' },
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
type StageStatus = 'complete' | 'active' | 'pending' | 'unknown';
type GnnStatus = 'complete' | 'unconfirmed' | 'skipped' | 'unavailable';

const stepStates = {
  complete: { icon: CircleCheck, label: 'Đã hoàn tất' },
  active: { icon: LoaderCircle, label: 'Đang xử lý' },
  pending: { icon: Circle, label: 'Chờ thực hiện' },
  unknown: { icon: Circle, label: 'Chưa có trạng thái chi tiết' },
  unconfirmed: { icon: CircleQuestionMark, label: 'Chưa có xác nhận từ báo cáo' },
  skipped: { icon: CircleMinus, label: 'Đã bỏ qua' },
  unavailable: { icon: CircleAlert, label: 'Chưa có điểm từ mô hình' },
};

function getGnnStatus(report?: SkillGapReport): GnnStatus {
  const method = report?.scoring?.method;
  if (method === 'WEIGHTED_COVERAGE') return 'skipped';
  if (method !== 'GNN') return 'unconfirmed';
  return isCvJdMatchingScore(report?.matching_score) ? 'complete' : 'unavailable';
}

function StageChecklist({ stage, status, step, gnnStatus }: {
  stage: WorkflowStage;
  status: StageStatus;
  step?: string | null;
  gnnStatus: GnnStatus;
}) {
  const extractionReady = status === 'active' && stage.id === 'matching' && step === 'EXTRACTION_READY';
  const currentStep = extractionReady ? 'EXTRACT_SKILLS' : step;
  const activeIndex = status === 'active' ? stage.steps.findIndex(item => item.id === currentStep) : -1;
  const completedCount = extractionReady ? activeIndex + 1 : activeIndex;
  const waiting = status === 'unknown' || (status === 'active' && activeIndex < 0) ? 'unknown' : 'pending';

  return (
    <section aria-label={stage.title} className={`rounded-xl border p-3 sm:p-4 ${status === 'active' ? 'border-brand-orange/35' : 'border-border/75'}`}>
      <p className="text-xs font-medium text-muted-foreground">{stage.module}</p>
      <h3 className="mt-1 text-base font-semibold">{stage.title}</h3>
      {'note' in stage && <p className="mt-0.5 text-xs text-muted-foreground">{stage.note}</p>}
      <ol className="mt-3 space-y-0.5">
        {stage.steps.map(({ id, label }, index) => {
          const active = status === 'active' && !extractionReady && id === step;
          const passed = status === 'complete' || index < completedCount;
          const state = passed ? (id === 'SCORE_MATCH' ? gnnStatus : 'complete') : active ? 'active' : waiting;
          const { icon: Icon, label: stateLabel } = stepStates[state];
          const showState = id === 'SCORE_MATCH' && passed && state !== 'complete';

          return (
            <li key={label} aria-current={active && index === activeIndex ? 'step' : undefined}
              className={`flex min-h-9 items-start gap-2.5 rounded-md px-2 py-2 text-sm leading-5 ${active ? 'bg-tertiary-container font-medium text-tertiary-container-foreground' : 'text-muted-foreground'}`}>
              <Icon size={16} aria-hidden="true" className={`mt-0.5 shrink-0 ${state === 'complete' ? 'text-primary' : active ? 'motion-safe:animate-spin' : 'text-muted-foreground/60'}`} />
              <span>{label}<span className={showState ? 'block text-xs' : 'sr-only'}>{showState ? ' ' : '. '}{stateLabel}</span></span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function WorkflowStages({ progress, report }: { progress: AnalysisProgress | 'complete'; report?: SkillGapReport }) {
  const phase = progress === 'complete' ? 'complete' : progress.phase;
  const step = progress === 'complete' ? undefined : progress.step;
  const activeIndex = stages.findIndex(stage => stage.id === phase);
  const fallback = phase === 'running' || phase === 'restoring' ? 'unknown' : 'pending';
  const gnnStatus = getGnnStatus(report);

  return <div className="grid items-start gap-3 md:grid-cols-2">
    {stages.map((stage, index) => (
      <StageChecklist key={stage.id} stage={stage} step={step} gnnStatus={gnnStatus}
        status={phase === 'complete' || index < activeIndex ? 'complete' : index === activeIndex ? 'active' : fallback} />
    ))}
  </div>;
}

export function CompletedAnalysisSteps({ report }: { report: SkillGapReport }) {
  return (
    <details className="group/steps rounded-xl border border-border/80 bg-card">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-xl px-4 py-3 text-sm font-semibold focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-orange [&::-webkit-details-marker]:hidden">
        Xem các bước phân tích
        <ChevronDown size={16} aria-hidden="true" className="shrink-0 text-muted-foreground motion-safe:transition-transform group-open/steps:rotate-180" />
      </summary>
      <div className="border-t border-border/70 p-3 sm:p-4"><WorkflowStages progress="complete" report={report} /></div>
    </details>
  );
}

function matchingScoreDescription(report?: SkillGapReport) {
  if (!report) return 'Cách tính điểm sẽ hiển thị khi có báo cáo.';
  if (report.scoring?.method === 'WEIGHTED_COVERAGE') {
    return 'Điểm là trung bình có trọng số theo JD của mức đáp ứng từng kỹ năng. Mức đáp ứng bằng hệ số đối sánh nhân với tỷ lệ năng lực ước tính so với mức yêu cầu, giới hạn tỷ lệ ở 100%. Nếu tất cả trọng số bằng 0, các kỹ năng được tính ngang nhau.';
  }
  if (report.scoring?.method === 'GNN') {
    return isCvJdMatchingScore(report.matching_score)
      ? 'SBERT biểu diễn kỹ năng theo ngữ nghĩa. Mạng nơ-ron đồ thị (GNN) dùng các liên kết giữa kỹ năng và tài liệu để dự đoán điểm phù hợp. Giao diện hiển thị điểm trên thang 0–100%.'
      : 'Lần phân tích này dùng chế độ GNN. Báo cáo chưa có điểm hợp lệ từ mô hình.';
  }
  return 'Báo cáo này chưa ghi nhận phương pháp tính điểm.';
}

export function AnalysisMethod({ report }: { report?: SkillGapReport }) {
  return (
    <details className="group/method rounded-xl border border-border/80 bg-card">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-xl px-4 py-3 text-sm font-semibold focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-orange [&::-webkit-details-marker]:hidden">
        Thuật toán tính điểm như thế nào?
        <ChevronDown size={16} aria-hidden="true" className="shrink-0 text-muted-foreground motion-safe:transition-transform group-open/method:rotate-180" />
      </summary>
      <dl className="grid gap-4 border-t border-border/70 px-4 py-4 text-sm leading-relaxed sm:grid-cols-2 sm:gap-6">
        <div className="space-y-1">
          <dt className="font-semibold">Điểm phù hợp CV–JD</dt>
          <dd className="text-muted-foreground">{matchingScoreDescription(report)}</dd>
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
  const extractionReady = progress.phase === 'matching' && progress.step === 'EXTRACTION_READY';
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
            {extractionReady ? 'Đã trích xuất kỹ năng từ CV và JD' : progressText[progress.phase]}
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

