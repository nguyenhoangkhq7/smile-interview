import { Award } from 'lucide-react';
import { pair } from '@/lib/interviewAxes';
import { assessmentLabel, terminationLabel } from './sessionDisplay';
import type { InterviewDetail } from './types';

export default function InterviewEvaluation({ report }: { report: InterviewDetail['report'] }) {
  const objectives = report?.objectives ?? [];
  const achieved = objectives.filter(({ assessment }) => assessment === 'DEMONSTRATED_AT_TARGET'
    || assessment === 'DEMONSTRATED_ABOVE_TARGET').length;
  const reason = terminationLabel(report?.terminationReason);

  return (
    <section className="space-y-4 rounded-xl bg-surface p-5 shadow-card-nested">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-semibold"><Award className="size-5 text-orange-soft-text" /> Kết quả đánh giá năng lực</h2>
        {objectives.length > 0 && <span className="rounded-full bg-emerald-soft px-2 py-1 text-xs text-emerald-soft-text">
          {achieved}/{objectives.length} đạt yêu cầu
        </span>}
      </div>
      {reason && <p className="text-sm text-text-secondary">{reason}</p>}
      {report?.overallScore != null && <p className="text-sm font-semibold">Mức độ sẵn sàng {report.overallScore}%</p>}
      {report?.feedback && <p className="whitespace-pre-wrap break-words text-sm">{report.feedback}</p>}
      {objectives.map((objective, index) => (
        <div key={index} className="space-y-1.5 rounded-lg bg-recessed p-3 text-sm">
          <h3 className="font-semibold">{objective.skill}</h3>
          {objective.assessment && <p className="text-xs font-medium text-status-info">
            {assessmentLabel(objective.assessment)}
          </p>}
          {objective.claim && <p className="break-words">{objective.claim}</p>}
          {pair(objective.targetDepth, objective.targetDifficulty) && (
            <p className="text-xs font-medium">Mục tiêu · {pair(objective.targetDepth, objective.targetDifficulty)}</p>
          )}
          {objective.strengths.length > 0 && (
            <div className="space-y-1 pt-1">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-emerald-soft-text">
                Điểm mạnh
              </p>
              {objective.strengths.map((entry, item) => (
                <p key={item} className="break-words text-xs text-text-primary">
                  • {entry}
                </p>
              ))}
            </div>
          )}
          {objective.weaknesses.length > 0 && (
            <div className="space-y-1 pt-1">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-orange-soft-text">
                Cần cải thiện
              </p>
              {objective.weaknesses.map((entry, item) => (
                <p key={item} className="break-words text-xs text-text-secondary">
                  • {entry}
                </p>
              ))}
            </div>
          )}
        </div>
      ))}
      {!objectives.length && report?.overallScore == null && !report?.feedback
        && <p className="text-sm text-text-secondary">Chưa có kết quả đánh giá được lưu.</p>}
    </section>
  );
}
