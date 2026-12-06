'use client';

import { useProfileAccount } from '@/hooks/useProfileAccount';
import { useProfileResumes } from '@/hooks/useProfileResumes';
import { PersonalInfoCard } from './PersonalInfoCard';
import { ChangePasswordCard } from './ChangePasswordCard';
import { CvLibraryCard } from './CvLibraryCard';
import { ProfileNavigation, useProfileSection } from './ProfileNavigation';

export function ProfileView() {
  const { user, updateUser } = useProfileAccount();
  const section = useProfileSection();
  const library = useProfileResumes(Boolean(user) && section === 'cv-library');

  if (!user) return null;

  return (
    <div className="mx-auto w-full max-w-5xl px-4 pt-9 pb-14 sm:px-8 sm:pt-13 sm:pb-20">
      <header className="mb-7 border-b pb-6 sm:mb-8 sm:pb-7">
        <h1 className="font-heading text-3xl font-semibold tracking-tight sm:text-4xl">Hồ sơ cá nhân</h1>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
          Quản lý thông tin tài khoản và CV đã lưu.
        </p>
      </header>

      <div className="grid items-start gap-5 md:grid-cols-[14rem_minmax(0,1fr)] md:gap-8">
        <ProfileNavigation section={section} />
        {section === 'personal-info' && <PersonalInfoCard user={user} onUserUpdated={updateUser} />}
        {section === 'cv-library' && <CvLibraryCard library={library} />}
        {section === 'security' && <ChangePasswordCard />}
      </div>
    </div>
  );
}
