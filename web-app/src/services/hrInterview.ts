import axiosClient from '@/lib/axiosClient';

export type InterviewTurnStatus = 'WAITING_FOR_ANSWER' | 'GRADING' | 'GRADED' | 'GRADING_FAILED' | 'UNASSESSED';

export interface InterviewTurnEvidence {
  criterion: string;
  observation: string;
  performance: string;
  excerpt: string;
  rationale: string | null;
}

export interface InterviewTurn {
  id: string;
  number: number;
  mode: string | null;
  question: string;
  answer: string | null;
  submittedCode: string | null;
  status: InterviewTurnStatus;
  feedback: string | null;
  codeChecks: { passed: number; total: number } | null;
  evidence: InterviewTurnEvidence[];
}

export interface InterviewSnapshot {
  revision: string;
  candidate: string;
  position: string;
  interview: {
    id: string;
    attempt: number;
    purpose: 'ASSESSMENT' | 'PRACTICE' | 'RECHECK';
    status: 'IN_PROGRESS' | 'COMPLETED' | 'STOPPED_EARLY' | 'CANCELLED';
    startedAt: string | null;
    endedAt: string | null;
    preparingQuestion: boolean;
    turns: InterviewTurn[];
  } | null;
}

export async function readHrInterview(profileId: string, revision: string | undefined, signal: AbortSignal) {
  const response = await axiosClient.get<InterviewSnapshot>(
    '/api/hr/cases/' + encodeURIComponent(profileId) + '/interview-monitor',
    { baseURL: '/', params: { revision }, signal, timeout: 10_000 },
  );
  return response.status === 204 ? null : response.data;
}
