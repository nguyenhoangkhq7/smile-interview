'use client';

import { SegmentedControl, SegmentedControlItem } from '@/components/ui/segmented-control';
import { useState } from 'react';
import { Calendar, FileText, KeyRound, Lock, Unlock, UserCog, Video, X } from 'lucide-react';
import type { AdminUserDetail, AdminUserRecord } from './types';
import { userDate, userInitials } from './userDisplay';

const tabs = [
  { key: 'interviews', label: 'Phiên phỏng vấn' },
  { key: 'profiles', label: 'Hồ sơ' },
  { key: 'plans', label: 'Kế hoạch học tập' },
] as const;

interface UserDetailDrawerProps {
  detail?: AdminUserDetail;
  error?: string;
  busy: boolean;
  onClose: () => void;
  onResetPassword: (user: AdminUserRecord) => void;
  onRequestLockAction: (user: AdminUserRecord) => void;
  onRequestRoleChange: (user: AdminUserRecord) => void;
}

const entry =
  'flex items-center justify-between gap-3 rounded-xl border border-border-subtle bg-canvas px-3.5 py-2.5 transition-colors hover:bg-control-hover';
const action =
  'inline-flex items-center gap-1.5 rounded-lg border border-border-subtle bg-surface px-3 py-2 text-xs font-semibold text-text-primary transition-colors hover:bg-control-hover disabled:opacity-50';

