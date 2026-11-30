'use client';

import { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Document, Page, pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/TextLayer.css';
import { Button } from '@/components/ui/button';

pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString();

export default function StudyPdfPreview({ url, onError }: { url: string; onError: () => void }) {
  const container = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(0);

  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return (
    <>
      <div className="max-h-[54dvh] overflow-auto" ref={container}>
        <Document file={url} onLoadSuccess={({ numPages }) => setPages(numPages)} onLoadError={onError}
          loading={<p role="status" className="p-4">Đang mở PDF…</p>} error={null}>
          {width > 0 && pages > 0 && <Page pageNumber={page} width={width}
            renderAnnotationLayer={false} onLoadError={onError} onRenderError={onError} />}
        </Document>
      </div>
      {pages > 1 && <nav aria-label="Phân trang PDF" className="flex items-center justify-center gap-2 border-t bg-card p-1.5">
        <Button type="button" size="icon-sm" variant="ghost" aria-label="Trang trước" disabled={page === 1}
          onClick={() => setPage(current => current - 1)}><ChevronLeft /></Button>
        <span aria-live="polite" className="text-xs tabular-nums">{page} / {pages}</span>
        <Button type="button" size="icon-sm" variant="ghost" aria-label="Trang sau" disabled={page === pages}
          onClick={() => setPage(current => current + 1)}><ChevronRight /></Button>
      </nav>}
    </>
  );
}
