'use client';

import { useRef, useState } from 'react';
import { FileText, LoaderCircle, Upload } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Skeleton } from '@/components/ui/skeleton';
import type { useProfileResumes } from '@/hooks/useProfileResumes';
import type { SavedResume } from '@/services/profileService';
import { ResumeList } from './ResumeList';
import { ResumePreviewDialog } from './ResumePreviewDialog';

type ResumeLibrary = ReturnType<typeof useProfileResumes>;

export function CvLibraryCard({ library }: { library: ResumeLibrary }) {
  const fileInput = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<SavedResume | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<SavedResume | null>(null);
  const uploading = library.pending === 'upload';

  return (
    <section id="cv-library" aria-labelledby="cv-library-title" className="min-w-0 scroll-mt-24 rounded-2xl border bg-card shadow-2xs">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b px-4 py-5 sm:px-6">
        <div>
          <h2 id="cv-library-title" className="text-lg font-semibold tracking-tight">Thư viện CV</h2>
          <p className="mt-1 max-w-sm text-sm leading-relaxed text-muted-foreground">
            Tệp PDF tối đa 10 MB. CV tải lên sẽ được chọn sẵn khi tạo hồ sơ ứng tuyển mới.
          </p>
        </div>
        <Button type="button" className="h-10 px-4" disabled={!library.resumes || Boolean(library.pending)} onClick={() => fileInput.current?.click()}>
          {uploading ? <LoaderCircle className="motion-safe:animate-spin" aria-hidden="true" /> : <Upload aria-hidden="true" />}
          {uploading ? 'Đang tải CV…' : 'Tải CV lên'}
        </Button>
        <input ref={fileInput} type="file" hidden accept=".pdf,application/pdf" onChange={library.upload} />
      </div>
      <div className="px-4 py-4 sm:px-6">
        {library.error && <p role="alert" className="mb-3 rounded-lg border border-destructive/25 bg-destructive/5 px-3 py-2 text-sm text-destructive">{library.error}</p>}
        <LibraryContents library={library} onPreview={setPreview} onDelete={setDeleteTarget} />
      </div>
      <ResumePreviewDialog resume={preview} onClose={() => setPreview(null)} />
      <DeleteResumeDialog target={deleteTarget} busy={library.pending === 'delete'} onClose={() => setDeleteTarget(null)}
        onConfirm={async (target) => { await library.remove(target); setDeleteTarget(null); }} />
    </section>
  );
}

interface LibraryContentsProps {
  library: ResumeLibrary;
  onPreview: (resume: SavedResume) => void;
  onDelete: (resume: SavedResume) => void;
}

function LibraryContents({ library, onPreview, onDelete }: LibraryContentsProps) {
  if (library.loadError) {
    return (
      <div role="alert" className="flex flex-wrap items-center justify-between gap-3 py-2 text-sm">
        <p className="text-destructive">{library.loadError}</p>
        <Button type="button" variant="outline" onClick={library.retry}>Thử lại</Button>
      </div>
    );
  }
  if (!library.resumes) {
    return (
      <div role="status" className="space-y-2">
        <span className="sr-only">Đang tải danh sách CV…</span>
        <Skeleton className="h-16 rounded-lg" />
        <Skeleton className="h-16 rounded-lg" />
      </div>
    );
  }
  if (library.resumes.length === 0) {
    return (
      <div className="flex flex-col items-center rounded-xl border border-dashed bg-muted/20 px-4 py-9 text-center">
        <span className="mb-3 grid size-11 place-items-center rounded-xl bg-brand-green-light text-brand-green">
          <FileText size={21} aria-hidden="true" />
        </span>
        <p className="text-sm font-medium">Chưa có CV nào</p>
      </div>
    );
  }
  return <ResumeList resumes={library.resumes} defaultResumeId={library.defaultResumeId} busy={Boolean(library.pending)}
    onPreview={onPreview} onChangeDefault={library.setDefault} onDelete={onDelete} />;
}

interface DeleteResumeDialogProps {
  target: SavedResume | null;
  busy: boolean;
  onClose: () => void;
  onConfirm: (resume: SavedResume) => Promise<void>;
}

function DeleteResumeDialog({ target, busy, onClose, onConfirm }: DeleteResumeDialogProps) {
  return (
    <Dialog open={Boolean(target)} onOpenChange={(open) => { if (!open && !busy) onClose(); }}>
      <DialogContent className="sm:max-w-md" showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>Xóa CV khỏi thư viện?</DialogTitle>
          <DialogDescription className="wrap-anywhere">
            Bạn có chắc muốn xóa “{target?.fileName}”?
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button type="button" variant="outline" disabled={busy} onClick={onClose}>Hủy</Button>
          <Button type="button" variant="destructive" disabled={busy || !target} onClick={() => { if (target) void onConfirm(target); }}>
            {busy ? 'Đang xóa…' : 'Xóa CV'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