export default function UserDetailDrawer({
  detail,
  error,
  busy,
  onClose,
  onResetPassword,
  onRequestLockAction,
  onRequestRoleChange,
}: UserDetailDrawerProps) {
  const [tab, setTab] = useState<(typeof tabs)[number]['key']>('interviews');
  const user = detail?.user;

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-control-hover/45 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="admin-user-detail-title"
    >
      <button
        type="button"
        tabIndex={-1}
        className="absolute inset-0 cursor-default"
        aria-label="Đóng chi tiết"
        onClick={onClose}
      />

      <div className="relative z-10 flex max-h-[85vh] w-full max-w-xl flex-col overflow-hidden rounded-2xl border border-border-subtle bg-surface shadow-popover">
        {/* Modal Header */}
        <header className="flex items-start justify-between gap-4 border-b border-border-subtle bg-canvas px-6 py-4">
          <div className="flex min-w-0 items-center gap-3.5">
            {user && (
              <span className="grid size-11 shrink-0 place-items-center rounded-full bg-recessed text-sm font-bold text-status-info">
                {userInitials(user.fullName)}
              </span>
            )}
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2
                  id="admin-user-detail-title"
                  className="truncate text-base font-bold text-text-primary"
                >
                  {user?.fullName ?? 'Chi tiết tài khoản'}
                </h2>
                {user && (
                  <>
                    <span
                      className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-bold ${
                        user.role === 'ADMIN'
                          ? 'bg-recessed text-status-info'
                          : 'bg-recessed text-text-secondary'
                      }`}
                    >
                      {user.role}
                    </span>
                    <span
                      className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-bold ${
                        user.status === 'ACTIVE'
                          ? 'bg-emerald-soft text-emerald-soft-text'
                          : 'bg-destructive-soft text-destructive'
                      }`}
                    >
                      {user.status === 'ACTIVE' ? 'Đang hoạt động' : 'Đã khóa'}
                    </span>
                  </>
                )}
              </div>
              {user && (
                <p className="mt-0.5 break-all text-xs text-text-secondary">
                  {user.email}
                  {user.phone && ' · ' + user.phone}
                </p>
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng"
            className="shrink-0 rounded-lg p-1.5 text-text-secondary transition-colors hover:bg-control-hover hover:text-text-primary"
          >
            <X className="size-5" />
          </button>
        </header>

        {/* Modal Body */}
        <div className="flex min-h-0 flex-1 flex-col px-6 py-4">
          {!detail && (
            <p
              role={error ? 'alert' : 'status'}
              className="py-8 text-center text-sm text-text-secondary"
            >
              {error ?? 'Đang tải chi tiết…'}
            </p>
          )}

          {detail && user && (
            <>
              {/* Quick Stats Strip */}
              <div className="grid grid-cols-3 gap-2.5 rounded-xl bg-recessed p-3 text-xs">
                <div className="flex items-center gap-2">
                  <Calendar className="size-4 shrink-0 text-status-info" />
                  <div>
                    <p className="text-[11px] text-text-secondary">Ngày tham gia</p>
                    <p className="font-semibold text-text-primary">{userDate(user.joinedAt)}</p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <FileText className="size-4 shrink-0 text-status-info" />
                  <div>
                    <p className="text-[11px] text-text-secondary">Hồ sơ ứng tuyển</p>
                    <p className="font-semibold text-text-primary">{user.profilesCount} hồ sơ</p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Video className="size-4 shrink-0 text-orange-soft-text" />
                  <div>
                    <p className="text-[11px] text-text-secondary">Phiên phỏng vấn</p>
                    <p className="font-semibold text-text-primary">{user.sessionsCount} phiên</p>
                  </div>
                </div>
                {user.lockReason && (
                  <p className="col-span-3 mt-1 border-t border-border-subtle pt-2 text-xs font-medium text-destructive">
                    Lý do khóa: {user.lockReason}
                  </p>
                )}
              </div>

              {/* Tabs */}
              <SegmentedControl
                className="mt-4 max-w-full"
                aria-label="Thông tin người dùng"
              >
                {tabs.map((item) => (
                  <SegmentedControlItem
                    key={item.key}
                    aria-pressed={tab === item.key}
                    onClick={() => setTab(item.key)}
                    className="text-xs"
                  >
                    <span>{item.label}</span>
                    <span className="rounded-full bg-recessed px-1.5 py-0.2 text-[10px] text-text-secondary">
                      {detail[item.key].length}
                    </span>
                  </SegmentedControlItem>
                ))}
              </SegmentedControl>

              {/* Scrollable Tab Content */}
              <div className="mt-3 max-h-[38vh] min-h-[140px] space-y-2 overflow-y-auto pr-1 text-sm">
                {!detail[tab].length && (
                  <p className="py-8 text-center text-xs text-text-secondary">
                    Chưa có dữ liệu trong mục này.
                  </p>
                )}

                {tab === 'interviews' &&
                  detail.interviews.map((interview) => (
                    <div className={entry} key={interview.id}>
                      <div className="min-w-0">
                        <p className="truncate text-xs font-semibold text-text-primary">
                          {interview.roleTitle || 'Phiên phỏng vấn'}
                        </p>
                        <p className="mt-0.5 text-[11px] text-text-secondary">
                          {userDate(interview.startedAt)}
                        </p>
                      </div>
                      <div className="flex shrink-0 items-center gap-2 text-xs">
                        {interview.score !== null && (
                          <span className="rounded-md bg-recessed px-2 py-0.5 text-[11px] font-bold text-status-info">
                            Điểm {interview.score}
                          </span>
                        )}
                        <span className="rounded-md bg-surface px-2 py-0.5 text-[11px] font-medium text-text-secondary shadow-card-nested">
                          {interview.status ?? 'Chưa rõ'}
                        </span>
                      </div>
                    </div>
                  ))}

                {tab === 'profiles' &&
                  detail.profiles.map((profile) => (
                    <div className={entry} key={profile.id}>
                      <div className="min-w-0">
                        <p className="truncate text-xs font-semibold text-text-primary">
                          {profile.title}
                        </p>
                        <p className="mt-0.5 truncate text-[11px] text-text-secondary">
                          {profile.roleTitle}
                        </p>
                      </div>
                      <span className="shrink-0 text-[11px] text-text-secondary">
                        {userDate(profile.createdAt)}
                      </span>
                    </div>
                  ))}

                {tab === 'plans' &&
                  detail.plans.map((plan) => (
                    <div className={entry} key={plan.id}>
                      <p className="truncate text-xs font-semibold text-text-primary">
                        {plan.title}
                      </p>
                      <span className="shrink-0 rounded-md bg-recessed px-2 py-0.5 text-[11px] font-semibold text-status-info">
                        {plan.completedTasks}/{plan.totalTasks} nhiệm vụ
                      </span>
                    </div>
                  ))}
              </div>
            </>
          )}
        </div>

        {/* Modal Footer */}
        {detail && user && (
          <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-border-subtle bg-canvas px-6 py-3.5">
            {!user.self ? (
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  className={action}
                  onClick={() => onRequestRoleChange(user)}
                >
                  <UserCog className="size-3.5 text-status-info" />
                  Đổi vai trò
                </button>
                <button
                  type="button"
                  disabled={busy || user.status === 'LOCKED'}
                  title={user.status === 'LOCKED' ? 'Mở khóa tài khoản trước khi đặt lại mật khẩu' : undefined}
                  className={action}
                  onClick={() => onResetPassword(user)}
                >
                  <KeyRound className="size-3.5 text-text-secondary" />
                  Đặt lại mật khẩu
                </button>
                <button
                  type="button"
                  disabled={busy}
                  className={
                    action +
                    (user.status === 'LOCKED'
                      ? ' border-emerald-soft-border text-emerald-soft-text'
                      : ' border-orange-soft-border text-orange-soft-text')
                  }
                  onClick={() => onRequestLockAction(user)}
                >
                  {user.status === 'LOCKED' ? (
                    <>
                      <Unlock className="size-3.5" />
                      Mở khóa tài khoản
                    </>
                  ) : (
                    <>
                      <Lock className="size-3.5" />
                      Khóa tài khoản
                    </>
                  )}
                </button>
              </div>
            ) : (
              <span className="text-xs text-text-secondary">Tài khoản quản trị đang đăng nhập</span>
            )}

            <button
              type="button"
              onClick={onClose}
              className="ml-auto rounded-lg border border-border-control bg-control px-4 py-2 text-xs font-semibold text-text-primary transition-colors hover:bg-control-hover active:bg-recessed"
            >
              Đóng
            </button>
          </footer>
        )}
      </div>
    </div>
  );
}
