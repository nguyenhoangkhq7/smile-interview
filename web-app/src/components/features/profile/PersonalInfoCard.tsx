'use client';

import { useEffect, useId, useState } from 'react';
import { Check, LoaderCircle, PencilLine, UserRound, X } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { apiErrorMessage, profileService } from '@/services/profileService';
import type { User } from '@/store/authStore';

interface PersonalInfoCardProps {
  user: User;
  onUserUpdated: (partial: Partial<User>) => void;
}

export function PersonalInfoCard({ user, onUserUpdated }: PersonalInfoCardProps) {
  const nameId = useId();
  const emailId = useId();
  const phoneId = useId();
  const roleId = useId();

  const [isEditing, setIsEditing] = useState(false);
  const [fullName, setFullName] = useState(user.username ?? '');
  const [phone, setPhone] = useState(user.phoneNumber ?? '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isEditing) {
      setFullName(user.username ?? '');
      setPhone(user.phoneNumber ?? '');
    }
  }, [user.username, user.phoneNumber, isEditing]);

  function handleCancel() {
    setFullName(user.username ?? '');
    setPhone(user.phoneNumber ?? '');
    setError(null);
    setIsEditing(false);
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (saving) return;

    const trimmedName = fullName.trim();
    if (!trimmedName) {
      setError('Họ và tên không được để trống.');
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const updated = await profileService.updateProfile({
        username: trimmedName,
        phoneNumber: phone.trim(),
      });
      onUserUpdated({
        username: updated.username,
        phoneNumber: updated.phoneNumber ?? null,
        avatarUrl: updated.avatarUrl ?? null,
      });
      setIsEditing(false);
      toast.success('Đã cập nhật thông tin cá nhân.');
    } catch (err) {
      const message = apiErrorMessage(err, 'Cập nhật thất bại. Vui lòng thử lại.');
      setError(message);
      toast.error(message);
    } finally {
      setSaving(false);
    }
  }

  const roleDisplay = user.role === 'ADMIN' ? 'Quản trị viên' : 'Ứng viên';

  return (
    <section className="rounded-2xl border bg-card p-5 shadow-2xs sm:p-6">
      <div className="flex items-start justify-between gap-3 border-b pb-4">
        <div className="flex min-w-0 flex-1 items-start gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-brand-orange/10 text-brand-orange">
            <UserRound size={17} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h2 className="text-base font-semibold tracking-tight text-foreground">Thông tin cá nhân</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Quản lý tên hiển thị và thông tin liên hệ của tài khoản.
            </p>
          </div>
        </div>

        {!isEditing ? (
          <Button type="button" variant="outline" size="sm" className="shrink-0" onClick={() => setIsEditing(true)}>
            <PencilLine size={14} aria-hidden="true" />
            Chỉnh sửa
          </Button>
        ) : (
          <Button type="button" variant="ghost" size="sm" className="shrink-0" onClick={handleCancel} disabled={saving}>
            <X size={14} aria-hidden="true" />
            Hủy
          </Button>
        )}
      </div>

      <form onSubmit={handleSubmit} className="mt-5 space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label htmlFor={nameId} className="block text-xs font-medium text-muted-foreground">
              Họ và tên
            </label>
            <Input
              id={nameId}
              type="text"
              value={fullName}
              onChange={(event) => {
                setFullName(event.target.value);
                if (error) setError(null);
              }}
              disabled={!isEditing || saving}
              maxLength={120}
              placeholder="Nhập họ và tên"
              className="h-10"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor={phoneId} className="block text-xs font-medium text-muted-foreground">
              Số điện thoại
            </label>
            <Input
              id={phoneId}
              type="tel"
              value={phone}
              onChange={(event) => setPhone(event.target.value)}
              disabled={!isEditing || saving}
              maxLength={50}
              placeholder={isEditing ? 'Ví dụ: 0901234567' : 'Chưa cập nhật'}
              className="h-10"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor={emailId} className="block text-xs font-medium text-muted-foreground">
              Email đăng nhập
            </label>
            <Input id={emailId} type="email" value={user.email ?? ''} disabled className="h-10" />
            <p className="text-[11px] text-muted-foreground">Email đăng nhập không thể thay đổi.</p>
          </div>

          <div className="space-y-1.5">
            <label htmlFor={roleId} className="block text-xs font-medium text-muted-foreground">
              Vai trò
            </label>
            <Input id={roleId} type="text" value={roleDisplay} disabled className="h-10" />
          </div>
        </div>

        {error && (
          <p role="alert" className="rounded-lg border border-destructive/25 bg-destructive/8 px-3 py-2 text-xs text-destructive">
            {error}
          </p>
        )}

        {isEditing && (
          <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
            <Button type="button" variant="outline" onClick={handleCancel} disabled={saving}>
              Hủy bỏ
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? (
                <LoaderCircle size={14} className="motion-safe:animate-spin" aria-hidden="true" />
              ) : (
                <Check size={14} aria-hidden="true" />
              )}
              {saving ? 'Đang lưu…' : 'Lưu thay đổi'}
            </Button>
          </div>
        )}
      </form>
    </section>
  );
}
