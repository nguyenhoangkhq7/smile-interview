'use client';

import { useEffect, useState } from 'react';
import { ExternalLink, FileText, LoaderCircle } from 'lucide-react';
import { Button, buttonVariants } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import {
  apiErrorMessage,
  externalResumePdfUrl,
  profileService,
  type SavedResume,
} from '@/services/profileService';

interface ResumePreviewDialogProps {
  resume: SavedResume | null;
  onClose: () => void;
}

export function ResumePreviewDialog({ resume, onClose }: ResumePreviewDialogProps) {
  const [rawText, setRawText] = useState<string>('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!resume) return;

    if (typeof resume.rawText === 'string') {
      setRawText(resume.rawText);
      setLoading(false);
      setError(null);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);

    void (async () => {
      try {
        const data = await profileService.getResumeRaw(resume.id, controller.signal);
        if (!controller.signal.aborted) {
          setRawText(data.rawText ?? '');
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(apiErrorMessage(err, 'Không thể tải nội dung CV.'));
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    })();

    return () => controller.abort();
  }, [resume, reloadKey]);

  const pdfUrl = externalResumePdfUrl(resume?.fileUrl);

  return (
    <Dialog open={Boolean(resume)} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="flex max-h-[85vh] flex-col gap-0 overflow-hidden p-0 sm:max-w-2xl">
        <DialogHeader className="border-b px-5 py-4 pr-12">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2.5">
              <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-brand-orange/10 text-brand-orange">
                <FileText size={17} aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <DialogTitle className="truncate leading-snug" title={resume?.fileName}>
                  {resume?.fileName || 'Xem nội dung CV'}
                </DialogTitle>
                <DialogDescription className="mt-1 text-xs">
                  Nội dung văn bản được trích xuất dùng cho phân tích CV–JD.
                </DialogDescription>
              </div>
            </div>

            {pdfUrl && (
              <a
                href={pdfUrl}
                target="_blank"
                rel="noopener noreferrer"
                className={buttonVariants({ variant: 'outline', size: 'sm' })}
              >
                <ExternalLink size={13} aria-hidden="true" />
                Mở PDF gốc
              </a>
            )}
          </div>
        </DialogHeader>

        <div className="min-h-48 flex-1 overflow-y-auto px-5 py-4">
          {loading ? (
            <div role="status" className="flex items-center justify-center gap-2 py-12 text-sm text-muted-foreground">
              <LoaderCircle size={16} className="motion-safe:animate-spin" aria-hidden="true" />
              Đang tải nội dung CV…
            </div>
          ) : error ? (
            <div role="alert" className="space-y-3 rounded-xl border border-destructive/25 bg-destructive/5 p-4 text-sm">
              <p className="text-destructive">{error}</p>
              <Button type="button" variant="outline" size="sm" onClick={() => setReloadKey((k) => k + 1)}>
                Thử lại
              </Button>
            </div>
          ) : rawText.trim() ? (
            <pre className="font-sans text-sm leading-7 whitespace-pre-wrap wrap-anywhere text-foreground">
              {rawText}
            </pre>
          ) : (
            <p className="py-8 text-center text-sm text-muted-foreground">
              Chưa có nội dung văn bản được trích xuất cho CV này.
            </p>
          )}
        </div>

        <DialogFooter className="mx-0 mb-0 rounded-b-xl px-5 py-3">
          <Button type="button" variant="outline" onClick={onClose}>
            Đóng
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
