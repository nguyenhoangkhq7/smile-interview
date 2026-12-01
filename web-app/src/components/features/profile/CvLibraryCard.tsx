'use client';

import { useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import {
  ArrowRight,
  Check,
  ExternalLink,
  Eye,
  FileText,
  LoaderCircle,
  Search,
  Star,
  Trash2,
  Upload,
} from 'lucide-react';
import { toast } from 'sonner';
import { Badge } from '@/components/ui/badge';
import { Button, buttonVariants } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { formatProfileDate, searchText } from '@/components/features/applications/applicationUi';
import { cn } from '@/lib/utils';
import {
  apiErrorMessage,
  externalResumePdfUrl,
  profileService,
  type SavedResume,
} from '@/services/profileService';
import { ResumePreviewDialog } from './ResumePreviewDialog';

const MAX_CV_BYTES = 10 * 1024 * 1024;

interface CvLibraryCardProps {
  defaultResumeId: string | null;
  resumes: SavedResume[];
  loadingResumes: boolean;
  resumesError: string | null;
  onRetryLoad: () => void;
  onDefaultResumeChanged: (defaultResumeId: string | null) => void;
  onResumesChanged: React.Dispatch<React.SetStateAction<SavedResume[]>>;
}

export function CvLibraryCard({
  defaultResumeId,
  resumes,
  loadingResumes,
  resumesError,
  onRetryLoad,
  onDefaultResumeChanged,
  onResumesChanged,
}: CvLibraryCardProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [busyResumeId, setBusyResumeId] = useState<string | null>(null);
  const [cvError, setCvError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [previewResume, setPreviewResume] = useState<SavedResume | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<SavedResume | null>(null);

  const defaultResume = useMemo(
    () =>
      defaultResumeId
        ? resumes.find((item) => String(item.id) === String(defaultResumeId)) ?? null
        : null,
    [defaultResumeId, resumes]
  );

  const filteredResumes = useMemo(() => {
    const normalized = searchText(query.trim());
    if (!normalized) return resumes;
    return resumes.filter((item) => searchText(item.fileName).includes(normalized));
  }, [query, resumes]);

  async function handleUploadDefaultCv(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;

    if (file.size > MAX_CV_BYTES) {
      setCvError('Kích thước tệp CV không được vượt quá 10MB.');
      return;
    }
    if (file.type !== 'application/pdf' && !/\.pdf$/i.test(file.name)) {
      setCvError('CV phải ở định dạng PDF (.pdf).');
      return;
    }

    setUploading(true);
    setCvError(null);
    try {
      const result = await profileService.uploadDefaultResume(file);
      if (result.resume) {
        onResumesChanged((prev) => [
          result.resume,
          ...prev.filter((item) => String(item.id) !== String(result.resume.id)),
        ]);
      }
      onDefaultResumeChanged(String(result.defaultResumeId));
      toast.success('Đã tải lên và đặt làm CV mặc định.');
    } catch (err) {
      const message = apiErrorMessage(err, 'Tải CV lên thất bại. Vui lòng thử lại.');
      setCvError(message);
      toast.error(message);
    } finally {
      setUploading(false);
    }
  }

  async function handleSetDefault(resumeId: string | null) {
    if (busyResumeId || uploading) return;
    setBusyResumeId(resumeId ?? 'clear');
    setCvError(null);
    try {
      const updated = await profileService.updateProfile({
        defaultResumeId: resumeId ?? '',
      });
      onDefaultResumeChanged(updated.defaultResumeId ?? null);
      toast.success(resumeId ? 'Đã đặt làm CV mặc định.' : 'Đã bỏ chọn CV mặc định.');
    } catch (err) {
      const message = apiErrorMessage(err, 'Không thể cập nhật CV mặc định.');
      setCvError(message);
      toast.error(message);
    } finally {
      setBusyResumeId(null);
    }
  }

  async function handleConfirmDelete() {
    if (!deleteTarget || busyResumeId) return;
    const target = deleteTarget;
    setBusyResumeId(target.id);
    setCvError(null);
    try {
      await profileService.deleteResume(target.id);
      onResumesChanged((prev) => prev.filter((item) => String(item.id) !== String(target.id)));
      if (defaultResumeId && String(defaultResumeId) === String(target.id)) {
        onDefaultResumeChanged(null);
      }
      setDeleteTarget(null);
      toast.success(`Đã xóa CV "${target.fileName}".`);
    } catch (err) {
      const message = apiErrorMessage(
        err,
        'Không thể xóa CV này. CV có thể đang được dùng bởi hồ sơ ứng tuyển.'
      );
      setCvError(message);
      toast.error(message);
      setDeleteTarget(null);
    } finally {
      setBusyResumeId(null);
    }
  }

  const defaultPdfUrl = externalResumePdfUrl(defaultResume?.fileUrl);

  return (
    <section id="cv-library" className="scroll-mt-24 rounded-2xl border bg-card p-5 shadow-2xs sm:p-6">
      <div className="flex flex-col justify-between gap-3 border-b pb-4 sm:flex-row sm:items-start">
        <div className="flex min-w-0 flex-1 items-start gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-brand-orange/10 text-brand-orange">
            <FileText size={17} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h2 className="text-base font-semibold tracking-tight text-foreground">
              CV mặc định &amp; Thư viện CV
            </h2>
            <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
              CV mặc định giúp chọn nhanh khi phân tích CV–JD và tạo phỏng vấn mới. Mọi CV bạn đã tải lên đều được lưu tại đây.
            </p>
          </div>
        </div>

        <Button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          disabled={uploading}
          className="shrink-0 self-start bg-brand-orange text-primary-foreground hover:bg-brand-orange-hover"
        >
          {uploading ? (
            <LoaderCircle size={14} className="motion-safe:animate-spin" aria-hidden="true" />
          ) : (
            <Upload size={14} aria-hidden="true" />
          )}
          {uploading ? 'Đang kiểm tra & tải lên…' : 'Tải CV mới (PDF)'}
        </Button>

        <input
          ref={fileInputRef}
          type="file"
          className="hidden"
          accept=".pdf,application/pdf"
          onChange={handleUploadDefaultCv}
        />
      </div>

      {cvError && (
        <div
          role="alert"
          className="mt-4 rounded-xl border border-destructive/25 bg-destructive/8 px-3.5 py-2.5 text-xs text-destructive"
        >
          {cvError}
        </div>
      )}

      {/* Active Default CV Spotlight */}
      <div className="mt-5">
        <div className="mb-2 flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            CV mặc định hiện tại
          </h3>
          <Link
            href="/interview/new"
            className="inline-flex items-center gap-1 text-xs font-medium text-brand-orange hover:underline"
          >
            Dùng ngay tại Tạo hồ sơ
            <ArrowRight size={12} aria-hidden="true" />
          </Link>
        </div>

        {loadingResumes && !resumes.length ? (
          <Skeleton className="h-24 rounded-xl border" />
        ) : defaultResume ? (
          <div className="flex flex-col gap-3 rounded-xl border border-brand-orange/30 bg-brand-orange/5 p-4">
            <div className="flex min-w-0 items-start gap-3">
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-brand-orange/15 text-brand-orange">
                <FileText size={19} aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="min-w-0 break-all text-sm font-semibold text-foreground" title={defaultResume.fileName}>
                    {defaultResume.fileName}
                  </p>
                  <Badge className="shrink-0 bg-brand-orange/15 text-brand-orange hover:bg-brand-orange/15">
                    <Star size={11} aria-hidden="true" />
                    Mặc định
                  </Badge>
                </div>
                <p className="mt-1 text-xs text-muted-foreground">
                  Ngày lưu: {formatProfileDate(defaultResume.createdAt)}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 border-t border-brand-orange/15 pt-3">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setPreviewResume(defaultResume)}
              >
                <Eye size={13} aria-hidden="true" />
                Xem nội dung
              </Button>
              {defaultPdfUrl && (
                <a
                  href={defaultPdfUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={buttonVariants({ variant: 'outline', size: 'sm' })}
                >
                  <ExternalLink size={13} aria-hidden="true" />
                  Mở PDF
                </a>
              )}
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={busyResumeId !== null}
                onClick={() => void handleSetDefault(null)}
                className="ml-auto text-muted-foreground hover:text-foreground"
              >
                Bỏ mặc định
              </Button>
            </div>
          </div>
        ) : (
          <div className="rounded-xl border border-dashed bg-muted/25 px-4 py-5 text-center">
            <p className="text-sm font-medium text-foreground">
              {defaultResumeId ? 'Không tìm thấy CV mặc định trong thư viện.' : 'Bạn chưa chọn CV mặc định'}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              Tải lên CV PDF mới (tối đa 10MB) hoặc chọn một CV đã lưu bên dưới để dùng nhanh khi tạo hồ sơ ứng tuyển.
            </p>
          </div>
        )}
      </div>

      {/* Saved Resumes List */}
      <div className="mt-6 space-y-3 border-t pt-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Danh sách CV đã lưu ({resumes.length})
          </h3>
          {resumes.length > 4 && (
            <div className="relative w-full sm:w-60">
              <Search
                size={14}
                aria-hidden="true"
                className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground"
              />
              <Input
                type="search"
                aria-label="Tìm CV theo tên tệp"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Tìm theo tên CV…"
                className="h-8 pl-8 text-xs"
              />
            </div>
          )}
        </div>

        {resumesError ? (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-destructive/25 bg-destructive/5 p-3.5 text-xs">
            <p className="text-destructive">{resumesError}</p>
            <Button type="button" variant="outline" size="sm" onClick={onRetryLoad}>
              Thử lại
            </Button>
          </div>
        ) : loadingResumes && !resumes.length ? (
          <div className="space-y-2">
            {[0, 1].map((idx) => (
              <Skeleton key={idx} className="h-14 rounded-xl border" />
            ))}
          </div>
        ) : resumes.length === 0 ? (
          <p className="rounded-xl border bg-muted/20 px-4 py-6 text-center text-xs text-muted-foreground">
            Chưa có CV nào được lưu. Khi bạn tải CV ở đây hoặc khi tạo hồ sơ ứng tuyển, CV sẽ hiển thị tại đây.
          </p>
        ) : filteredResumes.length === 0 ? (
          <p className="rounded-xl border border-dashed px-4 py-5 text-center text-xs text-muted-foreground">
            Không tìm thấy CV khớp với “{query}”.
          </p>
        ) : (
          <ul className="max-h-96 divide-y overflow-y-auto rounded-xl border">
            {filteredResumes.map((resume) => {
              const isDefault = Boolean(defaultResumeId && String(resume.id) === String(defaultResumeId));
              const isBusy = busyResumeId === resume.id;
              return (
                <li
                  key={resume.id}
                  className={cn(
                    'flex flex-col justify-between gap-3 px-4 py-3 transition-colors sm:flex-row sm:items-center',
                    isDefault ? 'bg-brand-orange/4' : 'hover:bg-muted/30'
                  )}
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <FileText
                      size={16}
                      aria-hidden="true"
                      className={cn('shrink-0', isDefault ? 'text-brand-orange' : 'text-muted-foreground')}
                    />
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="truncate text-sm font-medium text-foreground" title={resume.fileName}>
                          {resume.fileName}
                        </p>
                        {isDefault && (
                          <Badge variant="secondary" className="bg-brand-orange/15 text-brand-orange">
                            Mặc định
                          </Badge>
                        )}
                      </div>
                      <p className="text-xs text-muted-foreground">
                        Lưu ngày {formatProfileDate(resume.createdAt)}
                      </p>
                    </div>
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                    {!isDefault && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={busyResumeId !== null || uploading}
                        onClick={() => void handleSetDefault(resume.id)}
                      >
                        {isBusy ? (
                          <LoaderCircle size={13} className="motion-safe:animate-spin" aria-hidden="true" />
                        ) : (
                          <Check size={13} aria-hidden="true" />
                        )}
                        Đặt mặc định
                      </Button>
                    )}
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setPreviewResume(resume)}
                      aria-label={`Xem nội dung ${resume.fileName}`}
                    >
                      <Eye size={14} aria-hidden="true" />
                      Xem
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={busyResumeId !== null || uploading}
                      onClick={() => setDeleteTarget(resume)}
                      aria-label={`Xóa ${resume.fileName}`}
                      className="text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                    >
                      <Trash2 size={14} aria-hidden="true" />
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <ResumePreviewDialog resume={previewResume} onClose={() => setPreviewResume(null)} />

      <Dialog open={Boolean(deleteTarget)} onOpenChange={(open) => !busyResumeId && !open && setDeleteTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Xóa CV khỏi thư viện?</DialogTitle>
            <DialogDescription>
              Bạn có chắc muốn xóa “{deleteTarget?.fileName}”? Nếu CV này đang được sử dụng bởi một hồ sơ ứng tuyển, hệ thống sẽ giữ lại để bảo toàn lịch sử phỏng vấn.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              disabled={busyResumeId !== null}
              onClick={() => setDeleteTarget(null)}
            >
              Hủy
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={busyResumeId !== null}
              onClick={() => void handleConfirmDelete()}
            >
              {busyResumeId ? 'Đang xóa…' : 'Xóa CV'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}
