'use client';

import { useState } from 'react';
import { Menu } from '@base-ui/react/menu';
import { Check, Ellipsis, Eye, FileText, Search, Star, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { formatProfileDate, searchText } from '@/components/features/applications/applicationUi';
import { cn } from '@/lib/utils';
import type { SavedResume } from '@/services/profileService';

interface ResumeListProps {
  resumes: SavedResume[];
  defaultResumeId: string | null;
  busy: boolean;
  onPreview: (resume: SavedResume) => void;
  onChangeDefault: (id: string | null) => void;
  onDelete: (resume: SavedResume) => void;
}

export function ResumeList({ resumes, defaultResumeId, busy, onPreview, onChangeDefault, onDelete }: ResumeListProps) {
  const [query, setQuery] = useState('');
  const showSearch = resumes.length > 4 || Boolean(query);
  const search = searchText(query.trim());
  const isDefault = (item: SavedResume) => Boolean(defaultResumeId) && String(item.id) === String(defaultResumeId);
  const visibleResumes = resumes.filter((item) => searchText(item.fileName).includes(search))
    .sort((a, b) => Number(isDefault(b)) - Number(isDefault(a)));

  return (
    <div>
      {showSearch && (
        <div className="relative mb-2 w-full sm:max-w-xs">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input type="search" aria-label="Tìm CV theo tên tệp" placeholder="Tìm theo tên CV…"
            className="h-10 pl-9" value={query} onChange={(event) => setQuery(event.target.value)} />
        </div>
      )}
      {visibleResumes.length === 0 ? (
        <p role="status" className="py-5 text-center text-sm text-muted-foreground">Không tìm thấy CV phù hợp.</p>
      ) : (
        <ul aria-label="CV đã lưu" className="divide-y">
          {visibleResumes.map((item) => (
            <ResumeRow key={item.id} resume={item} isDefault={isDefault(item)} busy={busy}
              onPreview={() => onPreview(item)} onChangeDefault={() => onChangeDefault(isDefault(item) ? null : item.id)}
              onDelete={() => onDelete(item)} />
          ))}
        </ul>
      )}
    </div>
  );
}

interface ResumeRowProps {
  resume: SavedResume;
  isDefault: boolean;
  busy: boolean;
  onPreview: () => void;
  onChangeDefault: () => void;
  onDelete: () => void;
}

function ResumeRow({ resume, isDefault, busy, onPreview, onChangeDefault, onDelete }: ResumeRowProps) {
  return (
    <li className="flex items-center justify-between gap-2.5 py-3.5 sm:gap-4">
      <div className="flex min-w-0 items-start gap-2.5 sm:items-center sm:gap-3">
        <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-muted text-muted-foreground sm:size-10">
          <FileText className="size-4" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <p className="text-sm font-medium wrap-anywhere">{resume.fileName}</p>
          <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
            <span>Lưu ngày {formatProfileDate(resume.createdAt)}</span>
            {isDefault && <span className="inline-flex items-center gap-1 rounded-full bg-brand-green-light px-2 py-0.5 font-medium text-brand-green"><Check className="size-3" aria-hidden="true" />Mặc định</span>}
          </div>
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-0.5 sm:gap-1.5">
        <Button type="button" variant="ghost" onClick={onPreview} aria-label={`Xem nội dung ${resume.fileName}`} className="h-9 px-1.5 sm:px-3">
          <Eye className="hidden sm:block" aria-hidden="true" />
          Xem
        </Button>
        <ResumeActions filename={resume.fileName} isDefault={isDefault} busy={busy} onChangeDefault={onChangeDefault} onDelete={onDelete} />
      </div>
    </li>
  );
}

type ResumeActionsProps = Pick<ResumeRowProps, 'isDefault' | 'busy' | 'onChangeDefault' | 'onDelete'> & { filename: string };
const menuItem = 'flex cursor-default items-center gap-2 rounded-md px-2.5 py-2 text-sm outline-none data-highlighted:bg-muted data-disabled:opacity-50';

function ResumeActions({ filename, isDefault, busy, onChangeDefault, onDelete }: ResumeActionsProps) {
  return (
    <Menu.Root>
      <Menu.Trigger render={<Button type="button" size="icon-lg" variant="ghost" />}
        aria-label={`Thao tác với ${filename}`} title="Thao tác khác">
        <Ellipsis aria-hidden="true" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner align="end" sideOffset={5} className="z-40">
          <Menu.Popup className="min-w-40 rounded-lg border bg-popover p-1 text-popover-foreground shadow-lg outline-none">
            <Menu.Item className={menuItem} disabled={busy} onClick={onChangeDefault}>
              <Star className="size-4" aria-hidden="true" />
              {isDefault ? 'Bỏ mặc định' : 'Đặt làm mặc định'}
            </Menu.Item>
            <Menu.Item className={cn(menuItem, 'text-destructive')} disabled={busy} onClick={onDelete}>
              <Trash2 className="size-4" aria-hidden="true" />
              Xóa CV
            </Menu.Item>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}
