import axiosClient, { API_BASE_URL } from '@/lib/axiosClient';
import { documentUploadError } from '@/services/cvJdMatching';
import { applicationProfiles } from '@/services/applicationProfiles';
import { studyPlans } from '@/services/studyPlans';
import type { User } from '@/store/authStore';

export interface SavedResume {
  id: string;
  fileName: string;
  fileUrl: string | null;
  rawText?: string | null;
  createdAt: string;
}

export interface ResumeRawContent {
  fileName: string;
  rawText: string;
}

export interface ProfileWorkspaceSummary {
  profilesCount: number;
  sessionsCount: number;
  completedSessionsCount: number;
  studyDone: number;
  studyTotal: number;
}

export interface UpdateProfilePayload {
  username?: string;
  phoneNumber?: string;
  avatarUrl?: string;
  defaultResumeId?: string;
}

export interface ChangePasswordPayload {
  currentPassword: string;
  newPassword: string;
  confirmPassword: string;
}

interface UploadDefaultResumeResponse {
  success: boolean;
  defaultResumeId: string;
  resume: SavedResume;
}

interface SessionSummaryRow {
  status?: string;
}

const MAX_PASSWORD_BYTES = 72;

export function resolveAvatarUrl(url?: string | null): string | null {
  if (!url) return null;
  const trimmed = url.trim();
  if (!trimmed) return null;
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  return `${API_BASE_URL.replace(/\/$/, '')}/${trimmed.replace(/^\//, '')}`;
}

/**
 * Only return external HTTP(S) URLs for original PDF links; local fallback paths
 * like `/uploads/resumes/...` are metadata placeholders when S3 is disabled.
 */
export function externalResumePdfUrl(fileUrl?: string | null): string | null {
  if (!fileUrl) return null;
  const trimmed = fileUrl.trim();
  return /^https?:\/\//i.test(trimmed) ? trimmed : null;
}

export function userInitials(name?: string | null): string {
  const parts = (name ?? '')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return 'U';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function exceedsPasswordByteLimit(password: string): boolean {
  return new TextEncoder().encode(password).length > MAX_PASSWORD_BYTES;
}

export function apiErrorMessage(error: unknown, fallback: string): string {
  const docError = documentUploadError(error);
  if (docError?.message) return docError.message;

  const axiosError = error as {
    response?: { data?: { detail?: string; message?: string } };
  };
  return (
    axiosError?.response?.data?.detail ||
    axiosError?.response?.data?.message ||
    fallback
  );
}

export const profileService = {
  async getMe(signal?: AbortSignal): Promise<User> {
    const { data } = await axiosClient.get<User>('/api/auth/me', { signal });
    return data;
  },

  async updateProfile(payload: UpdateProfilePayload): Promise<User> {
    const { data } = await axiosClient.put<User>('/api/auth/profile', payload);
    return data;
  },

  async uploadAvatar(file: File): Promise<User> {
    const formData = new FormData();
    formData.append('file', file);
    const { data } = await axiosClient.postForm<User>('/api/auth/avatar', formData);
    return data;
  },

  async uploadDefaultResume(file: File): Promise<UploadDefaultResumeResponse> {
    const formData = new FormData();
    formData.append('file', file);
    const { data } = await axiosClient.postForm<UploadDefaultResumeResponse>(
      '/api/auth/default-resume',
      formData
    );
    return data;
  },

  async listResumes(signal?: AbortSignal): Promise<SavedResume[]> {
    const { data } = await axiosClient.get<SavedResume[]>('/api/v1/resumes', { signal });
    return data ?? [];
  },

  async getResumeRaw(id: string, signal?: AbortSignal): Promise<ResumeRawContent> {
    const { data } = await axiosClient.get<ResumeRawContent>(
      `/api/v1/resumes/${encodeURIComponent(id)}/raw`,
      { signal }
    );
    return data;
  },

  async deleteResume(id: string): Promise<void> {
    await axiosClient.delete(`/api/v1/resumes/${encodeURIComponent(id)}`);
  },

  async changePassword(payload: ChangePasswordPayload): Promise<void> {
    await axiosClient.post('/api/auth/change-password', payload);
  },

  async loadWorkspaceSummary(signal: AbortSignal): Promise<ProfileWorkspaceSummary> {
    const [profilesRes, sessionsRes, progressRes] = await Promise.allSettled([
      applicationProfiles.list(signal),
      axiosClient.get<SessionSummaryRow[]>('/api/v1/sessions/user', { signal }),
      studyPlans.listProgress(signal),
    ]);

    const profilesCount = profilesRes.status === 'fulfilled' ? profilesRes.value.length : 0;
    const sessions = sessionsRes.status === 'fulfilled' ? (sessionsRes.value.data ?? []) : [];
    const completedSessionsCount = sessions.filter((s) => s.status === 'Completed').length;
    const studyItems = progressRes.status === 'fulfilled' ? progressRes.value : [];
    const studyDone = studyItems.reduce((sum, item) => sum + (item.progress?.done ?? 0), 0);
    const studyTotal = studyItems.reduce((sum, item) => sum + (item.progress?.total ?? 0), 0);

    return {
      profilesCount,
      sessionsCount: sessions.length,
      completedSessionsCount,
      studyDone,
      studyTotal,
    };
  },
};
