import { isAxiosError } from 'axios';
import axiosClient from '@/lib/axiosClient';
import type {
  AiQualityReview, InterviewDetail, InterviewDocument, InterviewDocumentKind, InterviewFilter, InterviewMatchingDetail, InterviewPage,
} from '@/components/features/admin/sessions/types';

const baseURL = '/';
const path = '/api/admin/interview-sessions';

export type AuditDataset = 'TURNS' | 'ANALYSIS';
export type AuditBatchFilters = {
  from: string;
  to: string;
  status?: 'COMPLETED' | 'ANOMALY';
  mode?: 'TEXT' | 'VOICE';
  search?: string;
  degradedOnly: boolean;
  nonCompleteOnly: boolean;
  maxRating?: number;
  limit: number;
};
type AuditExportRequest = {
  dataset: AuditDataset;
  anonymize: boolean;
  includeDocuments: boolean;
} & (AuditBatchFilters | { id: string });

function auditFilename(disposition: string, dataset: AuditDataset) {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1];
  const plain = /filename\s*=\s*(?:"([^"]+)"|([^;\s]+))/i.exec(disposition);
  return (encoded ? decodeURIComponent(encoded) : plain?.[1] ?? plain?.[2]) || 'ai-audit-' + dataset.toLowerCase() + '.csv';
}

export async function auditExportError(error: unknown) {
  const fallback = 'Không thể tải CSV kiểm định AI. Vui lòng thử lại.';
  if (!isAxiosError<Blob>(error)) return fallback;
  if (error.response?.status === 401) return 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.';
  if (error.response?.status === 403) return 'Bạn cần quyền quản trị để xuất CSV kiểm định AI.';
  if (error.response?.status === 400) return 'Bộ lọc xuất CSV không hợp lệ. Vui lòng kiểm tra lại.';
  if (error.response?.status === 404) return 'Không tìm thấy phiên phỏng vấn.';
  if (error.response?.data instanceof Blob && error.response.data.type.includes('json')) {
    try {
      const body: unknown = JSON.parse(await error.response.data.text());
      if (body && typeof body === 'object' && 'message' in body && typeof body.message === 'string') {
        return body.message;
      }
    } catch {
      return fallback;
    }
  }
  return fallback;
}

export const adminInterviews = {
  async exportAudit(params: AuditExportRequest) {
    const response = await axiosClient.get<Blob>(path + '/export-audit', { baseURL, params, responseType: 'blob' });
    if (!response.data.type.startsWith('text/csv')) throw new Error('Expected a CSV download');
    return {
      blob: response.data,
      name: auditFilename(String(response.headers['content-disposition'] ?? ''), params.dataset),
    };
  },
  async list(search: string, status: InterviewFilter, page: number, signal: AbortSignal) {
    const params = { search: search.trim() || undefined, status: status === 'all' ? undefined : status, page };
    return (await axiosClient.get<InterviewPage>(path, { baseURL, params, signal })).data;
  },
  async detail(id: string, signal: AbortSignal) {
    return (await axiosClient.get<InterviewDetail>(path + '/detail', { baseURL, params: { id }, signal })).data;
  },
  async forceStop(id: string, reason?: string) {
    return (await axiosClient.post<InterviewDetail>(
      path + '/force-stop',
      reason ? { reason } : {},
      { baseURL, params: { id } },
    )).data;
  },
  async quality(id: string, signal: AbortSignal) {
    return (await axiosClient.get<AiQualityReview>(path + '/quality', { baseURL, params: { id }, signal })).data;
  },
  async matching(id: string, signal: AbortSignal) {
    return (await axiosClient.get<InterviewMatchingDetail>(path + '/matching', { baseURL, params: { id }, signal })).data;
  },
  async document(id: string, kind: InterviewDocumentKind, preview: boolean, signal: AbortSignal) {
    const params = { id, kind, preview };
    return (await axiosClient.get<InterviewDocument>(path + '/document', { baseURL, params, signal })).data;
  },
  async original(id: string, kind: InterviewDocumentKind) {
    const response = await axiosClient.get<Blob>(path + '/document-file', {
      baseURL, params: { id, kind }, responseType: 'blob',
    });
    const encoded = /filename\*=UTF-8''([^;]+)/i.exec(String(response.headers['content-disposition']))?.[1];
    return { blob: response.data, name: encoded ? decodeURIComponent(encoded) : kind };
  },
};
