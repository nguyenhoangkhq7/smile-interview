'use client';

import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { CheckCircle2 } from 'lucide-react';
import type { AdminUserRecord, AdminUserRole } from './types';

const input = 'mt-1 w-full rounded-lg bg-[#f1f3ff] dark:bg-muted p-2 text-sm';
const button = 'rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground hover:bg-primary-hover active:bg-primary-pressed disabled:opacity-60 cursor-pointer';

function Dialog({ title, busy, onClose, children }: {
  title: string; busy: boolean; onClose: () => void; children: ReactNode;
}) {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [busy, onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      className="fixed inset-0 z-[70] grid place-items-center bg-black/40 p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) onClose();
      }}
    >
      <div className="w-full max-w-md rounded-2xl bg-white dark:bg-card p-6 shadow-lg">
        <div className="mb-4 flex items-center justify-between gap-3">
          <h3 className="text-lg font-semibold">{title}</h3>
          <button type="button" onClick={onClose} disabled={busy} className="text-sm disabled:opacity-50 cursor-pointer">Đóng</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function LockAccountModal({ targetUser, busy, onClose, onConfirm }: {
  targetUser: AdminUserRecord; busy: boolean; onClose: () => void;
  onConfirm: (user: AdminUserRecord, reason?: string) => void;
}) {
  const [reason, setReason] = useState('');
  const locked = targetUser.status === 'LOCKED';

  return (
    <Dialog title={locked ? 'Mở khóa tài khoản' : 'Khóa tài khoản'} busy={busy} onClose={onClose}>
      <p className="mb-4 text-sm">
        {locked ? 'Khôi phục quyền đăng nhập cho ' : 'Vô hiệu hóa quyền đăng nhập và các phiên đang dùng của '}
        <strong>{targetUser.fullName}</strong>.
      </p>
      {!locked && (
        <label className="block text-sm">Lý do khóa (không bắt buộc)
          <textarea className={input} maxLength={500} rows={3} value={reason} onChange={event => setReason(event.target.value)} />
        </label>
      )}
      <div className="mt-4 flex justify-end">
        <button type="button" className={button} disabled={busy} onClick={() => onConfirm(targetUser, reason.trim() || undefined)}>
          {locked ? 'Mở khóa' : 'Khóa tài khoản'}
        </button>
      </div>
    </Dialog>
  );
}

export function AddAdminModal({ busy, onClose, onAddAdmin }: {
  busy: boolean; onClose: () => void;
  onAddAdmin: (payload: { fullName: string; email: string; role: 'ADMIN' | 'HR' }) => void;
}) {
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<'ADMIN' | 'HR'>('ADMIN');

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (fullName.trim() && email.trim()) onAddAdmin({ fullName: fullName.trim(), email: email.trim(), role });
  }

  return (
    <Dialog title="Thêm tài khoản nội bộ mới" busy={busy} onClose={onClose}>
      <form className="space-y-4" onSubmit={submit}>
        <label className="block text-sm">Họ và tên
          <input type="text" autoComplete="name" required maxLength={255} className={input}
            value={fullName} onChange={event => setFullName(event.target.value)} />
        </label>
        <label className="block text-sm">Email
          <input type="email" autoComplete="email" required maxLength={255} className={input}
            value={email} onChange={event => setEmail(event.target.value)} />
        </label>
        <label className="block text-sm">Vai trò
          <select className={input} value={role} onChange={event => setRole(event.target.value as 'ADMIN' | 'HR')}>
            <option value="ADMIN">Quản trị viên (ADMIN)</option>
            <option value="HR">Tuyển dụng (HR)</option>
          </select>
        </label>
        <p className="text-xs text-[#5c4039] dark:text-muted-foreground">Hệ thống tạo liên kết dùng một lần để tài khoản mới tự đặt mật khẩu.</p>
        <div className="flex justify-end"><button type="submit" className={button} disabled={busy}>Tạo tài khoản</button></div>
      </form>
    </Dialog>
  );
}

export function ChangeRoleModal({ targetUser, busy, onClose, onConfirm }: {
  targetUser: AdminUserRecord; busy: boolean; onClose: () => void;
  onConfirm: (user: AdminUserRecord, role: AdminUserRole) => void;
}) {
  const [role, setRole] = useState<AdminUserRole>(targetUser.role);

  return (
    <Dialog title="Thay đổi vai trò tài khoản" busy={busy} onClose={onClose}>
      <p className="mb-3 text-sm">
        Cập nhật vai trò cho <strong>{targetUser.fullName}</strong> ({targetUser.email}). Phiên đăng nhập hiện tại của tài khoản này sẽ bị thu hồi để áp dụng quyền mới.
      </p>
      <label className="block text-sm">Vai trò mới
        <select className={input} value={role} onChange={event => setRole(event.target.value as AdminUserRole)}>
          <option value="USER">Ứng viên (USER)</option>
          <option value="CANDIDATE">Ứng viên (CANDIDATE)</option>
          <option value="HR">Tuyển dụng (HR)</option>
          <option value="ADMIN">Quản trị viên (ADMIN)</option>
        </select>
      </label>
      <div className="mt-4 flex justify-end">
        <button type="button" className={button} disabled={busy || role === targetUser.role} onClick={() => onConfirm(targetUser, role)}>
          Lưu vai trò
        </button>
      </div>
    </Dialog>
  );
}

interface ActionToastProps {
  message: string | null;
}

export function ActionToast({ message }: ActionToastProps) {
  return (
    <div
      aria-live="polite"
      className={`pointer-events-none fixed bottom-6 right-6 z-50 flex items-center gap-2 rounded-xl bg-[#293041] px-4 py-3 text-[13px] font-medium text-[#edf0ff] shadow-xl transition-all duration-300 ${
        message ? 'translate-y-0 opacity-100' : 'translate-y-24 opacity-0'
      }`}
    >
      <CheckCircle2 className="size-5 text-[#95f8a7]" />
      <span>{message || 'Thao tác thành công'}</span>
    </div>
  );
}
