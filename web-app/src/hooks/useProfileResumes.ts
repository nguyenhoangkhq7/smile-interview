'use client';

import { useEffect, useState, type ChangeEvent } from 'react';
import { toast } from 'sonner';
import { apiErrorMessage, profileService, type SavedResume } from '@/services/profileService';
import { useAuthStore } from '@/store/authStore';

const MAX_CV_BYTES = 10 * 1024 * 1024;
const loadFallback = 'Không thể tải danh sách CV. Vui lòng thử lại.';

function validateResume(file: File) {
  if (file.size > MAX_CV_BYTES) return 'Kích thước tệp CV không được vượt quá 10 MB.';
  if (file.type !== 'application/pdf' && !/\.pdf$/i.test(file.name)) return 'CV phải ở định dạng PDF.';
  return null;
}

export function useProfileResumes(active: boolean) {
  const defaultResumeId = useAuthStore((state) => state.user?.defaultResumeId ?? null);
  const updateUser = useAuthStore((state) => state.updateUser);
  const [resumes, setResumes] = useState<SavedResume[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<'upload' | 'default' | 'delete' | null>(null);
  const loading = active && !resumes && !loadError;

  useEffect(() => {
    if (!loading) return;
    const controller = new AbortController();
    void profileService.listResumes(controller.signal).then((items) => {
      if (!controller.signal.aborted) setResumes(items);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setLoadError(apiErrorMessage(error, loadFallback));
    });
    return () => controller.abort();
  }, [loading]);

  async function mutate(action: NonNullable<typeof pending>, run: () => Promise<void>, fallback: string) {
    if (pending) return;
    setPending(action);
    setError(null);
    try {
      await run();
    } catch (error) {
      setError(apiErrorMessage(error, fallback));
    } finally {
      setPending(null);
    }
  }

  function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    const validationError = validateResume(file);
    if (validationError) {
      setError(validationError);
      return;
    }
    void mutate('upload', async () => {
      const result = await profileService.uploadDefaultResume(file);
      const uploaded = result.resume;
      if (uploaded) {
        setResumes((current) => [uploaded, ...(current ?? []).filter(({ id }) => String(id) !== String(uploaded.id))]);
      }
      updateUser({ defaultResumeId: String(result.defaultResumeId) });
      toast.success('Đã tải lên và đặt làm CV mặc định.');
    }, 'Không thể tải CV lên. Vui lòng thử lại.');
  }

  function setDefault(id: string | null) {
    void mutate('default', async () => {
      const updated = await profileService.updateProfile({ defaultResumeId: id ?? '' });
      updateUser({ defaultResumeId: updated.defaultResumeId ?? null });
      toast.success(id ? 'Đã đặt làm CV mặc định.' : 'Đã bỏ chọn CV mặc định.');
    }, 'Không thể cập nhật CV mặc định.');
  }

  function remove(resume: SavedResume) {
    return mutate('delete', async () => {
      await profileService.deleteResume(resume.id);
      setResumes((current) => (current ?? []).filter(({ id }) => String(id) !== String(resume.id)));
      const activeDefaultId = useAuthStore.getState().user?.defaultResumeId;
      if (activeDefaultId && String(activeDefaultId) === String(resume.id)) {
        updateUser({ defaultResumeId: null });
      }
      toast.success('Đã xóa CV.');
    }, 'Không thể xóa CV. CV có thể đang được dùng trong một hồ sơ ứng tuyển.');
  }

  return { resumes, defaultResumeId, loadError, error, pending, upload, setDefault, remove, retry: () => setLoadError(null) };
}
