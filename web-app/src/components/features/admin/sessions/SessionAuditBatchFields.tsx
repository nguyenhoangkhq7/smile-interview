import type { ReactNode } from 'react';
import type {
  AuditBatchFilters,
  AuditFocusedMode,
  AuditProfileStatus,
  AuditPurpose,
  AuditRawStatus,
  AuditSampling,
  AuditScope,
} from '@/services/adminInterviews';

const RECENT_DAYS = 30;
const DEFAULT_LIMIT = 50;
const MAX_LIMIT = 200;
const dateFormatter = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit',
});

export const auditInputClass = 'w-full rounded-lg border border-border-control bg-control px-2.5 py-2 text-sm text-text-primary';

export type BatchFilterState = {
  from: string;
  to: string;
  statusFilter: string;
  profileStatus: '' | AuditProfileStatus;
  mode: '' | 'TEXT' | 'VOICE';
  purpose: '' | AuditPurpose;
  focusedMode: '' | AuditFocusedMode;
  sampling: AuditSampling;
  limit: number;
  search: string;
  degradedOnly: boolean;
  nonCompleteOnly: boolean;
  hasCodingOnly: boolean;
  hasClarificationOnly: boolean;
};

export function createInitialBatchState(): BatchFilterState {
  const { from, to } = recentDates();
  return {
    from,
    to,
    statusFilter: '',
    profileStatus: '',
    mode: '',
    purpose: '',
    focusedMode: '',
    sampling: 'LATEST',
    limit: DEFAULT_LIMIT,
    search: '',
    degradedOnly: false,
    nonCompleteOnly: false,
    hasCodingOnly: false,
    hasClarificationOnly: false,
  };
}

function recentDates() {
  const parts = dateFormatter.formatToParts(new Date());
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((item) => item.type === type)?.value;
  const today = [part('year'), part('month'), part('day')].join('-');
  const start = new Date(today + 'T00:00:00Z');
  start.setUTCDate(start.getUTCDate() - (RECENT_DAYS - 1));
  return { from: start.toISOString().slice(0, 10), to: today };
}

export function toBatchParams(state: BatchFilterState, scope: AuditScope): AuditBatchFilters {
  const limit = Number.isFinite(state.limit) ? Math.min(MAX_LIMIT, Math.max(1, Math.trunc(state.limit))) : DEFAULT_LIMIT;
  if (scope === 'PROFILES') {
    return {
      from: state.from || undefined,
      to: state.to || undefined,
      profileStatus: state.profileStatus || undefined,
      search: state.search.trim() || undefined,
      degradedOnly: state.degradedOnly,
      sampling: state.sampling,
      limit,
    };
  }

  let status: AuditBatchFilters['status'];
  let rawStatus: AuditRawStatus | undefined;
  if (state.statusFilter === 'ANOMALY') {
    status = 'ANOMALY';
  } else if (
    state.statusFilter === 'COMPLETED'
    || state.statusFilter === 'STOPPED_EARLY'
    || state.statusFilter === 'CANCELLED'
    || state.statusFilter === 'IN_PROGRESS'
    || state.statusFilter === 'NOT_STARTED'
  ) {
    rawStatus = state.statusFilter;
  }

  return {
    from: state.from || undefined,
    to: state.to || undefined,
    status,
    rawStatus,
    mode: state.mode || undefined,
    purpose: state.purpose || undefined,
    focusedMode: state.focusedMode || undefined,
    search: state.search.trim() || undefined,
    degradedOnly: state.degradedOnly,
    nonCompleteOnly: state.nonCompleteOnly,
    hasCodingOnly: state.hasCodingOnly,
    hasClarificationOnly: state.hasClarificationOnly,
    sampling: state.sampling,
    limit,
  };
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="grid min-w-0 gap-1"><span className="text-xs font-medium text-text-secondary">{label}</span>{children}</label>;
}

type Props = {
  scope: AuditScope;
  state: BatchFilterState;
  onChange: (patch: Partial<BatchFilterState>) => void;
};

