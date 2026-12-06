'use client';

import { useId, useState } from 'react';
import { Eye, EyeOff, LoaderCircle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { useProfilePassword } from '@/hooks/useProfilePassword';

function PasswordField({
  label,
  value,
  onChange,
  placeholder,
  autoComplete,
  minLength,
  disabled,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  autoComplete: string;
  minLength?: number;
  disabled: boolean;
}) {
  const id = useId();
  const [visible, setVisible] = useState(false);

  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-medium">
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
  const { fields, updateField, busy, error, handleSubmit } = useProfilePassword();

  return (
    <section id="security" aria-labelledby="security-title" className="min-w-0 scroll-mt-24 rounded-2xl border bg-card shadow-2xs">
      <div className="border-b px-4 py-5 sm:px-6">
        <h2 id="security-title" className="text-lg font-semibold tracking-tight">Đổi mật khẩu</h2>
      </div>

      <form onSubmit={handleSubmit} className="max-w-lg space-y-4 p-4 sm:p-6">
        <PasswordField
          label="Mật khẩu hiện tại"
          value={fields.currentPassword}
          onChange={(value) => updateField('currentPassword', value)}
          placeholder="Nhập mật khẩu hiện tại"
          autoComplete="current-password"
          disabled={busy}
        />

        <PasswordField
          label="Mật khẩu mới" value={fields.newPassword}
          onChange={(value) => updateField('newPassword', value)}
          placeholder="Tối thiểu 8 ký tự" autoComplete="new-password" minLength={8} disabled={busy}
        />
        <p className="-mt-2 text-xs text-muted-foreground">
          Mật khẩu mới phải có tối thiểu 8 ký tự (tối đa 72 byte).
        </p>
        <PasswordField
          label="Xác nhận mật khẩu mới" value={fields.confirmPassword}
          onChange={(value) => updateField('confirmPassword', value)}
          placeholder="Nhập lại mật khẩu mới" autoComplete="new-password" minLength={8} disabled={busy}
        />

        {error && (
          <p role="alert" className="rounded-lg border border-destructive/25 bg-destructive/5 px-3 py-2 text-sm text-destructive">
            {error}
          </p>
        )}

        <div className="pt-1">
          <Button type="submit" className="h-10 px-4" disabled={busy}>
            {busy && <LoaderCircle className="motion-safe:animate-spin" aria-hidden="true" />}
            {busy ? 'Đang cập nhật…' : 'Đổi mật khẩu'}
          </Button>
        </div>
      </form>
    </section>
  );
}
