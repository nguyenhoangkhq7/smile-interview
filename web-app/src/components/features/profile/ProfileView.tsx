'use client';

import { useCallback, useEffect, useState } from 'react';
import { useAuthStore } from '@/store/authStore';
import {
  apiErrorMessage,
  profileService,
  type ProfileWorkspaceSummary,
  type SavedResume,
} from '@/services/profileService';
import { ProfileHeader } from './ProfileHeader';
import { ProfileWorkspaceStats } from './ProfileWorkspaceStats';
import { PersonalInfoCard } from './PersonalInfoCard';
import { ChangePasswordCard } from './ChangePasswordCard';
import { CvLibraryCard } from './CvLibraryCard';

export function ProfileView() {
  const { user, updateUser } = useAuthStore();
  const [resumes, setResumes] = useState<SavedResume[]>([]);
  const [loadingResumes, setLoadingResumes] = useState(true);
  const [resumesError, setResumesError] = useState<string | null>(null);
  const [summary, setSummary] = useState<ProfileWorkspaceSummary | null>(null);
  const [loadingSummary, setLoadingSummary] = useState(true);
  const [reloadCount, setReloadCount] = useState(0);

  const loadData = useCallback(async (signal: AbortSignal) => {
    setLoadingResumes(true);
    setLoadingSummary(true);
    setResumesError(null);

    const [meRes, resumesRes, summaryRes] = await Promise.allSettled([
      profileService.getMe(signal),
      profileService.listResumes(signal),
      profileService.loadWorkspaceSummary(signal),
    ]);

    if (signal.aborted) return;

    if (meRes.status === 'fulfilled') {
      updateUser({
        username: meRes.value.username,
        email: meRes.value.email,
        role: meRes.value.role,
        phoneNumber: meRes.value.phoneNumber ?? null,
        avatarUrl: meRes.value.avatarUrl ?? null,
        defaultResumeId: meRes.value.defaultResumeId ?? null,
      });
    }

    if (resumesRes.status === 'fulfilled') {
      setResumes(resumesRes.value);
    } else {
      setResumesError(apiErrorMessage(resumesRes.reason, 'Không thể tải danh sách CV đã lưu.'));
    }
    setLoadingResumes(false);

    if (summaryRes.status === 'fulfilled') {
      setSummary(summaryRes.value);
    }
    setLoadingSummary(false);
  }, [updateUser]);

  useEffect(() => {
    const controller = new AbortController();
    void loadData(controller.signal);
    return () => controller.abort();
  }, [loadData, reloadCount]);

  if (!user) return null;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-7 sm:px-6 sm:py-9">
      <ProfileHeader user={user} onUserUpdated={updateUser} />

      <ProfileWorkspaceStats
        summary={summary}
        resumesCount={resumes.length}
        hasDefaultResume={Boolean(user.defaultResumeId)}
        loading={loadingSummary}
      />

      <div className="grid items-start gap-6 lg:grid-cols-12">
        <div className="space-y-6 lg:col-span-5">
          <PersonalInfoCard user={user} onUserUpdated={updateUser} />
          <ChangePasswordCard />
        </div>

        <div className="lg:col-span-7">
          <CvLibraryCard
            defaultResumeId={user.defaultResumeId ?? null}
            resumes={resumes}
            loadingResumes={loadingResumes}
            resumesError={resumesError}
            onRetryLoad={() => setReloadCount((c) => c + 1)}
            onDefaultResumeChanged={(defaultResumeId) => updateUser({ defaultResumeId })}
            onResumesChanged={setResumes}
          />
        </div>
      </div>
    </div>
  );
}
