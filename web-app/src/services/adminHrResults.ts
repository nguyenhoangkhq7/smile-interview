import axiosClient from '@/lib/axiosClient';

const baseURL = '/';
const path = '/api/admin/hr-results';

export type HrStageKey =
  | 'SKILL_EXTRACTION'
  | 'SKILL_GAP'
  | 'QUESTION_GENERATION'
  | 'INTERVIEW_PERFORMANCE';

export interface StageAverage {
  stage: HrStageKey | string;
  count: number;
  avgScore: number | null;
}

export interface HrResultsSummary {
  totalEvaluations: number;
  evaluatedProfiles: number;
  overallAvgScore: number | null;
  stageAverages: StageAverage[];
  systemPresets: number;
  customPresets: number;
  hrDrillsTotal: number;
  hrDrillsPublished: number;
}

export interface HrStageEvaluationItem {
  id: string;
  profileId: string;
  profileTitle: string;
  roleTitle: string;
  company: string | null;
  candidateName: string;
  candidateEmail: string | null;
  stage: HrStageKey | string;
  score: number;
  comment: string;
  reviewerName: string;
  reviewerEmail: string | null;
  reviewedAt: string | null;
}

export interface HrInterviewPresetItem {
  presetKey: string;
  label: string;
  custom: boolean;
  revision: number;
  interactionMode: string;
  sessionPurpose: string;
  focusedQuestionMode: string | null;
  maxQuestions: number;
  durationSeconds: number;
  maxQuestionsPerObjective: number;
  includeMasteredSkills: boolean;
  includeBehavioralInMixed: boolean;
}

export interface HrDrillItem {
  id: number;
  skill: string;
  objective: string;
  kind: string;
  published: boolean;
  revision: number;
  choiceA: string | null;
  choiceB: string | null;
  choiceC: string | null;
  choiceD: string | null;
  correctIndex: number | null;
  explanation: string | null;
  ownerName: string;
  ownerEmail: string | null;
  attempts: number;
}

export interface AdminHrResultsData {
  generatedAt: string;
  summary: HrResultsSummary;
  evaluations: HrStageEvaluationItem[];
  presets: HrInterviewPresetItem[];
  hrDrills: HrDrillItem[];
}

export const adminHrResults = {
  async load(signal?: AbortSignal) {
    return (await axiosClient.get<AdminHrResultsData>(path, { baseURL, signal })).data;
  },
  async exportEvaluationsCsv() {
    return (
      await axiosClient.get<Blob>(path + '/export', {
        baseURL,
        responseType: 'blob',
      })
    ).data;
  },
};
