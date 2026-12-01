'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Camera, LoaderCircle, Mail, Phone, Plus, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { Badge } from '@/components/ui/badge';
import { Button, buttonVariants } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { apiErrorMessage, profileService, resolveAvatarUrl, userInitials } from '@/services/profileService';
import type { User } from '@/store/authStore';

const MAX_AVATAR_BYTES = 2 * 1024 * 1024;
const ALLOWED_AVATAR_TYPES = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp', 'image/gif'];

interface ProfileHeaderProps {
  user: User;
  onUserUpdated: (partial: Partial<User>) => void;
}

export function ProfileHeader({ user, onUserUpdated }: ProfileHeaderProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [avatarBusy, setAvatarBusy] = useState(false);
  const [avatarError, setAvatarError] = useState<string | null>(null);
  const [imageBroken, setImageBroken] = useState(false);

  const avatarSrc = resolveAvatarUrl(user.avatarUrl);
  useEffect(() => {
    setImageBroken(false);
  }, [avatarSrc]);

  async function handleFileChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;

    if (file.size > MAX_AVATAR_BYTES) {
      setAvatarError('Kích thước ảnh đại diện không được vượt quá 2MB.');
      return;
    }
    if (!ALLOWED_AVATAR_TYPES.includes(file.type.toLowerCase())) {
      setAvatarError('Chỉ chấp nhận định dạng ảnh JPG, PNG, WebP hoặc GIF.');
      return;
    }

    setAvatarBusy(true);
    setAvatarError(null);
    try {
      const updated = await profileService.uploadAvatar(file);
      onUserUpdated({ avatarUrl: updated.avatarUrl });
      toast.success('Đã cập nhật ảnh đại diện.');
    } catch (error) {
      const message = apiErrorMessage(error, 'Tải ảnh đại diện thất bại. Vui lòng thử lại.');
      setAvatarError(message);
      toast.error(message);
    } finally {
      setAvatarBusy(false);
    }
  }

  async function handleRemoveAvatar() {
    if (avatarBusy || !user.avatarUrl) return;
    setAvatarBusy(true);
    setAvatarError(null);
    try {
      const updated = await profileService.updateProfile({ avatarUrl: '' });
      onUserUpdated({ avatarUrl: updated.avatarUrl ?? null });
      toast.success('Đã xóa ảnh đại diện.');
    } catch (error) {
      const message = apiErrorMessage(error, 'Không thể xóa ảnh đại diện.');
      setAvatarError(message);
      toast.error(message);
    } finally {
      setAvatarBusy(false);
    }
  }

  const roleLabel = user.role === 'ADMIN' ? 'Quản trị viên' : 'Ứng viên';

  return (
    <section
      aria-label="Tổng quan tài khoản"
      className="relative overflow-hidden rounded-2xl border border-[#1f4b38]/20 bg-gradient-to-br from-[#113426] via-[#1c4735] to-[#294b3c] p-5 text-white shadow-sm sm:p-7 dark:border-border dark:from-[#162720] dark:via-[#1b2924] dark:to-[#1e252e]"
    >
      <div
        aria-hidden="true"
        className="pointer-events-none -right-14 -top-16 absolute size-56 rounded-full bg-white/8 blur-2xl"
      />
      <div className="relative flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 flex-col gap-4 sm:flex-row sm:items-center sm:gap-5">
          <div className="flex items-center gap-4">
            <div className="relative shrink-0">
              <div className="grid size-20 place-items-center overflow-hidden rounded-2xl border-2 border-white/25 bg-white/10 text-xl font-bold tracking-tight text-white shadow-inner sm:size-22">
                {avatarSrc && !imageBroken ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={avatarSrc}
                    alt={`Ảnh đại diện của ${user.username}`}
                    className="size-full object-cover"
                    referrerPolicy="no-referrer"
                    onError={() => setImageBroken(true)}
                  />
                ) : (
                  <span aria-hidden="true">{userInitials(user.username)}</span>
                )}
              </div>
              <button
                type="button"
                tabIndex={-1}
                aria-hidden="true"
                onClick={() => fileInputRef.current?.click()}
                disabled={avatarBusy}
                className="absolute -bottom-1.5 -right-1.5 grid size-8 place-items-center rounded-full border border-white/25 bg-[#294b3c] text-white shadow-md transition hover:bg-[#113426] disabled:opacity-60"
              >
                {avatarBusy ? (
                  <LoaderCircle size={14} className="motion-safe:animate-spin" aria-hidden="true" />
                ) : (
                  <Camera size={14} aria-hidden="true" />
                )}
              </button>
              <input
                ref={fileInputRef}
                type="file"
                className="hidden"
                accept="image/jpeg,image/jpg,image/png,image/webp,image/gif"
                onChange={handleFileChange}
              />
            </div>
          </div>

          <div className="min-w-0 space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge className="border-white/20 bg-white/15 text-emerald-100 hover:bg-white/20">
                {roleLabel}
              </Badge>
              {user.defaultResumeId && (
                <Badge className="border-emerald-300/30 bg-emerald-400/15 text-emerald-100">
                  Đã có CV mặc định
                </Badge>
              )}
            </div>
            <h1 className="truncate text-2xl font-bold tracking-tight sm:text-3xl" title={user.username}>
              {user.username}
            </h1>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-emerald-100/85 sm:text-sm">
              <span className="inline-flex min-w-0 items-center gap-1.5 break-all">
                <Mail size={14} className="shrink-0 opacity-80" aria-hidden="true" />
                {user.email}
              </span>
              {user.phoneNumber && (
                <span className="inline-flex items-center gap-1.5 tabular-nums">
                  <Phone size={14} className="shrink-0 opacity-80" aria-hidden="true" />
                  {user.phoneNumber}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2 pt-0.5">
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={avatarBusy}
                onClick={() => fileInputRef.current?.click()}
                className="h-7 bg-white/15 text-xs text-white hover:bg-white/25"
              >
                <Camera size={13} aria-hidden="true" />
                {avatarBusy ? 'Đang tải ảnh…' : 'Đổi ảnh đại diện'}
              </Button>
              {user.avatarUrl && (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={avatarBusy}
                  onClick={() => void handleRemoveAvatar()}
                  className="h-7 text-xs text-emerald-100/85 hover:bg-white/10 hover:text-white"
                >
                  <Trash2 size={13} aria-hidden="true" />
                  Xóa ảnh
                </Button>
              )}
            </div>
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2 sm:self-start">
          <Link
            href="/interview/new"
            className={cn(
              buttonVariants({ size: 'lg' }),
              'w-full bg-brand-orange text-primary-foreground shadow-sm hover:bg-brand-orange-hover sm:w-auto'
            )}
          >
            <Plus size={16} aria-hidden="true" />
            Tạo hồ sơ ứng tuyển
          </Link>
        </div>
      </div>

      {avatarError && (
        <p
          role="alert"
          className="relative mt-4 rounded-xl border border-red-300/35 bg-red-950/50 px-3.5 py-2 text-xs text-red-100"
        >
          {avatarError}
        </p>
      )}
    </section>
  );
}
