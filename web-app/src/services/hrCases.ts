import axios from 'axios';
import axiosClient from '@/lib/axiosClient';

export type Finding = 'SUFFICIENT' | 'VERIFY' | 'REANALYZE';
export type HrStageKey = 'SKILL_EXTRACTION' | 'SKILL_GAP' | 'QUESTION_GENERATION' | 'INTERVIEW_PERFORMANCE';

export interface HrStageEvaluation {
  stage: HrStageKey;
  score: number;
  comment: string;
  reviewerName: string;
  reviewerEmail: string | null;
  reviewedAt: string | null;
}
export type Decision = 'NEXT_ROUND' | 'MORE_ASSESSMENT' | 'STOP';
export type QueueFilter = 'ALL' | 'OPEN' | 'DECIDED';
export type AnalysisStatus = 'WAITING' | 'PENDING' | 'RUNNING' | 'FAILED' | 'READY';
export interface HrAnalysis { status: AnalysisStatus; phase: string | null; step: string | null }

export interface Reviewer { id: string; name: string }
export interface HrCaseItem {
  id: string; candidate: string; position: string; company: string | null; matchingScore: number | null;
  sharedAt: string; assignee: Reviewer | null; decision: Decision | null;
  analysis: HrAnalysis;
}
export interface HrSkill {
  id: string; name: string; alignment: string; matchedSkill: string | null; required: number | null;
  weight: number | null; priority: number | null; estimated: number | null; similarity: number | null;
  transfer: number | null; gap: number | null; coverage: number | null; cvExcerpts: string[]; jdExcerpts: string[];
  finding: Finding | null;
}
export interface InterviewEvidence {
  skillId: string | null; question: string; excerpt: string; criterion: string;
  rationale: string | null; observation: string; performance: string;
}
export interface HrDetail {
  item: HrCaseItem;
  documents: { cvName: string; cvText: string; jdName: string; jdText: string };
  score: { method: string; degraded: boolean; weightTotal: number | null; weightedCoverage: number | null };
  skills: HrSkill[];
  interview: { attempt: number; readiness: number | null; weightedMet: number; weightedTotal: number; evidence: InterviewEvidence[] } | null;
  decision: { decision: Decision; reason: string; reviewer: string; decidedAt: string } | null;
}
export interface HrRule { skillId: string; required: number; weight: number; whenMissing: 'VERIFY' | 'NONE' }
export interface HrComparison {
  revision: number; appliedVersion: number; draftRules: HrRule[]; appliedCoverage: number | null; draftCoverage: number | null;
  skills: { id: string; name: string; applied: HrRule; draft: HrRule; appliedGap: number | null; draftGap: number | null;
    appliedPriority: number | null; draftPriority: number | null; appliedVerify: boolean; draftVerify: boolean }[];
}

const base = '/api/hr';
const casePath = (id: string) => base + '/cases/' + encodeURIComponent(id);
const sameOrigin = { baseURL: '/' };
export const hrCases = {
  async list(filter: QueueFilter, page: number, signal?: AbortSignal) {
    return (await axiosClient.get<{ items: HrCaseItem[]; total: number }>(base + '/cases', { ...sameOrigin, params: { filter, page }, signal })).data;
  },
  async reviewers(signal?: AbortSignal) {
    return (await axiosClient.get<Reviewer[]>(base + '/reviewers', { ...sameOrigin, signal })).data;
  },
  async detail(id: string, signal?: AbortSignal) {
    return (await axiosClient.get<HrDetail>(casePath(id), { ...sameOrigin, signal })).data;
  },
  async stageEvaluations(id: string, signal?: AbortSignal) {
    return (await axiosClient.get<HrStageEvaluation[]>(casePath(id) + '/stage-evaluations', { ...sameOrigin, signal })).data;
  },
  async saveStageEvaluation(id: string, body: { stage: HrStageKey; score: number; comment: string }) {
    return (await axiosClient.put<HrStageEvaluation[]>(casePath(id) + '/stage-evaluations', body, sameOrigin)).data;
  },
  async update(id: string, action: 'findings' | 'assignment' | 'decision',
    payload: { skillId: string; finding: Finding } | { reviewerId: string | null } | { decision: Decision; reason: string }) {
    return (await axiosClient.put<HrDetail>(casePath(id) + '/' + action, payload, sameOrigin)).data;
  },
  async criteria(id: string, signal?: AbortSignal) {
    return (await axiosClient.get<HrComparison>(casePath(id) + '/criteria', { ...sameOrigin, signal })).data;
  },
  async compare(id: string, rules: HrRule[]) {
    return (await axiosClient.post<HrComparison>(casePath(id) + '/comparison', { rules }, sameOrigin)).data;
  },
  async saveCriteria(id: string, rules: HrRule[], revision: number, apply: boolean) {
    return (await axiosClient.put<HrComparison>(casePath(id) + '/criteria', { rules, revision, apply }, sameOrigin)).data;
  },
};

export function hrApiError(error: unknown, fallback = 'Chưa thực hiện được thao tác. Vui lòng thử lại.'): string {
  if (axios.isAxiosError<{ message?: string }>(error)) {
    const serverMessage = error.response?.data?.message;
    if (typeof serverMessage === 'string' && serverMessage.trim()) return serverMessage;
    const status = error.response?.status;
    if (status === 403) return 'Bạn cần quyền HR để thực hiện thao tác này.';
    if (status === 404) return 'Không tìm thấy hồ sơ trong không gian hiệu chỉnh HR.';
    if (status === 409) return 'Dữ liệu vừa được cập nhật. Vui lòng tải lại trước khi lưu.';
    if (status === 422) return 'Dữ liệu không hợp lệ. Vui lòng kiểm tra lại các tham số.';
  }
  return fallback;
}
