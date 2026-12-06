import { isAxiosError } from 'axios';
import axiosClient from '@/lib/axiosClient';
import type {
  AiQualityReview, InterviewDetail, InterviewDocument, InterviewDocumentKind, InterviewFilter, InterviewMatchingDetail, InterviewPage,
} from '@/components/features/admin/sessions/types';

const baseURL = '/';
const path = '/api/admin/interview-sessions';

export type AuditDataset = 'HR_WORKBOOK' | 'TECHNICAL_BUNDLE' | 'TECHNICAL_JSONL' | 'TURNS' | 'ANALYSIS';
export type AuditScope = 'SESSIONS' | 'PROFILES';
export type AuditPurpose = 'ASSESSMENT' | 'PRACTICE' | 'RECHECK';
export type AuditSampling = 'LATEST' | 'RANDOM';
export type AuditRawStatus = 'COMPLETED' | 'STOPPED_EARLY' | 'CANCELLED' | 'IN_PROGRESS' | 'NOT_STARTED';
export type AuditProfileStatus = 'ACTIVE' | 'DRAFT' | 'PRACTICE';
export type AuditFocusedMode = 'CODING' | 'DEBUGGING' | 'DESIGN' | 'TECHNICAL_EXPLANATION' | 'BEHAVIORAL';

export type AuditBatchFilters = {
  from?: string;
  to?: string;
  status?: 'COMPLETED' | 'ANOMALY' | 'IN_PROGRESS' | 'NOT_STARTED';
  rawStatus?: AuditRawStatus;
  profileStatus?: AuditProfileStatus;
  mode?: 'TEXT' | 'VOICE';
  purpose?: AuditPurpose;
  focusedMode?: AuditFocusedMode;
  search?: string;
  degradedOnly?: boolean;
  nonCompleteOnly?: boolean;
  hasCodingOnly?: boolean;
  hasClarificationOnly?: boolean;
  excludePendingTurns?: boolean;
  sampling?: AuditSampling;
  limit: number;
};

export type AuditExportRequest = {
  dataset: AuditDataset;
  scope?: AuditScope;
  anonymize: boolean;
  includeDocuments: boolean;
  excelSafe?: boolean;
  includeAuditColumns?: boolean;
} & (AuditBatchFilters | { id: string; excludePendingTurns?: boolean });

export type AuditPreviewSummary = {
  scope: AuditScope;
  dataset: AuditDataset;
  filename: string;
  contentType: string;
  profileCount: number;
  sessionCount: number;
  turnCount: number;
  skillCount: number;
  taskCount: number;
  eligibilityCount: number;
  estimatedBytes: number;
  warnings: string[];
};

const VALID_EXPORT_TYPES = [
  'text/csv',
  'application/zip',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  'application/x-ndjson',
  'application/octet-stream',
];

function fallbackFilename(dataset: AuditDataset, includeDocuments: boolean) {
  switch (dataset) {
    case 'HR_WORKBOOK':
      return includeDocuments ? 'hr-audit-package.zip' : 'hr-audit.xlsx';
    case 'TECHNICAL_BUNDLE':
      return 'ai-audit-bundle.zip';
    case 'TECHNICAL_JSONL':
      return 'ai-audit.jsonl';
    case 'ANALYSIS':
      return 'ai-audit-analysis.csv';
    default:
      return 'ai-audit-turns.csv';
  }
}

function auditFilename(disposition: string, dataset: AuditDataset, includeDocuments: boolean) {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1];
  const plain = /filename\s*=\s*(?:"([^"]+)"|([^;\s]+))/i.exec(disposition);
  return (encoded ? decodeURIComponent(encoded) : plain?.[1] ?? plain?.[2]) || fallbackFilename(dataset, includeDocuments);
}

export async function auditExportError(error: unknown) {
  const fallback = 'Không thể tải dữ liệu kiểm định AI. Vui lòng thử lại.';
  if (!isAxiosError<Blob>(error)) return fallback;
  if (error.response?.status === 401) return 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.';
  if (error.response?.status === 403) return 'Bạn cần quyền quản trị để xuất dữ liệu kiểm định AI.';
  if (error.response?.status === 400) return 'Bộ lọc xuất dữ liệu không hợp lệ. Vui lòng kiểm tra lại.';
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
  async previewAudit(params: AuditExportRequest, signal?: AbortSignal) {
    return (await axiosClient.get<AuditPreviewSummary>(path + '/export-audit/preview', {
      baseURL, params, signal,
    })).data;
  },
  async exportAudit(params: AuditExportRequest) {
    const response = await axiosClient.get<Blob>(path + '/export-audit', { baseURL, params, responseType: 'blob' });
    const mime = (response.data.type || String(response.headers['content-type'] ?? '')).toLowerCase();
    if (!VALID_EXPORT_TYPES.some((allowed) => mime.startsWith(allowed))) {
      throw new Error('Expected an audit export file');
    }
    return {
      blob: response.data,
      name: auditFilename(String(response.headers['content-disposition'] ?? ''), params.dataset, params.includeDocuments),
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
