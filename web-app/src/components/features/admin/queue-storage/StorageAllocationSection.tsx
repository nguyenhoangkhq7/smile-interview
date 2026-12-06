import { FolderX, HardDrive, RefreshCw } from 'lucide-react';
import type { StorageOverviewData } from './types';
import { queueTime, storageBytes } from './queueStorageFormat';

const segments: Record<string, { label: string; color: string }> = {
  's3-cv': { label: 'Tài liệu CV', color: 'var(--chart-series-secondary)' },
  's3-jd': { label: 'Mô tả công việc', color: 'var(--chart-series-info)' },
  'server-cv': { label: 'Tài liệu CV', color: 'var(--brand-orange-soft-text)' },
  'server-jd': { label: 'Mô tả công việc', color: 'var(--text-secondary)' },
  avatars: { label: 'Ảnh đại diện', color: 'var(--chart-series-muted)' },
  postgres: { label: 'Cơ sở dữ liệu PostgreSQL', color: 'var(--chart-series-primary)' },
  cv: { label: 'Tài liệu CV (tổng hợp)', color: 'var(--chart-series-secondary)' },
  jd: { label: 'Mô tả công việc (tổng hợp)', color: 'var(--chart-series-info)' },
};

function StorageSegments({ items }: { items: StorageOverviewData['segments'] }) {
  return (
    <ul className="grid gap-2 text-xs sm:grid-cols-2">
      {items.map(({ code, bytes }) => (
        <li key={code} className="flex items-center gap-2">
          <span className="size-2.5 shrink-0 rounded-sm" style={{ backgroundColor: segments[code]?.color }} />
          <span>{segments[code]?.label ?? code}<strong className="block text-sm">{storageBytes(bytes)}</strong></span>
        </li>
      ))}
    </ul>
  );
}

function StorageSource({ label, items }: { label: string; items: StorageOverviewData['segments'] }) {
  return (
    <section className="space-y-2 rounded-lg bg-surface p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-1 text-sm">
        <h3 className="font-semibold">{label}</h3>
        <span>{items.length > 0 ? storageBytes(items.reduce((total, item) => total + item.bytes, 0)) : 'Chưa đo được'}</span>
      </div>
      {items.length > 0 && <StorageSegments items={items} />}
    </section>
  );
}

export default function StorageAllocationSection({ storage, busy, onRefresh, onCleanOrphans }: {
  storage: StorageOverviewData; busy: boolean; onRefresh: () => void; onCleanOrphans: () => void;
}) {
  const quota = storage.complete ? storage.quotaBytes : null;
  const scale = Math.max(quota ?? 0, storage.totalBytes, 1);
  const orphans = storage.orphans;
  const count = orphans?.ids.length ?? 0;
  const s3 = storage.segments.filter(({ code }) => code.startsWith('s3-'));
  const server = storage.segments.filter(({ code }) => code.startsWith('server-') || code === 'avatars');
  const other = storage.segments.filter(item => !s3.includes(item) && !server.includes(item));
  const combined = other.some(({ code }) => code === 'cv' || code === 'jd');

  return (
    <section className="space-y-4 rounded-xl bg-surface p-5 shadow-card-nested">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="grid size-10 place-items-center rounded-lg bg-recessed text-status-info"><HardDrive className="size-5" /></span>
          <div>
            <h2 className="font-semibold">Tổng quan lưu trữ</h2>
            <p className="text-xs text-text-secondary">Cập nhật {queueTime(storage.measuredAt)}</p>
          </div>
        </div>
        <button type="button" className="rounded-lg bg-recessed p-2" onClick={onRefresh} disabled={busy} aria-label="Đo lại dung lượng">
          <RefreshCw className="size-4" />
        </button>
      </div>
      <div className="rounded-xl bg-recessed p-4">
        <div className="flex flex-wrap items-baseline justify-between gap-1 text-sm">
          <span>Đã đo <strong className="text-xl">{storageBytes(storage.totalBytes)}</strong>{quota && ' / ' + storageBytes(quota)}</span>
          {quota && <span className="font-semibold text-status-info">{(100 * storage.totalBytes / quota).toFixed(1)}%</span>}
        </div>
        <div className="my-3 flex h-2.5 overflow-hidden rounded-full bg-recessed" aria-hidden="true">
          {storage.segments.map(segment => <div key={segment.code} style={{
            width: 100 * segment.bytes / scale + '%', backgroundColor: segments[segment.code]?.color,
          }} />)}
        </div>
        {!combined && <div className="mb-3 grid gap-2 lg:grid-cols-2">
          <StorageSource label="AWS S3" items={s3} />
          <StorageSource label="Máy chủ ứng dụng" items={server} />
        </div>}
        <StorageSegments items={combined ? storage.segments : other} />
        {!storage.complete && <p role="status" className="mt-3 text-xs text-text-secondary">
          {storage.s3Available ? 'Chưa đo được toàn bộ dung lượng trên máy chủ.' : 'Chưa đo được dung lượng trên S3. Tổng chỉ gồm các nguồn đã đo được.'}
        </p>}
      </div>
      <div className={'flex flex-wrap items-center justify-between gap-3 rounded-xl p-4 ' + (count ? 'bg-destructive-soft' : 'bg-canvas')}>
        <div className="flex items-center gap-3">
          <FolderX className="size-5 shrink-0 text-orange-soft-text" />
          <div>
            <strong className="text-sm">{!orphans ? 'Chưa kiểm tra được CV mồ côi' : count
              ? 'Phát hiện ' + count.toLocaleString('vi-VN') + ' CV mồ côi (' + storageBytes(orphans.bytes) + ')'
              : 'Không có CV mồ côi đủ điều kiện dọn'}</strong>
            {orphans && <p className="text-xs text-text-secondary">CV do hệ thống theo dõi, đã tải lên ít nhất {orphans.minimumAgeHours} giờ.</p>}
          </div>
        </div>
        <button type="button" disabled={busy || !count} onClick={onCleanOrphans}
          className="rounded-lg bg-destructive-soft px-3 py-2 text-xs font-semibold text-destructive disabled:opacity-50">
          {busy ? 'Đang dọn dẹp…' : 'Dọn dẹp tệp mồ côi'}
        </button>
      </div>
    </section>
  );
}