export default function SessionAuditBatchFields({ scope, state, onChange }: Props) {
  return (
    <div className="grid gap-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label={scope === 'PROFILES' ? 'Phân tích từ ngày' : 'Tạo phiên từ ngày'}>
          <input type="date" value={state.from} onChange={(e) => onChange({ from: e.target.value })} className={auditInputClass} />
        </Field>
        <Field label="Đến ngày">
          <input type="date" value={state.to} onChange={(e) => onChange({ to: e.target.value })} className={auditInputClass} />
        </Field>

        {scope === 'PROFILES' ? (
          <Field label="Trạng thái hồ sơ">
            <select value={state.profileStatus} onChange={(e) => onChange({ profileStatus: e.target.value as BatchFilterState['profileStatus'] })} className={auditInputClass}>
              <option value="">Tất cả (gồm cả bản nháp)</option>
              <option value="ACTIVE">Đã kích hoạt (ACTIVE)</option>
              <option value="DRAFT">Bản nháp chưa PV (DRAFT)</option>
              <option value="PRACTICE">Hồ sơ luyện tập (PRACTICE)</option>
            </select>
          </Field>
        ) : (
          <>
            <Field label="Trạng thái phiên">
              <select value={state.statusFilter} onChange={(e) => onChange({ statusFilter: e.target.value })} className={auditInputClass}>
                <option value="">Tất cả trạng thái</option>
                <option value="COMPLETED">Hoàn thành (COMPLETED)</option>
                <option value="STOPPED_EARLY">Dừng sớm (STOPPED_EARLY)</option>
                <option value="CANCELLED">Đã hủy (CANCELLED)</option>
                <option value="ANOMALY">Bất thường (Dừng sớm / Hủy)</option>
                <option value="IN_PROGRESS">Đang diễn ra (IN_PROGRESS)</option>
              </select>
            </Field>
            <Field label="Mục đích phiên">
              <select value={state.purpose} onChange={(e) => onChange({ purpose: e.target.value as BatchFilterState['purpose'] })} className={auditInputClass}>
                <option value="">Tất cả mục đích</option>
                <option value="ASSESSMENT">Thi đánh giá (ASSESSMENT)</option>
                <option value="PRACTICE">Luyện tập (PRACTICE)</option>
                <option value="RECHECK">Kiểm chứng lại (RECHECK)</option>
              </select>
            </Field>
            <Field label="Kênh tương tác">
              <select value={state.mode} onChange={(e) => onChange({ mode: e.target.value as BatchFilterState['mode'] })} className={auditInputClass}>
                <option value="">Tất cả kênh</option>
                <option value="TEXT">Văn bản (TEXT)</option>
                <option value="VOICE">Giọng nói (VOICE)</option>
              </select>
            </Field>
            <Field label="Dạng câu hỏi tập trung">
              <select value={state.focusedMode} onChange={(e) => onChange({ focusedMode: e.target.value as BatchFilterState['focusedMode'] })} className={auditInputClass}>
                <option value="">Tất cả dạng (gồm tổng hợp)</option>
                <option value="CODING">Lập trình (CODING)</option>
                <option value="DEBUGGING">Chẩn đoán lỗi (DEBUGGING)</option>
                <option value="DESIGN">Thiết kế (DESIGN)</option>
                <option value="TECHNICAL_EXPLANATION">Giải thích kỹ thuật</option>
                <option value="BEHAVIORAL">Hành vi (STAR)</option>
              </select>
            </Field>
          </>
        )}

        <Field label="Cách lấy mẫu">
          <select value={state.sampling} onChange={(e) => onChange({ sampling: e.target.value as AuditSampling })} className={auditInputClass}>
            <option value="LATEST">Mới nhất trước</option>
            <option value="RANDOM">Ngẫu nhiên (chống lệch mẫu)</option>
          </select>
        </Field>
        <Field label={scope === 'PROFILES' ? 'Giới hạn số hồ sơ (1–200)' : 'Giới hạn số phiên (1–200)'}>
          <input type="number" min={1} max={MAX_LIMIT} required value={state.limit}
            onChange={(e) => onChange({ limit: Number(e.target.value) })} className={auditInputClass} />
        </Field>
      </div>

      <Field label={scope === 'PROFILES' ? 'Từ khóa vị trí, công ty hoặc ID hồ sơ' : 'Từ khóa vị trí hoặc ID phiên'}>
        <input type="search" maxLength={200} value={state.search} placeholder="VD: Backend Java hoặc mã UUID..."
          onChange={(e) => onChange({ search: e.target.value })} className={auditInputClass} />
      </Field>

      <div className="grid gap-1.5">
        <span className="text-xs font-medium text-text-secondary">
          {scope === 'PROFILES'
            ? 'Điều kiện lọc thêm'
            : 'Điều kiện lọc thêm (thỏa mãn tất cả mục đã chọn)'}
        </span>
        <div className="grid grid-cols-1 gap-2 text-sm sm:grid-cols-2">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={state.degradedOnly} onChange={(e) => onChange({ degradedOnly: e.target.checked })} />
            Phân tích CV–JD bị suy giảm
          </label>
          {scope === 'SESSIONS' && (
            <>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={state.nonCompleteOnly} onChange={(e) => onChange({ nonCompleteOnly: e.target.checked })} />
                Phiên dừng chưa trọn vẹn
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={state.hasCodingOnly} onChange={(e) => onChange({ hasCodingOnly: e.target.checked })} />
                Có bài lập trình
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={state.hasClarificationOnly} onChange={(e) => onChange({ hasClarificationOnly: e.target.checked })} />
                Có hỏi làm rõ / xin gợi ý
              </label>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
