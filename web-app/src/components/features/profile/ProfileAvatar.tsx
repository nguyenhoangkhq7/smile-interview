'use client';

import { useRef } from 'react';
import { LoaderCircle } from 'lucide-react';
import { AvatarImage } from '@/components/ui/avatar';
import { Button } from '@/components/ui/button';
import { useProfileAvatar } from '@/hooks/useProfileAvatar';
import { resolveAvatarUrl, userInitials } from '@/services/profileService';
import type { User } from '@/store/authStore';

interface ProfileAvatarProps {
  user: User;
  onUserUpdated: (partial: Partial<User>) => void;
}

export function ProfileAvatar({ user, onUserUpdated }: ProfileAvatarProps) {
  const input = useRef<HTMLInputElement>(null);
  const { busy, error, upload, remove } = useProfileAvatar(onUserUpdated);
  const src = resolveAvatarUrl(user.avatarUrl);

  return (
    <div className="border-y bg-muted/30 px-4 py-4 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3.5">
          <AvatarImage
            key={src}
            src={src}
            alt="Ảnh đại diện hiện tại"
            className="grid size-14 shrink-0 place-items-center overflow-hidden rounded-full border border-brand-green/15 bg-brand-green-light text-lg font-semibold text-brand-green"
            fallback={<span aria-hidden="true">{userInitials(user.username)}</span>}
          />
          <div>
            <p className="text-sm font-medium">Ảnh đại diện</p>
            <p className="mt-1 text-xs text-muted-foreground">JPG, PNG, WebP hoặc GIF · Tối đa 2 MB</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Button type="button" variant="outline" className="h-9 px-3" disabled={busy} onClick={() => input.current?.click()}>
            {busy && <LoaderCircle className="motion-safe:animate-spin" aria-hidden="true" />}
            {user.avatarUrl ? 'Đổi ảnh' : 'Tải ảnh lên'}
          </Button>
          {user.avatarUrl && <Button type="button" variant="ghost" className="h-9 px-3 text-muted-foreground hover:text-destructive" disabled={busy} onClick={() => void remove()}>Xóa ảnh</Button>}
        </div>
        <input ref={input} type="file" hidden accept="image/jpeg,image/jpg,image/png,image/webp,image/gif" onChange={upload} />
      </div>
      {error && <p role="alert" className="mt-3 text-sm text-destructive">{error}</p>}
    </div>
  );
}
