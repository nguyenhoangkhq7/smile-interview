import React, { useState } from 'react';
import { ChevronLeft, ChevronRight, ExternalLink, LoaderCircle, X, ZoomIn, ZoomOut } from 'lucide-react';
import { Document, Page, pdfjs } from 'react-pdf';
import { Button, buttonVariants } from '@/components/ui/button';
import { Dialog, DialogClose, DialogContent, DialogTitle } from '@/components/ui/dialog';

// Use the worker version installed with react-pdf.
pdfjs.GlobalWorkerOptions.workerSrc = `https://unpkg.com/pdfjs-dist@${pdfjs.version}/build/pdf.worker.min.mjs`;

interface PdfViewerModalProps {
  isOpen: boolean;
  onClose: () => void;
  pdfUrl: string;
  title?: string;
}

export const PdfViewerModal: React.FC<PdfViewerModalProps> = ({
  isOpen,
  onClose,
  pdfUrl,
  title = 'Xem tài liệu PDF',
}) => {
  const [numPages, setNumPages] = useState<number | null>(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [scale, setScale] = useState(1);
  const [loading, setLoading] = useState(true);

  if (!isOpen) return null;

  function onDocumentLoadSuccess({ numPages }: { numPages: number }) {
    setNumPages(numPages);
    setPageNumber(1);
    setLoading(false);
  }

  function changePage(offset: number) {
    setPageNumber((prevPageNumber) => {
      const target = prevPageNumber + offset;
      return numPages && target >= 1 && target <= numPages ? target : prevPageNumber;
    });
  }

  return (
    <Dialog open={isOpen} onOpenChange={open => { if (!open) onClose(); }}>
      <DialogContent
        showCloseButton={false}
        overlayClassName="z-[2000]"
        className="z-[2001] flex h-[85dvh] max-w-[56.25rem] flex-col gap-0 overflow-hidden p-0 sm:max-w-[56.25rem]"
      >
        <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-border-subtle px-4 py-3">
          <DialogTitle>{title}</DialogTitle>
          <div className="flex items-center gap-2">
            <a href={pdfUrl} target="_blank" rel="noopener noreferrer" className={buttonVariants({ variant: 'outline' })}>
              <ExternalLink aria-hidden="true" /> Mở tab mới
            </a>
            <DialogClose aria-label="Đóng tài liệu" render={<Button variant="ghost" size="icon" />}>
              <X aria-hidden="true" />
            </DialogClose>
          </div>
        </header>
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border-subtle bg-recessed px-4 py-2">
          <div role="group" aria-label="Thu phóng" className="flex items-center gap-1">
            <Button variant="outline" size="icon-sm" aria-label="Thu nhỏ" disabled={scale <= 0.5}
              onClick={() => setScale(prev => Math.max(0.5, prev - 0.1))}>
              <ZoomOut aria-hidden="true" />
            </Button>
            <span className="min-w-14 text-center text-xs tabular-nums text-text-secondary">{Math.round(scale * 100)}%</span>
            <Button variant="outline" size="icon-sm" aria-label="Phóng to" disabled={scale >= 2}
              onClick={() => setScale(prev => Math.min(2, prev + 0.1))}>
              <ZoomIn aria-hidden="true" />
            </Button>
          </div>
          <div role="group" aria-label="Điều hướng trang" className="flex items-center gap-2">
            <Button variant="outline" size="sm" disabled={pageNumber <= 1} onClick={() => changePage(-1)}>
              <ChevronLeft aria-hidden="true" /> Trước
            </Button>
            <span className="text-xs tabular-nums text-text-secondary">Trang {pageNumber} / {numPages || '-'}</span>
            <Button variant="outline" size="sm" disabled={!numPages || pageNumber >= numPages} onClick={() => changePage(1)}>
              Sau <ChevronRight aria-hidden="true" />
            </Button>
          </div>
        </div>
        <div className="relative min-h-0 flex-1 overflow-auto bg-recessed p-4 sm:p-6" aria-busy={loading}>
          {loading && (
            <div role="status" className="grid min-h-28 place-content-center justify-items-center gap-2 text-sm text-text-secondary">
              <LoaderCircle aria-hidden="true" className="size-6 motion-safe:animate-spin" />
              <p>Đang nạp tài liệu PDF...</p>
            </div>
          )}
          <div className="mx-auto w-max">
            <Document
              file={pdfUrl}
              onLoadSuccess={onDocumentLoadSuccess}
              onLoadError={(err) => {
                console.error('react-pdf Load Error:', err);
                setLoading(false);
              }}
              loading=""
            >
              <Page pageNumber={pageNumber} scale={scale} renderAnnotationLayer={false} renderTextLayer={false} loading="" />
            </Document>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
};

export default PdfViewerModal;
