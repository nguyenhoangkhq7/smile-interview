'use client';

import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AlertTriangle, Eye, EyeOff, KeyRound, Loader2, Lock, ShieldAlert, X } from 'lucide-react';
import {
  adminAiPolicy,
  isPasskeyError,
  parsePasskeyError,
  type PasskeyStatus,
} from '@/services/adminAiPolicy';
import themeStyles from '../layout/admin-theme.module.css';

interface ApiKeyPasskeyModalProps {
  targetLabel: string;
  onClose: () => void;
  onConfirm: (passkey: string) => Promise<void>;
}

function formatCountdown(seconds: number): string {
  const safe = Math.max(0, Math.ceil(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export default function ApiKeyPasskeyModal({
  targetLabel,
  onClose,
  onConfirm,
}: ApiKeyPasskeyModalProps) {
  const [passkey, setPasskey] = useState('');
  const [showPasskey, setShowPasskey] = useState(false);
  const [status, setStatus] = useState<PasskeyStatus | null>(null);
  const [loadingStatus, setLoadingStatus] = useState(true);
  const [statusRevision, setStatusRevision] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [lockSeconds, setLockSeconds] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    adminAiPolicy
      .passkeyStatus(controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setStatus(data);
        setLockSeconds(data.locked ? data.retryAfterSeconds : 0);
        if (!data.configured) {
          setError('Chưa cấu hình passkey đổi API key trên máy chủ (ADMIN_API_KEY_PASSKEY).');
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Không thể kiểm tra trạng thái xác thực passkey.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingStatus(false);
      });
    return () => controller.abort();
  }, [statusRevision]);

  useEffect(() => {
    if (!loadingStatus && !status?.locked && status?.configured !== false) {
      inputRef.current?.focus();
    }
  }, [loadingStatus, status?.locked, status?.configured]);

  useEffect(() => {
    if (lockSeconds <= 0) return;
    const timer = window.setTimeout(() => {
      setLockSeconds(lockSeconds - 1);
      if (lockSeconds === 1) {
        setStatus(null);
        setLoadingStatus(true);
        setError('');
        setStatusRevision((revision) => revision + 1);
      }
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [lockSeconds]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !submitting) onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose, submitting]);

  const isLocked = Boolean(status?.locked);
  const isUnconfigured = status?.configured === false;
  const formDisabled = loadingStatus || submitting || isLocked || isUnconfigured;

  async function submitPasskey() {
    if (formDisabled || !passkey.trim()) return;
    setSubmitting(true);
    setError('');
    try {
      await onConfirm(passkey);
      setPasskey('');
    } catch (err) {
      if (!isPasskeyError(err)) {
        // Non-passkey errors (e.g. revision conflict or model validation) are handled by parent view.
        return;
      }
      const parsed = parsePasskeyError(err);
      setPasskey('');
      setError(parsed.message);
      if (parsed.status) {
        setStatus(parsed.status);
        setLockSeconds(parsed.status.locked ? parsed.status.retryAfterSeconds : 0);
      } else {
        setStatus(null);
      }
      if (!parsed.locked && !parsed.notConfigured) {
        window.setTimeout(() => inputRef.current?.focus(), 0);
      }
    } finally {
      setSubmitting(false);
    }
  }

  const content = (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="passkey-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-overlay-scrim p-4 backdrop-blur-xs"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !submitting) onClose();
      }}
    >
      <div className="w-full max-w-[420px] overflow-hidden rounded-2xl border border-border-subtle bg-popover shadow-popover">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-border-subtle px-5 py-4">
          <div className="flex items-start gap-3">
            <span
              className={`grid size-9 shrink-0 place-items-center rounded-xl ${
                isLocked
                  ? 'bg-destructive-soft text-destructive'
                  : 'bg-primary/10 text-primary'
              }`}
            >
              {isLocked ? (
                <ShieldAlert className="size-4.5" aria-hidden="true" />
              ) : (
                <KeyRound className="size-4.5" aria-hidden="true" />
              )}
            </span>
            <div className="min-w-0">
              <h3
                id="passkey-modal-title"
                className="text-sm font-semibold leading-5 text-text-primary"
              >
                Xác thực Passkey
              </h3>
              <p className="mt-0.5 text-xs leading-4 text-text-secondary">
                Nhập passkey để lưu thay đổi cho <strong className="font-semibold text-text-primary">{targetLabel}</strong>.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Đóng hộp thoại xác thực"
            className="rounded-lg p-1 text-text-secondary transition-colors hover:bg-control-hover hover:text-text-primary disabled:opacity-40 cursor-pointer"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>

        {/* Body */}
        <div className="space-y-3.5 px-5 py-4">
          {status?.configured && (
            <div className="flex items-center justify-between gap-2 rounded-xl border border-border-subtle bg-canvas px-3 py-2 text-xs">
              <span className="text-text-secondary">Giới hạn thử sai</span>
              <div className="flex items-center gap-2">
                <div className="flex items-center gap-1" aria-hidden="true">
                  {Array.from({ length: status.maxAttempts }).map((_, i) => (
                    <span
                      key={i}
                      className={`size-2 rounded-full transition-colors ${
                        i < status.failedAttempts
                          ? 'bg-destructive'
                          : 'bg-border-strong'
                      }`}
                    />
                  ))}
                </div>
                <span
                  className={`font-semibold tabular-nums ${
                    isLocked || status.remainingAttempts <= 1
                      ? 'text-destructive'
                      : status.remainingAttempts <= 3
                        ? 'text-orange-soft-text'
                        : 'text-text-primary'
                  }`}
                >
                  Còn {status.remainingAttempts}/{status.maxAttempts}
                </span>
              </div>
            </div>
          )}

          {status?.locked && (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-destructive/30 bg-destructive-soft px-3 py-2.5 text-xs leading-5 text-destructive"
            >
              <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-semibold">
                  Đã khóa tạm thời do nhập sai {status.failedAttempts}/{status.maxAttempts} lần.
                </p>
                <p className="mt-0.5">
                  Thử lại sau <strong className="font-mono">{formatCountdown(lockSeconds)}</strong>.
                </p>
              </div>
            </div>
          )}

          {error && !isLocked && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive-soft px-3 py-2.5 text-xs font-medium leading-4 text-destructive"
            >
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}

          <div className="space-y-1.5">
            <label
              htmlFor="admin-api-passkey"
              className="block text-xs font-semibold text-text-primary"
            >
              Passkey bảo mật
            </label>
            <div className="relative">
              <input
                id="admin-api-passkey"
                ref={inputRef}
                type={showPasskey ? 'text' : 'password'}
                autoComplete="off"
                spellCheck={false}
                maxLength={256}
                disabled={formDisabled}
                value={passkey}
                onChange={(event) => setPasskey(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault();
                    event.stopPropagation();
                    void submitPasskey();
                  }
                }}
                placeholder={isLocked ? 'Đang tạm khóa…' : 'Nhập mã passkey đã cấp'}
                className={`${themeStyles.noNativeReveal} h-10 w-full rounded-xl border border-border-control bg-canvas pl-3.5 pr-10 text-sm text-text-primary placeholder:text-text-muted transition-colors focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60`}
              />
              <button
                type="button"
                disabled={formDisabled}
                onClick={() => setShowPasskey((prev) => !prev)}
                aria-label={showPasskey ? 'Ẩn passkey' : 'Hiện passkey'}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-text-secondary transition-colors hover:bg-control-hover hover:text-text-primary disabled:opacity-40 cursor-pointer"
              >
                {showPasskey ? (
                  <EyeOff className="size-4" aria-hidden="true" />
                ) : (
                  <Eye className="size-4" aria-hidden="true" />
                )}
              </button>
            </div>
            <p className="text-[11px] leading-4 text-text-secondary">
              Thay đổi API key sẽ được ghi nhận vào Nhật ký quản trị.
            </p>
          </div>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-end gap-2 border-t border-border-subtle bg-canvas/60 px-5 py-3">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="h-9 rounded-lg border border-border-subtle bg-surface px-4 text-xs font-semibold text-text-primary transition-colors hover:bg-control-hover disabled:opacity-50 cursor-pointer"
          >
            Hủy
          </button>
          <button
            type="button"
            onClick={() => void submitPasskey()}
            disabled={formDisabled || !passkey.trim()}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-primary px-4 text-xs font-semibold text-primary-foreground shadow-card-nested transition-colors hover:bg-primary-hover active:bg-primary-pressed disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
          >
            {submitting && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
            {submitting ? 'Đang xác thực…' : 'Xác nhận & Lưu'}
          </button>
        </div>
      </div>
    </div>
  );

  return typeof document !== 'undefined' ? createPortal(content, document.body) : null;
}
