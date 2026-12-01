'use client';

import { useId, useState } from 'react';
import { Eye, EyeOff, LoaderCircle, LockKeyhole } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { apiErrorMessage, exceedsPasswordByteLimit, profileService } from '@/services/profileService';

function PasswordField({
  id,
  label,
  value,
  onChange,
  placeholder,
  autoComplete,
  minLength,
  disabled,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  autoComplete: string;
  minLength?: number;
  disabled: boolean;
}) {
  const [visible, setVisible] = useState(false);

  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-xs font-medium text-muted-foreground">
        {label}
      </label>
      <div className="relative">
        <Input
          id={id}
          type={visible ? 'text' : 'password'}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder={placeholder}
          autoComplete={autoComplete}
          required
          minLength={minLength}
          maxLength={72}
          disabled={disabled}
          className="h-10 pr-10"
        />
        <button
          type="button"
          onClick={() => setVisible((prev) => !prev)}
          aria-label={visible ? `Ẩn ${label.toLowerCase()}` : `Hiện ${label.toLowerCase()}`}
          className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted-foreground transition hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
        >
          {visible ? <EyeOff size={15} aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />}
        </button>
      </div>
    </div>
  );
}

export function ChangePasswordCard() {
  const currentId = useId();
  const nextId = useId();
  const confirmId = useId();

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError(null);

    if (newPassword.length < 6) {
      setError('Mật khẩu mới phải có ít nhất 6 ký tự.');
      return;
    }
    if (exceedsPasswordByteLimit(newPassword)) {
      setError('Mật khẩu mới vượt quá giới hạn 72 byte.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('Mật khẩu mới và xác nhận mật khẩu chưa khớp.');
      return;
    }

    setBusy(true);
    try {
      await profileService.changePassword({
        currentPassword,
        newPassword,
        confirmPassword,
      });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      toast.success('Đổi mật khẩu thành công!');
    } catch (err) {
      const message = apiErrorMessage(
        err,
        'Đổi mật khẩu thất bại. Vui lòng kiểm tra lại mật khẩu hiện tại.'
      );
      setError(message);
      toast.error(message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-2xl border bg-card p-5 shadow-2xs sm:p-6">
      <div className="flex items-start gap-3 border-b pb-4">
        <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-brand-green/10 text-brand-green">
          <LockKeyhole size={17} aria-hidden="true" />
        </span>
        <div>
          <h2 className="text-base font-semibold tracking-tight text-foreground">Bảo mật tài khoản</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Cập nhật mật khẩu định kỳ để bảo vệ dữ liệu phỏng vấn của bạn.
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="mt-5 space-y-4">
        <PasswordField
          id={currentId}
          label="Mật khẩu hiện tại"
          value={currentPassword}
          onChange={(value) => {
            setCurrentPassword(value);
            if (error) setError(null);
          }}
          placeholder="Nhập mật khẩu hiện tại"
          autoComplete="current-password"
          disabled={busy}
        />

        <div className="grid gap-4 sm:grid-cols-2">
          <PasswordField
            id={nextId}
            label="Mật khẩu mới"
            value={newPassword}
            onChange={(value) => {
              setNewPassword(value);
              if (error) setError(null);
            }}
            placeholder="Tối thiểu 6 ký tự"
            autoComplete="new-password"
            minLength={6}
            disabled={busy}
          />
          <PasswordField
            id={confirmId}
            label="Xác nhận mật khẩu mới"
            value={confirmPassword}
            onChange={(value) => {
              setConfirmPassword(value);
              if (error) setError(null);
            }}
            placeholder="Nhập lại mật khẩu mới"
            autoComplete="new-password"
            minLength={6}
            disabled={busy}
          />
        </div>

        {error && (
          <p role="alert" className="rounded-lg border border-destructive/25 bg-destructive/8 px-3 py-2 text-xs text-destructive">
            {error}
          </p>
        )}

        <div className="flex justify-end pt-1">
          <Button type="submit" disabled={busy}>
            {busy ? (
              <LoaderCircle size={14} className="motion-safe:animate-spin" aria-hidden="true" />
            ) : (
              <LockKeyhole size={14} aria-hidden="true" />
            )}
            {busy ? 'Đang cập nhật…' : 'Đổi mật khẩu'}
          </Button>
        </div>
      </form>
    </section>
  );
}
