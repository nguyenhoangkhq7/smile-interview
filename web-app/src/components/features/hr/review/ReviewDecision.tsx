import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { decisions, interviewExcerpts, reviewers, type Decision } from '../data/review';
import { useHrReview, useHrReviews } from '@/hooks/useHrReviews';

export function ReviewDecision({ candidateId }: { candidateId: string }) {
  const review = useHrReview(candidateId);
  const assign = useHrReviews(state => state.assign);
  const decide = useHrReviews(state => state.decide);
  const [decision, setDecision] = useState<Decision | ''>(review.decision?.value ?? '');
  const [reason, setReason] = useState(review.decision?.reason ?? '');
  const excerpt = interviewExcerpts[candidateId];
  return <section aria-labelledby="decision-title" className="space-y-4 rounded-xl border bg-card p-4 sm:p-5">
    <h3 id="decision-title" className="text-lg font-semibold">Phân công và quyết định</h3>
    <label className="grid max-w-md gap-1.5 text-sm">Người phụ trách
      <select className="h-10 min-w-0 rounded-lg border bg-background px-3" value={review.assignee}
        onChange={event => assign(candidateId, event.target.value)}>
        <option value="">Chưa phân công</option>
        {reviewers.map(person => <option key={person}>{person}</option>)}
      </select>
    </label>
    {excerpt ? <details className="space-y-2 rounded-lg border bg-muted/30 p-3 text-sm">
      <summary className="cursor-pointer font-medium">Bằng chứng phỏng vấn mẫu · {excerpt.assessment}</summary>
      <p>{excerpt.question}</p><blockquote className="border-l-2 pl-3">“{excerpt.answer}”</blockquote>
      <p className="text-muted-foreground">Tiêu chí: {excerpt.criterion}</p>
    </details> : <p className="text-sm text-muted-foreground">Hồ sơ mẫu này chưa có câu trả lời phỏng vấn.</p>}
    <form className="grid gap-3" onSubmit={event => {
      event.preventDefault();
      if (decision && reason.trim()) decide(candidateId, decision, reason.trim());
    }}>
      <label className="grid max-w-md gap-1.5 text-sm">Quyết định tuyển dụng
        <select className="h-10 min-w-0 rounded-lg border bg-background px-3" value={decision} required
          onChange={event => setDecision(decisions.find(item => item === event.target.value) ?? '')}>
          <option value="">Chọn quyết định</option>
          {decisions.map(item => <option key={item}>{item}</option>)}
        </select>
      </label>
      <label className="grid gap-1.5 text-sm">Lý do<Textarea value={reason} maxLength={600} required
        onChange={event => setReason(event.target.value)} /></label>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={!decision || !reason.trim()}>Lưu quyết định</Button>
        <p role="status" className="text-sm text-muted-foreground">{review.decision && 'Đã lưu: ' + review.decision.value}</p>
      </div>
    </form>
  </section>;
}
