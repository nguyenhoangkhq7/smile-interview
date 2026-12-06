import { isAxiosError } from 'axios';
import axiosClient from '@/lib/axiosClient';
import type { EligibilityReport } from './eligibility';
import { useAuthStore } from '@/store/authStore';

export type DocumentField = 'cv' | 'jd';

export function documentUploadError(error: unknown) {
  if (!isAxiosError<{ field?: DocumentField; message?: string; errorCode?: string }>(error) || !error.response) return null;
  const { status, data } = error.response;
  const { field, message, errorCode } = data ?? {};
  if (status !== 422 && !(status === 503 && errorCode === 'DOCUMENT_CLASSIFICATION_UNAVAILABLE')) return null;
  return (field === 'cv' || field === 'jd') && message ? { field, message } : null;
}

export type SemanticAlignment = 'MATCH' | 'PARTIAL' | 'MISSING';

export interface JobTask {
  task_id: string;
  evidence_spans: string[];
  required_level: number;
  requirement_kind: 'REQUIRED' | 'OPTIONAL' | 'UNSPECIFIED';
  level_basis: 'EXPLICIT' | 'INFERRED' | 'FALLBACK';
  cv_review?: {
    status: 'SUPPORTED' | 'PARTIAL' | 'NEEDS_VERIFICATION' | 'UNAVAILABLE';
    evidence: { kind: 'DEMONSTRATED' | 'LIMITATION'; statement: string; cv_quote: string }[];
    needs_verification: string[];
  };
}

export interface SkillGapResult {
  jd_skill_id: string;
  jd_skill_name?: string | null;
  matched_cv_skill_name?: string | null;
  jd_evidence_spans?: string[];
  semantic_alignment: SemanticAlignment;
  matched_cv_skill_id?: string | null;
  priority: number;
  importance_weight: number;
  required_proficiency: number;
  cv_evidence_spans: string[];
  context_job?: string | null;
  job_tasks?: JobTask[];
}

export interface ExtractedCvSkill {
  skill_id: string;
  skill_name?: string | null;
  type: 'explicit' | 'implicit';
  evidence_spans: string[];
}

export interface SkillGapReport {
  source_checks?: { topic: string; jd_quote: string; cv_quote?: string | null;
    status: 'CV_EVIDENCE' | 'TRANSFERABLE' | 'NEEDS_VERIFICATION' }[];
  eligibility?: EligibilityReport | null;
  cv_skills?: ExtractedCvSkill[] | null;
  matching_score?: number | null;
  scoring?: { method?: 'GNN' | 'WEIGHTED_COVERAGE' | null } | null;
  degraded: boolean;
}

export interface AnalyzeWithReportResponse {
  analysis_id: string;
  skills: SkillGapResult[];
  report: SkillGapReport;
}

export interface AbductiveReasoning {
  surprising_fact_C: string;
  hypothesis_A: string;
}

export interface SkillAuditReportItem {
  jd_skill_id: string;
  matched_cv_skill_id?: string | null;
  suggested_strategy: string;
  initial_cv_proficiency: number;
  verified_proficiency: number;
  required_jd_proficiency: number;
  verified_skill_gap: number;
  map_rubric_level: 'Low' | 'Med' | 'High' | string;
  is_verified: boolean;
  verification_reason?: string | null;
  local_turns_spent: number;
  judge_justifications: string[];
  primary_slot_value?: string | null;
  consolidated_finding?: string | null;
}

export interface TurnLogItem {
  turn: number;
  local_turn: number;
  skill_id: string;
  target_slot_id: string;
  abductive_reasoning: AbductiveReasoning;
  question: string;
  candidate_response?: string | null;
  extracted_slot_value?: string | null;
  reflective_insight?: string | null;
  skill_verified_after_turn: boolean;
  verification_reason?: string | null;
}

export interface HITLReportResponse {
  session_id: string;
  is_finished: boolean;
  termination_reason?: string | null;
  total_turns: number;
  total_initial_primary_skills: number;
  verified_primary_skills: number;
  completion_rate: number;
  evaluated_skills: SkillAuditReportItem[];
  turn_audit_trail: TurnLogItem[];
  markdown_summary: string;
}

