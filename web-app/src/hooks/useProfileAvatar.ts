'use client';

import { useState, type ChangeEvent } from 'react';
import { toast } from 'sonner';
import { apiErrorMessage, profileService } from '@/services/profileService';
import type { User } from '@/store/authStore';

const MAX_AVATAR_BYTES = 2 * 1024 * 1024;
const AVATAR_TYPES = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp', 'image/gif'];

export function useProfileAvatar(onUserUpdated: (partial: Partial<User>) => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function updateAvatar(file: File | null) {
    setBusy(true);
    setError(null);
    try {
      const updated = file ? await profileService.uploadAvatar(file) : await profileService.updateProfile({ avatarUrl: '' });
      onUserUpdated({ avatarUrl: updated.avatarUrl ?? null });
      toast.success(file ? 'Đã cập nhật ảnh đại diện.' : 'Đã xóa ảnh đại diện.');
    } catch (error) {
      setError(apiErrorMessage(error, 'Không thể cập nhật ảnh đại diện. Vui lòng thử lại.'));
    } finally {
      setBusy(false);
    }
  }

  function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file || busy) return;
    if (file.size > MAX_AVATAR_BYTES) {
      setError('Kích thước ảnh đại diện không được vượt quá 2 MB.');
      return;
    }
    if (!AVATAR_TYPES.includes(file.type.toLowerCase())) {
      setError('Chỉ chấp nhận định dạng ảnh JPG, PNG, WebP hoặc GIF.');
      return;
    }
    void updateAvatar(file);
  }

  async function remove() {
    if (!busy) await updateAvatar(null);
  }

  return { busy, error, upload, remove };
}
