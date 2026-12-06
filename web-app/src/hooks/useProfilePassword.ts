'use client';

import { useState, type FormEvent } from 'react';
import { toast } from 'sonner';
import { apiErrorMessage, exceedsPasswordByteLimit, profileService, type ChangePasswordPayload } from '@/services/profileService';

const initialFields: ChangePasswordPayload = { currentPassword: '', newPassword: '', confirmPassword: '' };
export const MIN_PASSWORD_LENGTH = 8;

function validatePassword({ newPassword, confirmPassword }: ChangePasswordPayload) {
  if (newPassword.length < MIN_PASSWORD_LENGTH) return 'Mật khẩu mới phải có ít nhất 8 ký tự.';
  if (exceedsPasswordByteLimit(newPassword)) return 'Mật khẩu mới vượt quá giới hạn 72 byte.';
  if (newPassword !== confirmPassword) return 'Mật khẩu mới và xác nhận mật khẩu chưa khớp.';
  return null;
}

export function useProfilePassword() {
  const [fields, setFields] = useState(initialFields);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function updateField(field: keyof ChangePasswordPayload, value: string) {
    setFields((current) => ({ ...current, [field]: value }));
    setError(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const validationError = validatePassword(fields);
    setError(validationError);
    if (validationError) return;

    setBusy(true);
    try {
      await profileService.changePassword(fields);
      setFields(initialFields);
      toast.success('Đã đổi mật khẩu.');
    } catch (error) {
      setError(apiErrorMessage(error, 'Không thể đổi mật khẩu. Vui lòng kiểm tra mật khẩu hiện tại.'));
    } finally {
      setBusy(false);
    }
  }

  return { fields, updateField, busy, error, handleSubmit };
}
