'use client';

import { useEffect, useState } from 'react';
import dynamic from 'next/dynamic';
import Image from 'next/image';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Download } from 'lucide-react';

const StudyPdfPreview = dynamic(() => import('./StudyPdfPreview'), {
  ssr: false,
  loading: () => <p role="status" className="p-4">Đang mở PDF…</p>,
});

const previewMime: Readonly<Record<string, string>> = {
  pdf: 'application/pdf',
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  gif: 'image/gif',
  webp: 'image/webp',
  avif: 'image/avif',
  txt: 'text/plain',
  md: 'text/plain',
  csv: 'text/plain',
  json: 'text/plain',
};

type Preview = { url: string; type: 'pdf' | 'image' } | { text: string; type: 'text' };

export interface StudyAttachmentPreviewSource {
  name: string;
  load: () => Promise<Blob>;
  download?: (blob?: Blob) => Promise<boolean>;
}

export function StudyAttachmentPreview({ source, onClose }: {
  source: StudyAttachmentPreviewSource;
  onClose: () => void;
}) {
  const extension = source.name.split('.').pop()?.toLowerCase() ?? '';
  const mime = Object.hasOwn(previewMime, extension) ? previewMime[extension] : null;
  const [loaded, setLoaded] = useState<{ blob: Blob; preview: Preview }>();
  const [failed, setFailed] = useState(false);
  const [downloadState, setDownloadState] = useState<'idle' | 'pending' | 'failed'>('idle');

  useEffect(() => {
    if (!mime) return;
    let active = true;
    let url: string | undefined;
    async function load(mime: string) {
      try {
        const blob = await source.load();
        if (!active) return;
        if (mime === 'text/plain') {
          const text = await blob.text();
          if (active) setLoaded({ blob, preview: { type: 'text', text } });
          return;
        }
        if (mime === 'application/pdf') {
          const header = await blob.slice(0, 1024).text();
          if (!header.includes('%PDF-')) throw new Error('Invalid PDF header');
        }
        if (!active) return;
        url = URL.createObjectURL(blob.slice(0, blob.size, mime));
        setLoaded({ blob, preview: { url, type: mime === 'application/pdf' ? 'pdf' : 'image' } });
      } catch {
        if (active) setFailed(true);
      }
    }
    void load(mime);
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [source, mime]);

  async function downloadFile() {
    if (!source.download) return;
    setDownloadState('pending');
    setDownloadState(await source.download(loaded?.blob) ? 'idle' : 'failed');
  }

  const preview = loaded?.preview;
  return (
    <Dialog open onOpenChange={open => { if (!open) onClose(); }}>
      <DialogContent className="max-h-[90dvh] min-w-0 sm:max-w-3xl">
        <DialogTitle className="pr-8">Xem trước tệp đính kèm</DialogTitle>
        <DialogDescription className="wrap-anywhere">{source.name}</DialogDescription>
        {!mime ? <p>Định dạng này chưa hỗ trợ xem trước trong trình duyệt.</p> : failed
          ? <p role="alert" className="text-destructive">Không mở được bản xem trước của tệp này.</p>
          : !preview ? <p role="status">Đang tải bản xem trước…</p> : (
            <div className="min-w-0 overflow-hidden rounded-lg border bg-muted/30">
              {preview.type === 'pdf' && <StudyPdfPreview url={preview.url} onError={() => setFailed(true)} />}
              {preview.type === 'image' && <div className="relative h-[60dvh]">
                <Image src={preview.url} alt={source.name} className="object-contain" fill unoptimized onError={() => setFailed(true)} />
              </div>}
              {preview.type === 'text' && (
                <pre tabIndex={0} className="max-h-[60dvh] overflow-auto p-4 text-xs wrap-anywhere whitespace-pre-wrap">{preview.text}</pre>
              )}
            </div>
          )}
        {source.download && <div className="flex flex-wrap items-center justify-end gap-2">
          {downloadState === 'failed' && <p role="alert" className="mr-auto text-destructive">Không tải xuống được tài liệu.</p>}
          <Button type="button" variant="outline" disabled={downloadState === 'pending' || Boolean(mime && !loaded && !failed)} onClick={downloadFile}>
            <Download />Tải xuống
          </Button>
        </div>}
      </DialogContent>
    </Dialog>
  );
}
