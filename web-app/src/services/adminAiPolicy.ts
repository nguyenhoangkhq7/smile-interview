import axios from 'axios';
import axiosClient from '@/lib/axiosClient';
import type { AdaptivePolicyConfig } from '@/components/features/admin/ai-policy/types';

const path = '/api/admin/ai-policy';
const config = { baseURL: '/' };

export interface AiModels {
  interviewModel: string;
  fastModel: string;
  matchingModel: string;
  verifierModel: string;
  skillGapModel: string;
  embeddingModel: string;
  embeddingRevision: string;
  sttModel: string;
  ttsModel: string;
  ttsVoice: string;
  ttsFormat: string;
  ttsSampleRate: number;
  simliFaceId: string;
}

export interface AiSettings {
  models: AiModels;
  policy: AdaptivePolicyConfig;
}

export interface AiCredentials {
  openRouterKey: string;
  simliKey: string;
  resetOpenRouterKey: boolean;
  resetSimliKey: boolean;
}

export function hasCredentialChanges(credentials: AiCredentials): boolean {
  return Boolean(
    credentials.openRouterKey.length > 0 ||
    credentials.simliKey.length > 0 ||
    credentials.resetOpenRouterKey ||
    credentials.resetSimliKey
  );
}

export function changedCredentialLabel(credentials: AiCredentials): string {
  const parts: string[] = [];
  if (credentials.openRouterKey.length > 0 || credentials.resetOpenRouterKey) {
    parts.push('OpenRouter');
  }
  if (credentials.simliKey.length > 0 || credentials.resetSimliKey) {
    parts.push('Simli');
  }
  if (parts.length === 0) return 'API key';
  return `API key ${parts.join(' & ')}`;
}

export const unchangedCredentials: AiCredentials = {
  openRouterKey: '', simliKey: '', resetOpenRouterKey: false, resetSimliKey: false,
};

export interface AiConfiguration {
  revision: number;
  settings: AiSettings;
  overridden: boolean;
  openRouterConfigured: boolean;
  simliConfigured: boolean;
  openRouterOverridden: boolean;
  simliOverridden: boolean;
  embeddingDimension: number | null;
  skillGapParameters: { key: string; value: number }[];
}

export interface AiServiceCheck {
  id: string;
  status: 'UP' | 'DOWN' | 'CONFIGURED' | 'DISABLED' | 'UNKNOWN' | 'DEGRADED';
  latencyMs: number | null;
  detail: string;
}

export type ApiKeyField = 'openRouterKey' | 'simliKey';

export interface PasskeyStatus {
  configured: boolean;
  locked: boolean;
  failedAttempts: number;
  maxAttempts: number;
  remainingAttempts: number;
  lockedUntil: string | null;
  retryAfterSeconds: number;
}

export interface PasskeyErrorPayload {
  code?: 'PASSKEY_NOT_CONFIGURED' | 'INVALID_PASSKEY' | 'PASSKEY_LOCKED';
  message?: string;
  failedAttempts?: number;
  maxAttempts?: number;
  remainingAttempts?: number;
  lockedUntil?: string | null;
  retryAfterSeconds?: number;
}

export interface RevealKeyResponse {
  field: ApiKeyField;
  source: 'ADMIN' | 'ENVIRONMENT' | 'NONE';
  value: string | null;
}

export const adminAiPolicy = {
  async configuration(signal?: AbortSignal) {
    return (await axiosClient.get<AiConfiguration>(path, { ...config, signal })).data;
  },
  async health(signal?: AbortSignal) {
    return (await axiosClient.get<AiServiceCheck[]>(path + '/health', { ...config, signal })).data;
  },
  async measureHealth(signal?: AbortSignal) {
    return (await axiosClient.post<AiServiceCheck[]>(path + '/health', undefined, { ...config, signal })).data;
  },
  async save(revision: number, settings: AiSettings, credentials: AiCredentials, passkey?: string) {
    await axiosClient.put(
      path,
      { revision, settings, credentials, ...(passkey !== undefined ? { passkey } : {}) },
      config
    );
  },
  async reset(revision: number) {
    await axiosClient.post(path + '/reset', { revision }, config);
  },
  async passkeyStatus(signal?: AbortSignal) {
    return (await axiosClient.get<PasskeyStatus>(path + '/reveal-key/status', { ...config, signal })).data;
  },
  async revealKey(field: ApiKeyField) {
    return (await axiosClient.post<RevealKeyResponse>(path + '/reveal-key', { field }, config)).data;
  },
};

export function isPasskeyError(error: unknown): boolean {
  if (!axios.isAxiosError<PasskeyErrorPayload>(error)) return false;
  const code = error.response?.data?.code;
  return code === 'INVALID_PASSKEY' || code === 'PASSKEY_LOCKED' || code === 'PASSKEY_NOT_CONFIGURED';
}

export function parsePasskeyError(error: unknown): {
  message: string;
  status?: PasskeyStatus;
  locked?: boolean;
  notConfigured?: boolean;
} {
  if (axios.isAxiosError<PasskeyErrorPayload>(error)) {
    const data = error.response?.data;
    const statusCode = error.response?.status;
    if (data && typeof data === 'object') {
      return {
        message: data.message || 'Xác thực passkey thất bại. Vui lòng thử lại.',
        locked: data.code === 'PASSKEY_LOCKED' || statusCode === 429,
        notConfigured: data.code === 'PASSKEY_NOT_CONFIGURED' || statusCode === 503,
        status:
          typeof data.maxAttempts === 'number' && typeof data.failedAttempts === 'number'
            && typeof data.remainingAttempts === 'number' && typeof data.retryAfterSeconds === 'number'
            ? {
                configured: data.code !== 'PASSKEY_NOT_CONFIGURED',
                locked: data.code === 'PASSKEY_LOCKED' || statusCode === 429,
                failedAttempts: data.failedAttempts,
                maxAttempts: data.maxAttempts,
                remainingAttempts: data.remainingAttempts,
                lockedUntil: data.lockedUntil ?? null,
                retryAfterSeconds: data.retryAfterSeconds,
              }
            : undefined,
      };
    }
    if (statusCode === 403) {
      return { message: 'Passkey không chính xác hoặc bạn không có quyền thực hiện thao tác này.' };
    }
  }
  return { message: 'Không thể kết nối máy chủ để xác thực passkey. Vui lòng thử lại.' };
}

export function aiHealthError(error: unknown, measuring: boolean) {
  if (axios.isAxiosError(error) && error.response?.status === 429) {
    return 'Đang có một lượt đo phản hồi. Vui lòng thử lại sau.';
  }
  return measuring ? 'Không thể đo phản hồi dịch vụ. Vui lòng thử lại.' : 'Không thể kiểm tra trạng thái dịch vụ.';
}

export function aiPolicyError(error: unknown) {
  if (axios.isAxiosError<{ message?: string }>(error)) {
    const code = error.response?.status;
    if (code === 409) return 'Cấu hình vừa được thay đổi. Tải lại trước khi lưu.';
    if (code === 400) {
      return error.response?.data?.message || 'Kiểm tra ID model, giới hạn phiên và định dạng PCM khi bật Simli.';
    }
    if (code === 403) return 'Bạn cần quyền quản trị để truy cập cấu hình AI.';
  }
  return 'Không thể kết nối hoặc tải cấu hình AI. Vui lòng thử lại.';
}
