'use client';

import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { AlertTriangle, FileDown, FileSpreadsheet, FileCode2, Loader2 } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import {
  adminInterviews,
  auditExportError,
  type AuditDataset,
  type AuditExportRequest,
  type AuditPreviewSummary,
  type AuditScope,
} from '@/services/adminInterviews';
import SessionAuditBatchFields, {
  auditInputClass,
  createInitialBatchState,
  toBatchParams,
  type BatchFilterState,
} from './SessionAuditBatchFields';

type Audience = 'HR' | 'TECHNICAL';

function saveDownload({ blob, name }: { blob: Blob; name: string }) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function ExportForm({ sessionId, onDone }: { sessionId?: string; onDone: () => void }) {
  const [audience, setAudience] = useState<Audience>('HR');
  const [techDataset, setTechDataset] = useState<Exclude<AuditDataset, 'HR_WORKBOOK'>>('TECHNICAL_BUNDLE');
  const [scope, setScope] = useState<AuditScope>('SESSIONS');
  const [batch, setBatch] = useState<BatchFilterState>(createInitialBatchState);
  const [anonymize, setAnonymize] = useState(true);
  const [includeDocuments, setIncludeDocuments] = useState(true);
  const [includeAuditColumns, setIncludeAuditColumns] = useState(true);
  const [excelSafe, setExcelSafe] = useState(false);
  const [excludePendingTurns, setExcludePendingTurns] = useState(true);

  const [preview, setPreview] = useState<AuditPreviewSummary | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [pending, setPending] = useState(false);

  const dataset: AuditDataset = audience === 'HR' ? 'HR_WORKBOOK' : techDataset;
  const effectiveScope: AuditScope = sessionId
    ? 'SESSIONS'
    : dataset === 'ANALYSIS'
      ? 'PROFILES'
      : dataset === 'TURNS'
        ? 'SESSIONS'
        : scope;

  const requestParams = useMemo<AuditExportRequest>(() => {
    const base = {
      dataset,
      scope: effectiveScope,
      anonymize,
      includeDocuments: dataset === 'TURNS' ? false : includeDocuments,
      includeAuditColumns,
      excelSafe: audience === 'HR' ? true : dataset === 'TECHNICAL_JSONL' ? false : excelSafe,
    };
    const pendingFlag = dataset === 'ANALYSIS' ? undefined : excludePendingTurns;
    if (sessionId) {
      return { ...base, id: sessionId, excludePendingTurns: pendingFlag };
    }
    return { ...base, ...toBatchParams(batch, effectiveScope), excludePendingTurns: pendingFlag };
  }, [
    audience, dataset, effectiveScope, anonymize, includeDocuments,
    includeAuditColumns, excelSafe, sessionId, excludePendingTurns, batch,
  ]);

  const dateInvalid = !sessionId && Boolean(batch.from && batch.to && batch.from > batch.to);

  useEffect(() => {
    if (dateInvalid) {
      setPreview(null);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setPreviewLoading(true);
      try {
        const result = await adminInterviews.previewAudit(requestParams, controller.signal);
        if (!controller.signal.aborted) setPreview(result);
      } catch {
        if (!controller.signal.aborted) setPreview(null);
      } finally {
        if (!controller.signal.aborted) setPreviewLoading(false);
      }
    }, 280);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [requestParams, dateInvalid]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    if (dateInvalid) {
      toast.error('Từ ngày phải sớm hơn hoặc bằng đến ngày.');
      return;
    }
    setPending(true);
    try {
      saveDownload(await adminInterviews.exportAudit(requestParams));
      toast.success('Đã xuất gói dữ liệu kiểm định.');
      onDone();
    } catch (error) {
      toast.error(await auditExportError(error));
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={(event) => void handleSubmit(event)} className="grid gap-4">
      <fieldset disabled={pending} className="grid gap-4">
        {/* Audience switcher */}
        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            onClick={() => setAudience('HR')}
            className={`flex items-start gap-2.5 rounded-xl border p-3 text-left transition cursor-pointer ${
              audience === 'HR'
                ? 'border-brand-orange bg-brand-orange/8 text-text-primary'
                : 'border-border-subtle bg-surface text-text-secondary hover:bg-control-hover'
            }`}
          >
            <FileSpreadsheet className="mt-0.5 size-4 shrink-0 text-brand-orange" aria-hidden="true" />
            <span className="grid gap-0.5">
              <span className="text-sm font-semibold text-text-primary">Bản cho HR / Chuyên gia</span>
              <span className="text-xs leading-snug">Excel 5 sheet tiếng Việt, có dropdown chấm &amp; chuẩn rubric ngay trên từng dòng.</span>
            </span>
          </button>
          <button
            type="button"
            onClick={() => setAudience('TECHNICAL')}
            className={`flex items-start gap-2.5 rounded-xl border p-3 text-left transition cursor-pointer ${
              audience === 'TECHNICAL'
                ? 'border-status-info bg-status-info/8 text-text-primary'
                : 'border-border-subtle bg-surface text-text-secondary hover:bg-control-hover'
            }`}
          >
            <FileCode2 className="mt-0.5 size-4 shrink-0 text-status-info" aria-hidden="true" />
            <span className="grid gap-0.5">
              <span className="text-sm font-semibold text-text-primary">Bản cho Kỹ sư / Script</span>
              <span className="text-xs leading-snug">ZIP 8 bảng chuẩn hóa, JSONL cho Python / LLM-as-a-Judge hoặc CSV rời.</span>
            </span>
          </button>
        </div>

        {audience === 'TECHNICAL' && (
          <label className="grid gap-1">
            <span className="text-xs font-medium text-text-secondary">Định dạng dữ liệu kỹ thuật</span>
            <select
              value={techDataset}
              onChange={(e) => setTechDataset(e.target.value as Exclude<AuditDataset, 'HR_WORKBOOK'>)}
              className={auditInputClass}
            >
              <option value="TECHNICAL_BUNDLE">Gói chuẩn hóa đầy đủ — 8 CSV + manifest + documents (ZIP)</option>
              <option value="TECHNICAL_JSONL">Dữ liệu lồng đầy đủ cho Python / LLM Judge (JSONL)</option>
              <option value="TURNS">CSV Lượt hỏi thích ứng &amp; Bằng chứng (Turns CSV)</option>
              <option value="ANALYSIS">CSV Phân tích CV–JD &amp; Skill Gap (Analysis CSV)</option>
            </select>
          </label>
        )}

        {!sessionId && dataset !== 'TURNS' && dataset !== 'ANALYSIS' && (
          <div className="grid gap-1.5">
            <span className="text-xs font-medium text-text-secondary">Phạm vi lấy mẫu gốc</span>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <button
                type="button"
                onClick={() => setScope('SESSIONS')}
                className={`rounded-lg border px-3 py-2 text-left font-medium cursor-pointer ${
                  effectiveScope === 'SESSIONS'
                    ? 'border-status-info bg-status-info/10 text-status-info'
                    : 'border-border-subtle bg-surface text-text-secondary'
                }`}
              >
                Theo phiên phỏng vấn (gồm CV–JD liên kết)
              </button>
              <button
                type="button"
                onClick={() => setScope('PROFILES')}
                className={`rounded-lg border px-3 py-2 text-left font-medium cursor-pointer ${
                  effectiveScope === 'PROFILES'
                    ? 'border-status-info bg-status-info/10 text-status-info'
                    : 'border-border-subtle bg-surface text-text-secondary'
                }`}
              >
                Theo hồ sơ CV–JD (gồm cả bản nháp DRAFT)
              </button>
            </div>
          </div>
        )}

        {!sessionId && (
          <SessionAuditBatchFields
            scope={effectiveScope}
            state={batch}
            onChange={(patch) => setBatch((prev) => ({ ...prev, ...patch }))}
          />
        )}

        {/* Export options */}
        <div className="grid gap-2 border-t border-border-subtle pt-3 text-sm">
          <span className="text-xs font-medium text-text-secondary">Tùy chọn dữ liệu xuất</span>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={anonymize} onChange={(e) => setAnonymize(e.target.checked)} />
            Ẩn danh thông tin ứng viên (PII — giữ nguyên mã kỹ thuật &amp; code)
          </label>
          {dataset !== 'TURNS' && (
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={includeDocuments} onChange={(e) => setIncludeDocuments(e.target.checked)} />
              {audience === 'HR'
                ? 'Kèm toàn văn CV & JD gốc trong gói ZIP (không cắt cụt)'
                : 'Kèm toàn văn CV & JD gốc (thư mục documents/ hoặc trường text)'}
            </label>
          )}
          {dataset !== 'TECHNICAL_JSONL' && (
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={includeAuditColumns} onChange={(e) => setIncludeAuditColumns(e.target.checked)} />
              Thêm các cột trống chấm kiểm định ({audience === 'HR' ? 'tô vàng + dropdown' : 'audit_*'})
            </label>
          )}
          {dataset !== 'ANALYSIS' && (
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={excludePendingTurns} onChange={(e) => setExcludePendingTurns(e.target.checked)} />
              Bỏ câu hỏi đang mở chưa có câu trả lời
            </label>
          )}
          {audience === 'TECHNICAL' && dataset !== 'TECHNICAL_JSONL' && (
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={excelSafe} onChange={(e) => setExcelSafe(e.target.checked)} />
              Chế độ Excel-safe (chèn dấu nháy đơn chống công thức — tắt khi đọc bằng Python)
            </label>
          )}
        </div>

        {/* Live preview summary */}
        <div className="rounded-xl border border-border-subtle bg-recessed p-3 text-xs">
          {previewLoading ? (
            <p className="flex items-center gap-2 text-text-secondary">
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
              Đang ước tính số bản ghi sẽ xuất…
            </p>
          ) : preview ? (
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-text-primary">
                  Sẽ xuất: {preview.profileCount} hồ sơ · {preview.sessionCount} phiên · {preview.turnCount} lượt hỏi · {preview.skillCount} kỹ năng
                </span>
                <span className="font-mono text-text-secondary">
                  {preview.filename} (~{formatBytes(preview.estimatedBytes)})
                </span>
              </div>
              {preview.warnings.length > 0 && (
                <ul className="space-y-1 pt-1 text-amber-700 dark:text-amber-400">
                  {preview.warnings.map((w) => (
                    <li key={w} className="flex items-start gap-1.5">
                      <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                      <span>{w}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ) : (
            <p className="text-text-secondary">Điều chỉnh bộ lọc hợp lệ để xem trước quy mô dữ liệu.</p>
          )}
        </div>
      </fieldset>

      <DialogFooter>
        <Button type="submit" disabled={pending || dateInvalid}>
          <FileDown aria-hidden="true" />
          {pending ? 'Đang tạo tệp…' : audience === 'HR'
            ? (includeDocuments ? 'Tải gói HR (ZIP + Excel)' : 'Tải phiếu chấm HR (.xlsx)')
            : dataset === 'TECHNICAL_BUNDLE'
              ? 'Tải gói kỹ thuật (ZIP)'
              : dataset === 'TECHNICAL_JSONL'
                ? 'Tải JSONL'
                : 'Tải CSV'}
        </Button>
      </DialogFooter>
    </form>
  );
}

export default function SessionAuditExport({ sessionId }: { sessionId?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="outline" size="lg" />}>
        <FileDown aria-hidden="true" />
        {sessionId ? 'Xuất kiểm định phiên này' : 'Xuất dữ liệu kiểm định AI'}
      </DialogTrigger>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader className="pr-9">
          <DialogTitle>{sessionId ? 'Xuất dữ liệu kiểm định cho phiên này' : 'Xuất dữ liệu kiểm định AI (HR & Kỹ thuật)'}</DialogTitle>
        </DialogHeader>
        {open && <ExportForm sessionId={sessionId} onDone={() => setOpen(false)} />}
      </DialogContent>
    </Dialog>
  );
}
