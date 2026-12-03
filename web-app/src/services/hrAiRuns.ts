import axiosClient from '@/lib/axiosClient';

export type AiRunKind = 'ANALYSIS' | 'INTERVIEW';

export interface AiRun {
  id: string;
  status: string;
  startedAt: string | null;
  finishedAt: string | null;
  attemptNumber: number | null;
}

export interface ExtractedSkill {
  skill_id: string;
  skill_name: string | null;
  type: string;
  confidence: number | null;
  evidence_spans: string[];
}

interface SkillGap {
  job_tasks?: { evidence_spans?: string[] }[];
  jd_skill_id: string;
  jd_skill_name: string | null;
  matched_cv_skill_name: string | null;
  semantic_alignment: string;
  required_proficiency: number;
  importance_weight: number;
  priority: number;
  cv_evidence_spans?: string[];
  jd_evidence_spans?: string[];
}

interface SkillGapMetrics {
  estimated?: number;
  similarity?: number;
  transfer?: number;
  coverage?: number;
  gap?: number;
}

export interface AiAnalysis {
  cvSkills: ExtractedSkill[] | null;
  jdSkills: ExtractedSkill[] | null;
  gaps: SkillGap[] | null;
  scoring: { method: string; skills?: Record<string, SkillGapMetrics> } | null;
  matchingScore: number | null;
  degraded: boolean | null;
}

export interface GeneratedQuestion {
  id: string;
  number: number;
  text: string;
  mode: string | null;
  depth: number | null;
  objective: string | null;
  generatedAt: string;
}

interface AiRunResult {
  analysis: AiAnalysis | null;
  questions: GeneratedQuestion[] | null;
}

const path = (profileId: string) => '/api/hr/cases/' + encodeURIComponent(profileId) + '/ai-runs';

export const hrAiRuns = {
  async list(profileId: string, kind: AiRunKind, page: number, signal: AbortSignal) {
    return (await axiosClient.get<{ items: AiRun[]; hasMore: boolean }>(path(profileId), {
      baseURL: '/', params: { kind, page }, signal,
    })).data;
  },
  async result(profileId: string, runId: string, kind: AiRunKind, signal: AbortSignal) {
    return (await axiosClient.get<AiRunResult>(path(profileId) + '/' + encodeURIComponent(runId), {
      baseURL: '/', params: { kind }, signal,
    })).data;
  },
};
