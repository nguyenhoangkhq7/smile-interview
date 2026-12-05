'use client';

import { useState, type FormEvent } from 'react';
import { Download, ExternalLink, Eye, FileText, Link2, Pencil, Plus, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { getStudyReferenceUrl, type StudyResource } from './studyPlan';
import { StudyAttachmentPreview, type StudyAttachmentPreviewSource } from './StudyAttachmentPreview';

export interface StudyTaskResourceActions {
  add: (title: string, url: string) => Promise<boolean>;
  update: (resource: StudyResource, title: string, url: string) => Promise<boolean>;
  upload: (file: File) => Promise<boolean>;
  download: (resource: StudyResource) => Promise<Blob>;
  remove: (resource: StudyResource) => void;
}

export function StudyTaskResources({ items, actions, disabled }: {
  items: readonly StudyResource[];
  actions: StudyTaskResourceActions;
  disabled: boolean;
}) {
  const [error, setError] = useState<string>();
  const [downloading, setDownloading] = useState<number | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [chosenFile, setChosenFile] = useState<File>();
  const [preview, setPreview] = useState<StudyAttachmentPreviewSource>();

  async function saveLink(event: FormEvent<HTMLFormElement>, item?: StudyResource) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const url = getStudyReferenceUrl(String(data.get('url') ?? '').trim());
    if (!url) {
      setError('Hãy nhập đường dẫn HTTP hoặc HTTPS hợp lệ.');
      return;
    }
    setError(undefined);
    const title = String(data.get('title') ?? '').trim() || 'Tài liệu tham khảo';
    const saved = item ? await actions.update(item, title, url) : await actions.add(title, url);
    if (saved) {
      if (item) setEditingId(null);
      else form.reset();
    } else setError('Không lưu được đường dẫn.');
  }

  async function uploadFile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get('file');
    if (!(file instanceof File) || !file.size) {
      setError('Hãy chọn một tệp có nội dung.');
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setError('Tệp đính kèm tối đa 10 MiB.');
      return;
    }
    setError(undefined);
    if (await actions.upload(file)) {
      form.reset();
      setChosenFile(undefined);
    } else setError('Không tải lên được tệp.');
  }

  async function download(item: StudyResource, blob?: Blob) {
    if (downloading !== null) return false;
    setError(undefined);
    setDownloading(item.id);
    try {
      const url = URL.createObjectURL(blob ?? await actions.download(item));
      const link = document.createElement('a');
      link.href = url;
      link.download = item.fileName ?? item.title;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      return true;
    } catch {
      setError('Không tải xuống được tài liệu.');
      return false;
    } finally {
      setDownloading(null);
    }
  }

  function viewAttachment(item: StudyResource) {
    let request: Promise<Blob> | undefined;
    setPreview({
      name: item.fileName ?? item.title,
      load: () => request ??= actions.download(item),
      download: blob => download(item, blob),
    });
  }

  return (
    <section className="grid gap-1.5">
      <h3 className="text-sm font-semibold">Tài liệu</h3>

      {items.length > 0 && (
        <ul className="grid gap-1">
          {items.map((item) => {
            const reference = item.url && getStudyReferenceUrl(item.url);
            if (editingId === item.id) {
              return (
                <li key={item.id} className="rounded-lg border p-2.5">
                  <form onSubmit={(event) => void saveLink(event, item)} className="space-y-2">
                    <fieldset disabled={disabled} className="space-y-2">
                      <Input name="title" aria-label="Sửa tên tài liệu" maxLength={255} defaultValue={item.title} />
                      <Input name="url" aria-label="Sửa đường dẫn tài liệu" type="url" maxLength={2048} defaultValue={item.url ?? ''} required />
                      <div className="flex justify-end gap-2">
                        <Button type="button" size="sm" variant="ghost" onClick={() => setEditingId(null)}>Hủy</Button>
                        <Button type="submit" size="sm" className="bg-(--practice-primary) hover:bg-(--practice-primary-hover)">Lưu đường dẫn</Button>
                      </div>
                    </fieldset>
                  </form>
                </li>
              );
            }
            return (
              <li
                key={item.id}
                className="flex min-w-0 items-center justify-between gap-2 rounded-md px-1.5 text-sm hover:bg-muted/65"
              >
                {reference ? (
                  <a
                    href={reference}
                    target="_blank"
                    rel="noopener noreferrer"
                    title={reference}
                    className="flex min-w-0 flex-1 items-center gap-2 py-1.5 hover:underline"
                  >
                    <Link2 size={15} className="shrink-0 text-muted-foreground" aria-hidden="true" />
                    <span className="truncate">{item.title}</span>
                    <ExternalLink size={12} className="shrink-0 text-muted-foreground" aria-hidden="true" />
                  </a>
                ) : item.fileName ? (
                  <div className="flex min-w-0 flex-1 items-center gap-2 py-1.5" title={item.fileName}>
                    <FileText size={15} className="shrink-0 text-muted-foreground" aria-hidden="true" />
                    <span className="truncate">{item.title}</span>
                  </div>
                ) : (
                  <span className="min-w-0 flex-1 truncate font-medium">{item.title}</span>
                )}
                <div className="flex shrink-0 gap-0.5">
                  {item.fileName && !reference && <>
                    <Button type="button" variant="ghost" size="icon-sm" aria-label={`Xem trước ${item.title}`}
                      onClick={() => viewAttachment(item)}><Eye aria-hidden="true" /></Button>
                    <Button type="button" variant="ghost" size="icon-sm" aria-label={`Tải xuống ${item.title}`}
                      disabled={downloading !== null} onClick={() => void download(item)}><Download aria-hidden="true" /></Button>
                  </>}
                  {reference && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      disabled={disabled}
                      aria-label={`Sửa tài liệu ${item.title}`}
                      onClick={() => setEditingId(item.id)}
                    >
                      <Pencil aria-hidden="true" />
                    </Button>
                  )}
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    disabled={disabled}
                    aria-label={`Xóa tài liệu ${item.title}`}
                    onClick={() => actions.remove(item)}
                    className="hover:text-destructive"
                  >
                    <Trash2 aria-hidden="true" />
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      <details className="group/resources">
        <summary className="flex min-h-7 w-fit cursor-pointer list-none items-center gap-1.5 rounded-md px-1.5 text-sm font-medium text-muted-foreground select-none hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
          <Plus size={14} className="group-open/resources:rotate-45" aria-hidden="true" />
          Thêm tài liệu
        </summary>
        <div className="mt-2 grid gap-3 rounded-lg border p-2.5 sm:grid-cols-2">
          <form onSubmit={(event) => void saveLink(event)}>
            <fieldset disabled={disabled} className="space-y-2">
              <legend className="text-xs font-medium text-muted-foreground">Liên kết</legend>
              <Input name="title" aria-label="Tên tài liệu" maxLength={255} placeholder="Tên tài liệu (tùy chọn)" />
              <Input name="url" aria-label="Đường dẫn tài liệu" type="url" maxLength={2048} placeholder="https://…" required />
              <Button type="submit" size="sm" variant="outline">Thêm liên kết</Button>
            </fieldset>
          </form>
          <form onSubmit={uploadFile} className="min-w-0">
            <fieldset disabled={disabled} className="min-w-0 space-y-2">
              <legend className="text-xs font-medium text-muted-foreground">Tệp đính kèm · tối đa 10 MiB</legend>
              <div className="flex min-w-0 items-center gap-1.5">
                <Input name="file" aria-label="Tệp ôn tập" type="file" required className="min-w-0 text-sm"
                  onChange={event => setChosenFile(event.target.files?.[0])} />
                {chosenFile && <Button type="button" variant="ghost" size="icon-sm"
                  aria-label={`Xem trước ${chosenFile.name}`}
                  onClick={() => setPreview({ name: chosenFile.name, load: () => Promise.resolve(chosenFile) })}>
                  <Eye aria-hidden="true" />
                </Button>}
              </div>
              <Button type="submit" size="sm" variant="outline">Tải tệp lên</Button>
            </fieldset>
          </form>
        </div>
      </details>
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
      {preview && <StudyAttachmentPreview source={preview} onClose={() => setPreview(undefined)} />}
    </section>
  );
}
