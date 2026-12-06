import type { ReactNode } from 'react';
import type { AuditBatchFilters } from '@/services/adminInterviews';

const RECENT_DAYS = 30;
const DEFAULT_LIMIT = 50;
const MAX_LIMIT = 200;
const MAX_TRIAGE_RATING = 3;
const dateFormatter = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit',
});

export const auditInputClass = 'w-full rounded-lg border border-border-control bg-control px-2.5 py-2 text-text-primary';

function recentDates() {
  const parts = dateFormatter.formatToParts(new Date());
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((item) => item.type === type)?.value;
  const today = [part('year'), part('month'), part('day')].join('-');
  const start = new Date(today + 'T00:00:00Z');
  start.setUTCDate(start.getUTCDate() - (RECENT_DAYS - 1));
  return { from: start.toISOString().slice(0, 10), to: today };
}

export function auditBatchFilters(data: FormData): AuditBatchFilters {
  const status = data.get('status');
  const mode = data.get('mode');
  const maxRating = data.get('maxRating');
  return {
    from: String(data.get('from') ?? ''),
    to: String(data.get('to') ?? ''),
    status: status === 'COMPLETED' || status === 'ANOMALY' ? status : undefined,
    mode: mode === 'TEXT' || mode === 'VOICE' ? mode : undefined,
    search: String(data.get('search') ?? '').trim() || undefined,
    degradedOnly: data.has('degradedOnly'),
    nonCompleteOnly: data.has('nonCompleteOnly'),
    maxRating: maxRating ? Number(maxRating) : undefined,
    limit: Number(data.get('limit')),
  };
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="grid min-w-0 gap-1.5"><span className="font-medium">{label}</span>{children}</label>;
}

export default function SessionAuditBatchFields() {
  const { from, to } = recentDates();
  return (
    <>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Từ ngày">
          <input name="from" type="date" defaultValue={from} className={auditInputClass} />
        </Field>
        <Field label="Đến ngày">
          <input name="to" type="date" defaultValue={to} className={auditInputClass} />
        </Field>
        <Field label="Trạng thái">
          <select name="status" className={auditInputClass}>
            <option value="">Tất cả trạng thái</option>
            <option value="COMPLETED">Hoàn thành</option>
            <option value="ANOMALY">Bất thường</option>
          </select>
        </Field>
        <Field label="Chế độ">
          <select name="mode" className={auditInputClass}>
            <option value="">Tất cả chế độ</option>
            <option value="TEXT">Văn bản</option>
            <option value="VOICE">Giọng nói</option>
          </select>
        </Field>
        <Field label="Điểm hài lòng tối đa">
          <input name="maxRating" type="number" min={1} max={MAX_TRIAGE_RATING} placeholder="Tất cả" className={auditInputClass} />
        </Field>
        <Field label="Giới hạn số phiên">
          <input name="limit" type="number" min={1} max={MAX_LIMIT} required defaultValue={DEFAULT_LIMIT} className={auditInputClass} />
        </Field>
      </div>
      <Field label="Từ khóa vị trí hoặc ID">
        <input name="search" type="search" maxLength={200} className={auditInputClass} />
      </Field>
      <label className="flex items-center gap-2">
        <input type="checkbox" name="degradedOnly" /> Chỉ lấy phiên phân tích suy giảm
      </label>
      <label className="flex items-center gap-2">
        <input type="checkbox" name="nonCompleteOnly" /> Chỉ lấy phiên kết thúc không trọn vẹn
      </label>
    </>
  );
}
