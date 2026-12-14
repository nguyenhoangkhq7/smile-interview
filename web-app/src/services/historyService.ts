import axios from 'axios';
import axiosClient, { API_BASE_URL } from '@/lib/axiosClient';
import { summarizeReadiness, type ReadinessObjective } from '@/lib/interviewReadiness';
import type {
  SkillGapResult,
  SkillGapReport,
  HITLReportResponse,
} from './cvJdMatching';

export interface QuestionFeedback {
  id?: string;
  question: string;
  answer: string;
  score: number;
  strengths: string;
  improvements: string;
  suggestedAnswer: string;
  topicTag: string;
  isDeepDive: boolean;
}

export interface SessionHistoryItem {
  id: string;
  applicationProfileId?: string;
  applicationProfileTitle?: string;
  applicationProfileCompany?: string | null;
  attemptNumber?: number;
  userId?: string;
  date: string;
  interviewType: 'Technical' | 'Behavioural' | 'Live Coding' | 'Case Study' | 'System Design';
  roleTitle: string;
  cvFilename: string;
  jdFilename: string;
  cvFileUrl?: string;
  jdFileUrl?: string;
  overallScore?: number;
  readinessPercent?: number | null;
  sessionPurpose?: string | null;
  recheckAssessment?: string | null;
  status: import('./applicationProfiles').AttemptStatus;
  hasInterviewRun?: boolean;
  questions: QuestionFeedback[];
  overallFeedback?: string;
  userRating?: number;
  userFeedbackText?: string;
  resumeId?: string;
  jdId?: string;
  aiInterviewSessionId?: string | null;
  currentStage?: string;
  skillGapResults?: SkillGapResult[] | null;
  skillGapReport?: SkillGapReport | null;
  interviewReport?: HITLReportResponse | null;
}

export interface SessionSavePayload extends SessionHistoryItem {
  replaceQuestions?: boolean;
}

interface BackendSessionTurnDto {
  id?: number | string;
  question?: string;
  answer?: string;
  score?: number;
  strengths?: string;
  improvements?: string;
  suggestedAnswer?: string;
  topicTag?: string;
  isDeepDive?: boolean;
}

interface BackendSessionResponse {
  id: string;
  applicationProfileId?: string;
  applicationProfileTitle?: string;
  applicationProfileCompany?: string | null;
  attemptNumber?: number;
  userId?: string;
  resumeId?: string;
  resumeFileName?: string;
  cvFilename?: string;
  cvFileUrl?: string;
  jdId?: string;
  jdTitle?: string;
  jdFilename?: string;
  jdFileUrl?: string;
  status?: SessionHistoryItem['status'];
  hasInterviewRun?: boolean;
  interactionMode?: string | null;
  sessionPurpose?: string | null;
  terminationReason?: string | null;
  weightedReadinessPercent?: number | null;
  interviewType?: SessionHistoryItem['interviewType'];
  roleTitle?: string;
  overallScore?: number;
  readinessObjectives?: ReadinessObjective[] | null;
  recheckAssessment?: string | null;
  overallFeedback?: string;
  userRating?: number;
  userFeedbackText?: string;
  skillGapJson?: string | null;
  gapReportJson?: string | null;
  aiInterviewSessionId?: string | null;
  interviewReportJson?: string | null;
  startedAt?: string;
  date?: string;
  turns?: BackendSessionTurnDto[];
}

function parseJsonSafe<T>(raw?: string | null): T | null {
  if (!raw) return null;
  try {
    return (typeof raw === 'string' ? JSON.parse(raw) : raw) as T;
  } catch {
    return null;
  }
}

