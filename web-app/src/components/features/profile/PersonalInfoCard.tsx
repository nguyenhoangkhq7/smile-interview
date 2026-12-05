import { ProfileAvatar } from './ProfileAvatar';
import { EditPersonalInfoDialog } from './EditPersonalInfoDialog';
import type { User } from '@/store/authStore';

interface PersonalInfoCardProps {
  user: User;
  onUserUpdated: (partial: Partial<User>) => void;
}

export function PersonalInfoCard({ user, onUserUpdated }: PersonalInfoCardProps) {
  const details = [
    { label: 'Họ và tên', value: user.username },
    { label: 'Email đăng nhập', value: user.email },
    { label: 'Số điện thoại', value: user.phoneNumber },
  ];

  return (
    <section id="personal-info" aria-labelledby="personal-info-title" className="min-w-0 scroll-mt-24 overflow-hidden rounded-2xl border bg-card shadow-2xs">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 px-4 py-5 sm:px-6">
        <h2 id="personal-info-title" className="text-lg font-semibold tracking-tight">Thông tin cá nhân</h2>
        <EditPersonalInfoDialog user={user} onUserUpdated={onUserUpdated} />
      </div>
      <ProfileAvatar user={user} onUserUpdated={onUserUpdated} />
      <dl className="divide-y px-4 sm:px-6">
        {details.map(({ label, value }) => (
          <div key={label} className="grid gap-1.5 py-4 text-sm sm:grid-cols-[10rem_minmax(0,1fr)] sm:gap-4 sm:py-5">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className={value ? 'font-medium wrap-anywhere' : 'text-muted-foreground'}>
              {value || 'Chưa cập nhật'}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
