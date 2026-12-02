import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { usePracticeRequest } from '@/hooks/usePracticeProfiles';
import { hrCases, type Decision, type HrDetail } from '@/services/hrCases';
import { decisionLabels, RequestError, selectClass } from './Present';
import styles from '../hr-workspace.module.css';

interface Props {
  detail: HrDetail;
  busy: boolean;
  assign: (id: string | null) => void;
  decide: (decision: Decision, reason: string) => void;
}
export function CaseDecision({ detail, busy, assign, decide }: Props) {
  const reviewers = usePracticeRequest(hrCases.reviewers);
  const [decision, setDecision] = useState<Decision | ''>(detail.decision?.decision ?? '');
  const [reason, setReason] = useState(detail.decision?.reason ?? '');
  return <section className={styles.panel + ' space-y-4'}>
    <h2 className={styles.sectionTitle}>Phân công và quyết định</h2>
    {reviewers.state.status === 'error' ? <RequestError title="Chưa tải được danh sách HR." retry={reviewers.retry} /> :
      <label className={styles.field}>Người phụ trách
        <select className={selectClass} value={detail.item.assignee?.id ?? ''} disabled={busy || reviewers.state.status !== 'ready'}
          onChange={event => assign(event.target.value || null)}>
          <option value="">Chưa phân công</option>
          {reviewers.state.status === 'ready' && reviewers.state.data.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          {detail.item.assignee && reviewers.state.status === 'ready' && !reviewers.state.data.some(item => item.id === detail.item.assignee?.id) &&
            <option value={detail.item.assignee.id} disabled>{detail.item.assignee.name} · Không khả dụng</option>}
        </select>
      </label>}
    <form className="space-y-3 border-t pt-4" onSubmit={event => {
      event.preventDefault();
      if (decision && reason.trim()) decide(decision, reason.trim());
    }}>
      <label className={styles.field}>Quyết định tuyển dụng
        <select className={selectClass} disabled={busy} required value={decision} onChange={event => setDecision(event.target.value as Decision | '')}>
          <option value="">Chọn quyết định</option>
          {Object.entries(decisionLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>
      <label className={styles.field}>Lý do<Textarea value={reason} maxLength={1000} required
        disabled={busy} onChange={event => setReason(event.target.value)} /></label>
      <Button className="w-full" type="submit" disabled={busy || !decision || !reason.trim()}>Lưu quyết định</Button>
    </form>
    {detail.decision && <p className="text-sm text-muted-foreground">Đã lưu {decisionLabels[detail.decision.decision]}
      {detail.decision.reviewer && ' · ' + detail.decision.reviewer}</p>}
  </section>;
}