export function mapBackendSessionToHistoryItem(sess: BackendSessionResponse): SessionHistoryItem {
  const questions: QuestionFeedback[] = (sess.turns || []).map((t) => ({
    id: t.id != null ? String(t.id) : undefined,
    question: t.question || '',
    answer: t.answer || '',
    score: t.score != null ? Number(t.score) : 0,
    strengths: t.strengths || '',
    improvements: t.improvements || '',
    suggestedAnswer: t.suggestedAnswer || '',
    topicTag: t.topicTag || '',
    isDeepDive: Boolean(t.isDeepDive),
  }));
  const readiness = sess.readinessObjectives && summarizeReadiness(sess.readinessObjectives).display;

  return {
    id: sess.id,
    sessionPurpose: sess.sessionPurpose,
    recheckAssessment: sess.recheckAssessment,
    applicationProfileId: sess.applicationProfileId,
    applicationProfileTitle: sess.applicationProfileTitle,
    applicationProfileCompany: sess.applicationProfileCompany,
    attemptNumber: sess.attemptNumber,
    userId: sess.userId,
    date: sess.startedAt || sess.date || new Date().toISOString(),
    interviewType: sess.interviewType || 'Technical',
    roleTitle: sess.roleTitle || 'Software Engineer',
    cvFilename: sess.resumeFileName || sess.cvFilename || 'CV.pdf',
    jdFilename: sess.jdTitle || sess.jdFilename || 'JD.pdf',
    cvFileUrl: sess.cvFileUrl,
    jdFileUrl: sess.jdFileUrl,
    resumeId: sess.resumeId ? String(sess.resumeId) : undefined,
    jdId: sess.jdId ? String(sess.jdId) : undefined,
    overallScore: readiness ? undefined : sess.overallScore,
    readinessPercent: readiness ? (readiness.showPercent ? readiness.candidatePercent : null) : (sess.weightedReadinessPercent ?? null),
    status: sess.status || 'In progress',
    hasInterviewRun: Boolean(sess.hasInterviewRun),
    overallFeedback: sess.overallFeedback,
    userRating: sess.userRating,
    userFeedbackText: sess.userFeedbackText,
    aiInterviewSessionId: sess.aiInterviewSessionId,
    skillGapResults: parseJsonSafe<SkillGapResult[]>(sess.skillGapJson),
    skillGapReport: parseJsonSafe<SkillGapReport>(sess.gapReportJson),
    interviewReport: parseJsonSafe<HITLReportResponse>(sess.interviewReportJson),
    questions,
  };
}

export function historyScore(item: SessionHistoryItem) {
  if (item.sessionPurpose === 'RECHECK' || item.recheckAssessment) {
    switch (item.recheckAssessment) {
      case 'DEMONSTRATED_AT_TARGET':
      case 'DEMONSTRATED_ABOVE_TARGET': return { percent: null, label: 'Kiểm chứng đạt' };
      case 'NOT_DEMONSTRATED':
      case 'DEMONSTRATED_BELOW_TARGET': return { percent: null, label: 'Kiểm chứng · Cần ôn thêm' };
      default: return { percent: null, label: item.status === 'Completed' ? 'Kiểm chứng · Chưa đủ bằng chứng' : 'Phiên kiểm chứng' };
    }
  }
  if (item.readinessPercent != null && (item.status === 'Completed' || item.status === 'Stopped early')) {
    return { percent: item.readinessPercent, label: `Mức độ sẵn sàng ${item.readinessPercent}%` };
  }
  if (item.status !== 'Completed' || item.overallScore == null) return null;
  const scale = item.overallScore <= 10 ? 10 : 100;
  return { percent: item.overallScore * (100 / scale), label: `Điểm ${item.overallScore}/${scale}` };
}

export const historyService = {
  async getHistory(): Promise<SessionHistoryItem[]> {
    const { data } = await axiosClient.get<BackendSessionResponse[]>('/api/v1/sessions/user', {
      baseURL: API_BASE_URL,
    });
    return (data || []).map(mapBackendSessionToHistoryItem);
  },

  async getSessionById(id: string): Promise<SessionHistoryItem | null> {
    try {
      const { data } = await axiosClient.get<BackendSessionResponse>(
        `/api/v1/sessions/${encodeURIComponent(id)}`,
        { baseURL: API_BASE_URL }
      );
      return mapBackendSessionToHistoryItem(data);
    } catch (err) {
      if (axios.isAxiosError(err) && err.response?.status === 404) {
        return null;
      }
      console.error(`[historyService] Error loading session ${id}:`, err);
      return null;
    }
  },

  async saveSession(session: SessionSavePayload): Promise<SessionHistoryItem> {
    try {
      const { data } = await axiosClient.post<BackendSessionResponse>(
        '/api/v1/sessions',
        session,
        { baseURL: API_BASE_URL }
      );
      return mapBackendSessionToHistoryItem(data);
    } catch (err) {
      console.error(`[historyService] Error saving session ${session.id}:`, err);
      throw err;
    }
  },

  async createSession(
    id: string,
    roleTitle: string,
    cvFilename: string,
    jdFilename: string,
    status: SessionHistoryItem['status'] = 'Not started'
  ): Promise<SessionHistoryItem> {
    const newSession: SessionSavePayload = {
      id,
      date: new Date().toISOString(),
      interviewType: 'Technical',
      roleTitle,
      cvFilename,
      jdFilename,
      status,
      questions: [],
      replaceQuestions: false,
    };

    return this.saveSession(newSession);
  },

  async cloneSession(sessionId: string): Promise<string> {
    const { data } = await axiosClient.post<{ newSessionId: string }>(
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/clone`,
      null,
      { baseURL: API_BASE_URL }
    );
    return data.newSessionId;
  },

  async deleteSession(sessionId: string): Promise<void> {
    await axiosClient.delete(`/api/v1/sessions/${encodeURIComponent(sessionId)}`, {
      baseURL: API_BASE_URL,
    });
  },
};
