import axios from 'axios';
import api from '@/lib/axiosClient';

export type DrillKind = 'LOG' | 'METRIC' | 'GUIDED' | 'QUIZ';
export type Scope = 'admin' | 'hr';
export type Verdict = 'PENDING' | 'APPROVED' | 'REJECTED';
export const kindNames: Record<DrillKind, string> = {
  QUIZ: 'Câu hỏi ôn tập',
  LOG: 'Chẩn đoán từ log',
  METRIC: 'So sánh số liệu',
  GUIDED: 'Tự luyện có hướng dẫn',
};
export const reviewNames: Record<Verdict, string> = {
  PENDING: 'Chờ đánh giá',
  APPROVED: 'Đã duyệt',
  REJECTED: 'Đã thu hồi',
};
export interface TemplateInput {
  skill: string;
  objective: string;
  kind: DrillKind;
  published: boolean;
  revision: number;
  choices?: string[];
  correctIndex?: number | null;
  explanation?: string | null;
}
export interface DrillTemplate extends TemplateInput {
  id: number;
  editable: boolean;
  rejectedGenerations: number;
}
export interface QuizSuggestion {
  question: string;
  choices: string[];
  correctIndex: number;
  explanation: string;
}
export interface DrillQuestion { prompt: string; choices: string[]; selected: number | null; correct: number | null; explanation: string | null }
export interface DrillAttempt {
  id: string; skill: string; objective: string; material: string; source: string; kind: DrillKind; review: Verdict;
  questions: DrillQuestion[]; checklist: string[]; reflection: string | null; score: number | null;
  submittedAt: string | null; createdAt: string;
}
export interface DrillQuality { generated: number; approved: number; rejected: number; pending: number }
export interface DrillReview { attempt: DrillAttempt; model: string; note: string; reviewedAt: string | null; templateId: number | null; revision: number | null }
export interface DrillPreview { kind: DrillKind; model: string; material: string; questions: DrillQuestion[]; checklist: string[] }
export interface DrillWorkspace {
  templates: DrillTemplate[];
  attempts: DrillAttempt[];
  currentAttempt?: DrillAttempt | null;
  criterion?: string | null;
}
const config = { baseURL: '/' };
const base = '/api/study-drills';
export const taskUrl = (profile: string, task: number) => `${base}/task/${profile}/${task}`;
export function drillError(error: unknown) {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data;
    if (typeof data?.detail === 'string') return data.detail;
    if (typeof data?.message === 'string' && data.message) return data.message;
  }
  return 'Chưa thực hiện được thao tác. Vui lòng thử lại.';
}
export const drills = {
  async workspace(url: string, signal: AbortSignal) { return (await api.get<DrillWorkspace>(url, { ...config, signal })).data; },
  async start(url: string, templateId: number | null, requestId: string) {
    return (await api.post<DrillAttempt>(url, { templateId, requestId }, config)).data;
  },
  async submit(url: string, id: string, choices: number[], reflection: string | null) {
    return (await api.put<DrillAttempt>(url+'/'+id, { choices, reflection }, config)).data;
  },
  async templates(scope: Scope, signal: AbortSignal) { return (await api.get<DrillTemplate[]>(`${base}/${scope}/templates`, { ...config, signal })).data; },
  async save(scope: Scope, data: TemplateInput, id?: number) {
    const path = `${base}/${scope}/templates`;
    if (id) await api.put(path + '/' + id, data, config);
    else await api.post(path, data, config);
  },
  async remove(scope: Scope, id: number) {
    await api.delete(`${base}/${scope}/templates/${id}`, config);
  },
  async suggest(scope: Scope, skill: string, topic = '') {
    return (await api.post<QuizSuggestion>(`${base}/${scope}/suggest`, { skill, topic }, config)).data;
  },
  async preview(scope: Scope, id: number, source: string) {
    return (await api.post<DrillPreview>(base+'/'+scope+'/templates/'+id+'/preview', {source}, config)).data;
  },
  async quality(scope: Scope, signal: AbortSignal) {
    return (await api.get<DrillQuality>(base+'/'+scope+'/quality', { ...config, signal })).data;
  },
  async reviews(scope: Scope, page: number, signal: AbortSignal) {
    return (await api.get<DrillReview[]>(`${base}/${scope}/reviews`, { ...config, signal, params: { page } })).data;
  },
  async review(scope: Scope, row: DrillReview, verdict: Exclude<Verdict,'PENDING'>, note: string) {
    await api.put(`${base}/${scope}/reviews/${row.attempt.id}`, { verdict, note, previousReview: row.reviewedAt }, config);
  },
};
