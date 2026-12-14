import type { AuditActionType, AuditBadgeVariant, AuditRow } from './types';

const dateFormatter = new Intl.DateTimeFormat('vi-VN', {
  timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit', year: 'numeric',
});
const timeFormatter = new Intl.DateTimeFormat('vi-VN', {
  timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
});
const labels: Record<AuditRow['targetType'], string> = {
  USER: 'Tài khoản',
  INTERVIEW: 'Phiên phỏng vấn',
  SKILL_GAP: 'Skill Gap Queue',
  POLICY: 'Cấu hình AI',
  STORAGE: 'Lưu trữ',
};
const badges: Partial<Record<AuditActionType, AuditBadgeVariant>> = {
  UPDATE_POLICY: 'primary',
  RESET_POLICY: 'primary',
  MANAGE_INTERVIEW_PRESET: 'primary',
  REVEAL_API_KEY: 'error',
  LOCK_USER: 'error',
  FORCE_STOP_INTERVIEW: 'error',
  CLEANUP_STORAGE: 'error',
  CHANGE_USER_ROLE: 'secondary',
  EXPORT_USERS: 'secondary',
  EXPORT_REPORTS: 'secondary',
  DOWNLOAD_INTERVIEW_DOCUMENT: 'secondary',
  HR_REVIEW: 'secondary',
  EXPORT_AI_AUDIT_CSV: 'secondary',
  RETRY_JOB: 'secondary',
  RETRY_FAILED_JOBS: 'secondary',
  RELEASE_JOB_LEASE: 'secondary',
  PRIORITIZE_JOB: 'secondary',
};

export const auditActionLabels: Record<AuditActionType, string> = {
  CREATE_ADMIN: 'Tạo tài khoản quản trị',
  CHANGE_USER_ROLE: 'Đổi vai trò tài khoản',
  LOCK_USER: 'Khóa tài khoản',
  UNLOCK_USER: 'Mở khóa tài khoản',
  RESET_PASSWORD: 'Đặt lại mật khẩu',
  EXPORT_USERS: 'Xuất CSV người dùng',
  FORCE_STOP_INTERVIEW: 'Dừng cưỡng bức phiên PV',
  DOWNLOAD_INTERVIEW_DOCUMENT: 'Tải tệp gốc CV/JD',
  HR_REVIEW: 'Kiểm định HR',
  EXPORT_AI_AUDIT_CSV: 'Xuất dữ liệu kiểm định AI',
  RETRY_JOB: 'Thử lại job lỗi',
  RETRY_FAILED_JOBS: 'Thử lại hàng loạt job lỗi',
  RELEASE_JOB_LEASE: 'Giải phóng lease job',
  PRIORITIZE_JOB: 'Ưu tiên job hàng đợi',
  UPDATE_POLICY: 'Cập nhật cấu hình AI',
  RESET_POLICY: 'Khôi phục cấu hình AI',
  REVEAL_API_KEY: 'Xem API key (Passkey)',
  MANAGE_INTERVIEW_PRESET: 'Cập nhật mẫu vòng PV',
  EXPORT_REPORTS: 'Xuất CSV báo cáo',
  REQUEST_STORAGE_CLEANUP: 'Yêu cầu dọn lưu trữ',
  CLEANUP_STORAGE: 'Dọn tệp mồ côi S3',
};

export function auditActionLabel(action: AuditActionType): string {
  return auditActionLabels[action] ?? action;
}

export function displayAuditRow(event: AuditRow) {
  const stamp = new Date(event.occurredAt);
  const name = (event.actorName || '').trim();
  const initials = name
    ? name.split(/\s+/).slice(0, 2).map((part) => Array.from(part)[0] ?? '').join('').toUpperCase()
    : '?';
  const seed = (event.actorId ?? event.id ?? '0').slice(-1);
  return {
    time: timeFormatter.format(stamp),
    date: dateFormatter.format(stamp),
    initials,
    avatar: parseInt(seed, 16) % 2 ? 'bg-orange-soft' : 'bg-status-info/10',
    badge: badges[event.action] ?? 'neutral',
    actionLabel: auditActionLabel(event.action),
    target: labels[event.targetType] ?? event.targetType,
  };
}
