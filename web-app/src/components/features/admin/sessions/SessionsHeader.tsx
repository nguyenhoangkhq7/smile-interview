'use client';

import SessionAuditExport from './SessionAuditExport';

export default function SessionsHeader({ showExport }: { showExport: boolean }) {
  return (
    <div className="flex flex-1 flex-wrap items-start justify-between gap-3">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold leading-8 tracking-tight text-text-primary">
          Giám sát phiên phỏng vấn
        </h1>
        <p className="max-w-2xl text-sm leading-5 text-text-secondary">
          Tra cứu các phiên phỏng vấn và xem nội dung hỏi đáp, bằng chứng, kết quả sau khi phiên kết thúc.
        </p>
      </div>
      {showExport && <SessionAuditExport />}
    </div>
  );
}
