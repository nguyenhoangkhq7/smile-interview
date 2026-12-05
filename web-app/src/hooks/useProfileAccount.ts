'use client';

import { useEffect } from 'react';
import { toast } from 'sonner';
import { apiErrorMessage, profileService } from '@/services/profileService';
import { useAuthStore } from '@/store/authStore';

export function useProfileAccount() {
  const user = useAuthStore((state) => state.user);
  const updateUser = useAuthStore((state) => state.updateUser);
  const userId = user?.id;

  useEffect(() => {
    if (!userId) return;

    const controller = new AbortController();
    const initialUser = useAuthStore.getState().user;

    void profileService.getMe(controller.signal).then((profile) => {
      if (controller.signal.aborted || useAuthStore.getState().user !== initialUser) return;
      updateUser({
        username: profile.username,
        email: profile.email,
        role: profile.role,
        phoneNumber: profile.phoneNumber ?? null,
        avatarUrl: profile.avatarUrl ?? null,
        defaultResumeId: profile.defaultResumeId ?? null,
      });
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        toast.error(apiErrorMessage(error, 'Không thể tải thông tin tài khoản mới nhất.'));
      }
    });

    return () => controller.abort();
  }, [userId, updateUser]);

  return { user, updateUser };
}
