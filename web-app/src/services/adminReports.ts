import axiosClient from '@/lib/axiosClient';
import type { TimeRangeKey } from '@/components/features/admin/types';

const baseURL = '/';
const path = '/api/admin/reports';

export interface FunnelStep {
  key: string;
  label: string;
  users: number;
  conversionRate: number | null;
}

export interface ScoreBucket {
  label: string;
  count: number;
  percentage: number;
}

export interface ReadinessImpact {
  avgReadiness: number | null;
  scoredSessions: number;
  retakeProfiles: number;
  firstAttemptAvg: number | null;
  latestAttemptAvg: number | null;
  avgDelta: number | null;
  improvedProfiles: number;
  histogram: ScoreBucket[];
}

export interface SkillDrillStat {
  skill: string;
  attempts: number;
  submitted: number;
  accuracyRate: number | null;
}

export interface DrillInsights {
  totalAttempts: number;
  submittedAttempts: number;
  gradedAttempts: number;
  accuracyRate: number | null;
  publishedQuestions: number;
  studyTasksTotal: number;
  studyTasksDone: number;
  taskCompletionRate: number | null;
  topSkills: SkillDrillStat[];
}

export interface HrStageScore {
  stage: string;
  label: string;
  count: number;
  avgScore: number | null;
}

export interface ModeComparison {
  mode: 'TEXT' | 'VOICE';
  sessions: number;
  completed: number;
  completionRate: number | null;
  avgReadiness: number | null;
  avgDurationSeconds: number | null;
}

export interface QualityStats {
  hrEvaluations: number;
  avgHrScore: number | null;
  avgDurationSeconds: number | null;
  hrStageScores: HrStageScore[];
  modeComparison: ModeComparison[];
}

export interface FailureStat {
  code: string;
  count: number;
  percentage: number;
}

export interface AiSlaStats {
  totalJobs: number;
  succeededJobs: number;
  failedJobs: number;
  degradedJobs: number;
  successRate: number | null;
  degradedRate: number | null;
  avgProcessingSeconds: number | null;
  p95ProcessingSeconds: number | null;
  failureCodes: FailureStat[];
}

export interface AdminReportData {
  range: TimeRangeKey;
  generatedAt: string;
  funnel: FunnelStep[];
  readiness: ReadinessImpact;
  drills: DrillInsights;
  quality: QualityStats;
  aiSla: AiSlaStats;
}

export const adminReports = {
  async load(range: TimeRangeKey, signal?: AbortSignal) {
    return (await axiosClient.get<AdminReportData>(path, { baseURL, signal, params: { range } })).data;
  },
  async exportCsv(range: TimeRangeKey) {
    return (
      await axiosClient.get<Blob>(path + '/export', {
        baseURL,
        responseType: 'blob',
        params: { range },
      })
    ).data;
  },
};
