'use client';

import { useState, type FormEvent } from 'react';
import { toast } from 'sonner';
import { apiErrorMessage, profileService } from '@/services/profileService';
import type { User } from '@/store/authStore';

export function usePersonalInfoEdit(user: User, onUserUpdated: (partial: Partial<User>) => void) {
  const [open, setOpen] = useState(false);
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function handleOpenChange(isOpen: boolean) {
    if (saving) return;
    if (isOpen) {
      setFullName(user.username ?? '');
      setPhone(user.phoneNumber ?? '');
      setError(null);
    }
    setOpen(isOpen);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    const name = fullName.trim();
    if (!name) {
      setError('Họ và tên không được để trống.');
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const updated = await profileService.updateProfile({ username: name, phoneNumber: phone.trim() });
      onUserUpdated({ username: updated.username, phoneNumber: updated.phoneNumber ?? null });
      setOpen(false);
      toast.success('Đã cập nhật thông tin cá nhân.');
    } catch (error) {
      setError(apiErrorMessage(error, 'Không thể lưu thông tin cá nhân. Vui lòng thử lại.'));
    } finally {
      setSaving(false);
    }
  }

  return { open, fullName, phone, saving, error, setFullName, setPhone, handleOpenChange, handleSubmit };
}
