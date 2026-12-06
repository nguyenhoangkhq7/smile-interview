'use client';

import { EmptyState } from '@/components/ui/empty-state';
import { ChevronLeft, ChevronRight, Eye, FileText, Lock, LockOpen, RefreshCw, UserCog, Video } from 'lucide-react';
import type { AdminUserRecord, AdminUserRole } from './types';
import { userDate, userInitials } from './userDisplay';

interface UsersTableProps {
  users: AdminUserRecord[];
  totalCatalogCount: number;
  page: number;
  pageSize: number;
  selectedUserKey: string | null;
  onSelectUser: (userKey: string) => void;
  onRequestToggleLock: (user: AdminUserRecord) => void;
  onRequestRoleChange: (user: AdminUserRecord) => void;
  onRefresh: () => void;
  onPageChange: (page: number) => void;
}

const ROLE_BADGE: Record<AdminUserRole, { label: string; className: string }> = {
  ADMIN: { label: 'Quản trị viên', className: 'bg-status-info/10 text-status-info' },
  USER: { label: 'Ứng viên', className: 'bg-recessed text-text-primary' },
};

const columns = ['Người dùng', 'Số hồ sơ', 'Phiên phỏng vấn', 'Vai trò', 'Trạng thái', 'Ngày tham gia', 'Thao tác'];
const numbers = new Intl.NumberFormat('vi-VN');
const action = 'rounded-lg p-1.5 text-status-info hover:bg-control-hover';
const pagination = 'flex size-8 items-center justify-center rounded-lg bg-recessed disabled:opacity-40';

export default function UsersTable({
  users, totalCatalogCount, page, pageSize, selectedUserKey, onSelectUser, onRequestToggleLock, onRequestRoleChange, onRefresh, onPageChange,
}: UsersTableProps) {
  const pageCount = Math.max(1, Math.ceil(totalCatalogCount / pageSize));
  const offset = (page - 1) * pageSize;
  const start = users.length ? offset + 1 : 0;
  const end = users.length ? offset + users.length : 0;

  return (
    <div className="overflow-hidden rounded-xl bg-surface shadow-card-nested">
      <div className="flex items-center justify-between bg-recessed px-6 py-3">
        <div className="flex items-center gap-2">
          <h2 className="font-semibold text-text-primary">Danh sách tài khoản</h2>
          <span className="rounded-full bg-recessed px-2.5 py-0.5 text-xs">{numbers.format(totalCatalogCount)}</span>
        </div>
        <button type="button" onClick={onRefresh} aria-label="Làm mới danh sách" className={action}><RefreshCw className="size-4" /></button>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-205 text-left text-sm">
          <thead className="bg-recessed text-xs uppercase tracking-wide text-text-secondary">
            <tr>{columns.map((column, index) => <th key={column} scope="col"
              className={index === columns.length - 1 ? 'px-5 py-3 text-right' : 'px-5 py-3'}>{column}</th>)}</tr>
          </thead>
          <tbody className="divide-y divide-border-strong">
            {!users.length && <tr><td colSpan={7} className="p-4"><EmptyState>Không tìm thấy tài khoản phù hợp.</EmptyState></td></tr>}
            {users.map((user) => {
              const locked = user.status === 'LOCKED';
              const LockIcon = locked ? LockOpen : Lock;
              return (
                <tr key={user.id} className={selectedUserKey === user.id ? 'bg-recessed' : locked ? 'bg-destructive-soft' : 'hover:bg-control-hover'}>
                  <td className="px-5 py-3.5">
                    <button type="button" onClick={() => onSelectUser(user.id)} className="flex items-center gap-3 text-left">
                      <span className="grid size-9 shrink-0 place-items-center rounded-full bg-recessed text-xs font-semibold text-status-info">
                        {userInitials(user.fullName)}
                      </span>
                      <span><strong className="block text-text-primary">{user.fullName}</strong><span className="text-xs text-text-secondary">{user.email}</span></span>
                    </button>
                  </td>
                  <td className="px-5 py-3.5"><span className="inline-flex items-center gap-1.5 rounded-lg bg-recessed px-2 py-1 text-xs">
                    <FileText className="size-3.5 text-status-info" /> {numbers.format(user.profilesCount)} hồ sơ
                  </span></td>
                  <td className="px-5 py-3.5"><span className="inline-flex items-center gap-1.5 rounded-lg bg-recessed px-2 py-1 text-xs">
                    <Video className="size-3.5 text-orange-soft-text" /> {numbers.format(user.sessionsCount)} phiên
                  </span></td>
                  <td className="px-5 py-3.5"><span className={'rounded px-2 py-1 text-xs font-semibold ' + ROLE_BADGE[user.role].className}>{ROLE_BADGE[user.role].label}</span></td>
                  <td className="px-5 py-3.5"><span className={'rounded-full px-2.5 py-1 text-xs font-semibold ' + (locked ? 'bg-destructive-soft text-destructive' : 'bg-emerald-soft text-emerald-soft-text')}>{locked ? 'Đã khóa' : 'Hoạt động'}</span></td>
                  <td className="whitespace-nowrap px-5 py-3.5 text-xs text-text-secondary">{userDate(user.joinedAt)}</td>
                  <td className="px-5 py-3.5 text-right">
                    {user.self ? <span className="text-xs text-text-secondary">Tài khoản hiện tại</span> : (
                      <div className="flex justify-end gap-1">
                        <button type="button" onClick={() => onSelectUser(user.id)} className={action} aria-label={'Xem ' + user.fullName} title="Xem chi tiết"><Eye className="size-4" /></button>
                        <button type="button" onClick={() => onRequestRoleChange(user)} className={action} aria-label={'Đổi vai trò ' + user.fullName} title="Đổi vai trò"><UserCog className="size-4" /></button>
                        <button type="button" onClick={() => onRequestToggleLock(user)} className={action}
                          aria-label={(locked ? 'Mở khóa ' : 'Khóa ') + user.fullName} title={locked ? 'Mở khóa tài khoản' : 'Khóa tài khoản'}><LockIcon className="size-4" /></button>
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-4 border-t border-border-subtle px-6 py-3 text-xs">
        <span>Hiển thị {numbers.format(start)}–{numbers.format(end)} / {numbers.format(totalCatalogCount)} người dùng</span>
        <nav aria-label="Trang danh sách người dùng" className="flex items-center gap-2">
          <button type="button" className={pagination} disabled={page <= 1} onClick={() => onPageChange(page - 1)} aria-label="Trang trước"><ChevronLeft className="size-4" /></button>
          <span className="tabular-nums" aria-live="polite">{page} / {pageCount}</span>
          <button type="button" className={pagination} disabled={page >= pageCount} onClick={() => onPageChange(page + 1)} aria-label="Trang tiếp"><ChevronRight className="size-4" /></button>
        </nav>
      </div>
    </div>
  );
}
