'use client';

import { useState, type FormEvent } from 'react';
import { FileDown } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { adminInterviews, auditExportError, type AuditDataset } from '@/services/adminInterviews';
import SessionAuditBatchFields, { auditBatchFilters, auditInputClass } from './SessionAuditBatchFields';

function saveCsv({ blob, name }: { blob: Blob; name: string }) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ExportForm({ sessionId, onDone }: { sessionId?: string; onDone: () => void }) {
  const [dataset, setDataset] = useState<AuditDataset>('TURNS');
  const [pending, setPending] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const data = new FormData(event.currentTarget);
    const filters = sessionId ? { id: sessionId } : auditBatchFilters(data);
    if ('from' in filters && filters.from && filters.to && filters.from > filters.to) {
      toast.error('Từ ngày phải sớm hơn hoặc bằng đến ngày.');
      return;
    }
    setPending(true);
    try {
      saveCsv(await adminInterviews.exportAudit({
        ...filters, dataset, anonymize: data.has('anonymize'), includeDocuments: data.has('includeDocuments'),
      }));
      onDone();
    } catch (error) {
      toast.error(await auditExportError(error));
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={(event) => void handleSubmit(event)} className="grid gap-4">
      <fieldset disabled={pending} className="grid gap-3">
        <label className="grid gap-1.5">
          <span className="font-medium">Loại dữ liệu</span>
          <select value={dataset} onChange={(event) => setDataset(event.target.value === 'ANALYSIS' ? 'ANALYSIS' : 'TURNS')}
            className={auditInputClass}>
            <option value="TURNS">Câu hỏi thích ứng &amp; Đánh giá (Turns CSV)</option>
            <option value="ANALYSIS">Phân tích CV–JD &amp; Skill Gap (Analysis CSV)</option>
          </select>
        </label>
        {!sessionId && <SessionAuditBatchFields />}
        <div className="grid gap-3 border-t border-border-subtle pt-3">
          <label className="flex items-center gap-2">
            <input type="checkbox" name="anonymize" defaultChecked /> Ẩn danh thông tin ứng viên (PII)
          </label>
          {dataset === 'ANALYSIS' && <label className="flex items-center gap-2">
            <input type="checkbox" name="includeDocuments" /> Kèm trích đoạn CV/JD gốc
          </label>}
        </div>
      </fieldset>
      <DialogFooter>
        <Button type="submit" disabled={pending}><FileDown aria-hidden="true" />{pending ? 'Đang xuất…' : 'Tải CSV'}</Button>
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
        {sessionId ? 'Xuất CSV phiên này' : 'Xuất CSV kiểm định AI'}
      </DialogTrigger>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader className="pr-9">
          <DialogTitle>{sessionId ? 'Xuất CSV kiểm định cho phiên này' : 'Xuất CSV kiểm định AI'}</DialogTitle>
        </DialogHeader>
        {open && <ExportForm sessionId={sessionId} onDone={() => setOpen(false)} />}
      </DialogContent>
    </Dialog>
  );
}
