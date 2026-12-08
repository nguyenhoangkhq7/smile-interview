import axiosClient from '@/lib/axiosClient';
import { INTERVIEW_PRESETS, type InterviewPreset } from '@/lib/interviewPresets';
import type { InterviewLimits, InterviewStartConfig } from './evidenceInterview';

export const MIN_INTERVIEW_MINUTES = 10;
export const MIN_INTERVIEW_QUESTIONS = 3;

export interface RoundConfig extends InterviewStartConfig {
  max_questions_per_objective: number;
}

export interface PublishedRound {
  preset: string;
  label?: string | null;
  custom?: boolean;
  revision: number;
  config: RoundConfig;
}

const endpoint = '/api/v2/interview/presets';

export const interviewPresetsApi = {
  async list(signal?: AbortSignal) {
    return (await axiosClient.get<PublishedRound[]>(endpoint, { signal })).data;
  },
  async publish(preset: string, revision: number, config: RoundConfig, label?: string) {
    return (await axiosClient.put<PublishedRound>(
      endpoint + '/' + encodeURIComponent(preset),
      { revision, label, config },
    )).data;
  },
  async createCustom(label: string, config: RoundConfig, key?: string) {
    return (await axiosClient.post<PublishedRound>(endpoint, { label, key, config })).data;
  },
  async removeCustom(preset: string) {
    await axiosClient.delete(endpoint + '/' + encodeURIComponent(preset));
  },
};

export function defaultRound(preset: InterviewPreset = INTERVIEW_PRESETS[0], limits?: InterviewLimits): RoundConfig {
  const max = Math.max(MIN_INTERVIEW_QUESTIONS, Math.min(preset.questions, limits?.maxQuestions ?? 40));
  const minutes = Math.max(MIN_INTERVIEW_MINUTES, Math.min(preset.minutes, Math.floor((limits?.durationSeconds ?? 7200) / 60)));
  return {
    max_questions: max,
    duration_seconds: minutes * 60,
    max_questions_per_objective: Math.min(8, max, limits?.maxQuestionsPerObjective ?? 40),
    interaction_mode: 'TEXT',
    session_purpose: 'ASSESSMENT',
    focused_question_mode: preset.focused_question_mode,
    include_behavioral_in_mixed: false,
    include_mastered_skills: false,
  };
}

export function roundError(config: RoundConfig, limits: InterviewLimits): string {
  const valid = (n: number, min: number, max: number) => Number.isInteger(n) && n >= min && n <= max;
  if (!valid(config.max_questions, MIN_INTERVIEW_QUESTIONS, limits.maxQuestions)) {
    return 'Số câu phải từ ' + MIN_INTERVIEW_QUESTIONS + ' đến ' + limits.maxQuestions + '.';
  }
  const minutes = Math.floor(limits.durationSeconds / 60);
  if (!valid(config.duration_seconds / 60, MIN_INTERVIEW_MINUTES, minutes)) {
    return 'Thời lượng phải từ ' + MIN_INTERVIEW_MINUTES + ' đến ' + minutes + ' phút.';
  }
  const perGoal = Math.min(config.max_questions, limits.maxQuestionsPerObjective);
  if (!valid(config.max_questions_per_objective, 1, perGoal)) return 'Số câu trên mỗi mục tiêu phải từ 1 đến ' + perGoal + '.';
  if (config.interaction_mode === 'VOICE' && !limits.voiceEnabled) return 'Hệ thống đang tắt phỏng vấn giọng nói.';
  return '';
}
