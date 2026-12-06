import axiosClient from '@/lib/axiosClient';
import { INTERVIEW_PRESETS, type InterviewPreset } from '@/lib/interviewPresets';
import type { InterviewLimits, InterviewStartConfig } from './evidenceInterview';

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
  const max = Math.min(preset.questions, limits?.maxQuestions ?? 40);
  return {
    max_questions: max,
    duration_seconds: Math.min(preset.minutes, Math.floor((limits?.durationSeconds ?? 7200) / 60)) * 60,
    max_questions_per_objective: Math.min(8, max, limits?.maxQuestionsPerObjective ?? 40),
    interaction_mode: 'TEXT',
    session_purpose: 'ASSESSMENT',
    focused_question_mode: preset.focused_question_mode,
    include_behavioral_in_mixed: max >= 4 && preset.include_behavioral_in_mixed,
    include_mastered_skills: false,
  };
}

export function roundError(config: RoundConfig, limits: InterviewLimits): string {
  const valid = (n: number, max: number) => Number.isInteger(n) && n >= 1 && n <= max;
  if (!valid(config.max_questions, limits.maxQuestions)) return 'Số câu phải từ 1 đến ' + limits.maxQuestions + '.';
  const minutes = Math.floor(limits.durationSeconds / 60);
  if (!valid(config.duration_seconds / 60, minutes)) return 'Thời lượng phải từ 1 đến ' + minutes + ' phút.';
  const perGoal = Math.min(config.max_questions, limits.maxQuestionsPerObjective);
  if (!valid(config.max_questions_per_objective, perGoal)) return 'Số câu trên mỗi mục tiêu phải từ 1 đến ' + perGoal + '.';
  if (config.interaction_mode === 'VOICE' && !limits.voiceEnabled) return 'Hệ thống đang tắt phỏng vấn giọng nói.';
  return '';
}
