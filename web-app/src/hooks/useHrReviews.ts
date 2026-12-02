import { create } from 'zustand';
import type { Decision, Finding } from '@/components/features/hr/data/review';

interface Review {
  findings: Partial<Record<string, Finding>>;
  assignee: string;
  decision?: { value: Decision; reason: string };
}

interface Reviews {
  byCandidate: Partial<Record<string, Review>>;
  setFinding: (candidateId: string, requirementId: string, finding?: Finding) => void;
  assign: (candidateId: string, assignee: string) => void;
  decide: (candidateId: string, value: Decision, reason: string) => void;
}

const empty: Review = { findings: {}, assignee: '' };

export const useHrReviews = create<Reviews>(set => {
  function update(candidateId: string, change: (review: Review) => Review) {
    set(({ byCandidate }) => ({
      byCandidate: {
        ...byCandidate,
        [candidateId]: change(byCandidate[candidateId] ?? empty),
      },
    }));
  }

  return {
    byCandidate: {},
    setFinding: (id, requirement, finding) => update(id, review => ({
      ...review, findings: { ...review.findings, [requirement]: finding },
    })),
    assign: (id, assignee) => update(id, review => ({ ...review, assignee })),
    decide: (id, value, reason) => update(id, review => ({ ...review, decision: { value, reason } })),
  };
});

export function useHrReview(candidateId: string) {
  return useHrReviews(state => state.byCandidate[candidateId] ?? empty);
}

export function needsInterview(finding: Finding | undefined, suggested: boolean) {
  if (finding) return finding === 'Cần xác minh';
  return suggested;
}