export interface IngestResponse {
  profileId: string;
  success: boolean;
  cvFilename?: string;
  jdFilename?: string;
  cvTextLength?: number;
  jdTextLength?: number;
}

function getAuthHeaders(includeJsonContentType = false): Record<string, string> {
  const headers: Record<string, string> = {};
  if (includeJsonContentType) {
    headers['Content-Type'] = 'application/json';
  }
  const token = useAuthStore.getState().token;
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

export type AnalysisPhase = 'submitting' | 'restoring' | 'queued' | 'running' | 'matching' | 'skill-gaps';
export type AnalysisProgress = { phase: AnalysisPhase; step?: string | null };

interface AnalysisJob {
  job_id: string;
  status: 'PENDING' | 'RUNNING' | 'SUCCEEDED' | 'FAILED';
  phase?: 'MATCHING' | 'SKILL_GAPS' | null;
  step?: string | null;
  result: AnalyzeWithReportResponse | null;
}

interface AnalysisOptions {
  forceRefresh: boolean;
  signal: AbortSignal;
  previousJob?: string;
  onAccepted: (id: string) => void;
  onProgress: (progress: AnalysisProgress) => void;
}

function jobProgress(job: AnalysisJob): AnalysisProgress {
  if (job.status === 'PENDING') return { phase: 'queued' };
  if (job.phase === 'MATCHING') return { phase: 'matching', step: job.step };
  if (job.phase === 'SKILL_GAPS') return { phase: 'skill-gaps', step: job.step };
  return { phase: 'running' };
}

export const cvJdMatchingService = {
  async validateDocument(file: File, field: DocumentField, signal: AbortSignal): Promise<void> {
    const form = new FormData();
    form.append('kind', field.toUpperCase());
    form.append('file', file);
    await axiosClient.postForm('/api/v1/documents/validate', form, { signal, timeout: 30_000 });
  },

  async ingestCvJd(
    cvFile: File | null,
    jdFile: File | null,
    jdText: string | null,
    resumeId?: string | null,
    jdId?: string | null,
    roleTitle?: string | null
  ): Promise<IngestResponse> {
    const formData = new FormData();
    if (cvFile) formData.append('cvFile', cvFile);
    if (jdFile) formData.append('jdFile', jdFile);
    if (jdText) formData.append('jdText', jdText);
    if (resumeId) formData.append('resumeId', String(resumeId));
    if (jdId) formData.append('jdId', String(jdId));
    if (roleTitle) formData.append('roleTitle', roleTitle);

    const { data } = await axiosClient.post<IngestResponse>(
      '/api/v1/application-profiles/drafts',
      formData,
      {
        headers: {
          ...getAuthHeaders(false),
          'Content-Type': 'multipart/form-data',
        },
      }
    );
    return data;
  },

  async analyzeSkillGap(profileId: string, {
    forceRefresh, signal, onAccepted, onProgress, previousJob,
  }: AnalysisOptions): Promise<AnalyzeWithReportResponse> {
    const path = `/api/v1/application-profiles/${encodeURIComponent(profileId)}/analysis`;
    const options = { headers: getAuthHeaders(), signal };
    let jobId = previousJob;
    if (!jobId) {
      const { data } = await axiosClient.post<AnalysisJob | AnalyzeWithReportResponse>(
        path, null, { ...options, params: { forceRefresh } });
      if ('skills' in data) return data;
      jobId = data.job_id;
      onAccepted(jobId);
      onProgress(jobProgress(data));
    }
    while (!signal.aborted) {
      const { data } = await axiosClient.get<AnalysisJob>(`${path}/${encodeURIComponent(jobId)}`, options);
      if (data.status === 'SUCCEEDED' && data.result) return data.result;
      if (data.status !== 'PENDING' && data.status !== 'RUNNING')
        throw new Error('Phân tích chưa hoàn tất. Vui lòng thử lại.');
      onProgress(jobProgress(data));
      await new Promise(resolve => setTimeout(resolve, 1500));
    }
    throw new DOMException('Cancelled', 'AbortError');
  },

};

