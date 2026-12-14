import type { JobTask } from '@/services/cvJdMatching';
import { cvReviewSummary } from './cvEvidenceDisplay';

interface CvImprovementProps {
  tasks: JobTask[];
  skillName?: string;
}

export function CvImprovement({ tasks, skillName }: CvImprovementProps) {
  const { demonstrated, limitations, edits, supported, unavailable } = cvReviewSummary(tasks);
  const needsGuidance = edits.some(edit => !edit.suggestion);
  return (
    <section className="mt-3 space-y-2 border-t pt-3 text-sm leading-6 wrap-anywhere">
      <h4 className="font-semibold">Gợi ý cải thiện CV</h4>
      {demonstrated.length > 0 && <div>
        <p className="text-xs font-semibold text-muted-foreground">CV đã thể hiện</p>
        {demonstrated.map(item => <p key={item}>{item}</p>)}
      </div>}
      {limitations.map(({ statement, quote }) => <div key={statement}>
        <p className="text-xs font-semibold text-muted-foreground">Phạm vi kinh nghiệm đã nêu</p>
        <p>{statement}</p>
        <blockquote className="border-l-2 pl-3 text-xs text-muted-foreground">“{quote}”</blockquote>
      </div>)}
      {supported && <p>CV đã có căn cứ cho các nhiệm vụ được đối chiếu. Bạn có thể giữ nguyên phần này.</p>}
      {edits.length > 0 && <div className="space-y-2">
        <h5 className="text-xs font-semibold text-muted-foreground">Nội dung cần làm rõ</h5>
        {edits.map(({ points, suggestion }) => <div key={points[0] ?? suggestion} className="space-y-1.5">
          {points.map(point => <p key={point}>{point}</p>)}
          {suggestion && <p className="rounded-lg bg-emerald-soft px-3 py-2 text-emerald-soft-text">{suggestion}</p>}
        </div>)}
        {needsGuidance && <p>Nếu từng làm những phần việc trên, hãy bổ sung vào dự án liên quan việc bạn trực tiếp làm và kết quả có thể kiểm chứng.</p>}
      </div>}
      {(unavailable || !tasks.length) && <p className="text-muted-foreground">
        {edits.length || demonstrated.length ? 'Một số nhiệm vụ chưa có kết quả đối chiếu.' : 'Chưa đủ dữ liệu để đề xuất chỉnh sửa cụ thể.'}
        {skillName && ` Hãy đối chiếu yêu cầu về ${skillName} với phần việc bạn đã mô tả trong CV.`}
      </p>}
    </section>
  );
}
