'use client';

import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AlertTriangle, KeyRound, Loader2, Lock, ShieldAlert, X } from 'lucide-react';
import {
  adminAiPolicy,
  parsePasskeyError,
  type ApiKeyField,
  type PasskeyStatus,
  type RevealKeyResponse,
} from '@/services/adminAiPolicy';
import themeStyles from '../layout/admin-theme.module.css';

interface ApiKeyPasskeyModalProps {
  field: ApiKeyField;
  providerLabel: string;
  onClose: () => void;
  onVerified: (result: RevealKeyResponse) => void;
}

function formatCountdown(seconds: number): string {
  const safe = Math.max(0, Math.ceil(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export default function ApiKeyPasskeyModal({
  field,
  providerLabel,
  onClose,
  onVerified,
}: ApiKeyPasskeyModalProps) {
  const [passkey, setPasskey] = useState('');
  const [status, setStatus] = useState<PasskeyStatus | null>(null);
  const [loadingStatus, setLoadingStatus] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [lockSeconds, setLockSeconds] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoadingStatus(true);
    adminAiPolicy
      .passkeyStatus(controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setStatus(data);
        setLockSeconds(data.locked ? data.retryAfterSeconds : 0);
        if (!data.configured) {
          setError('Chưa cấu hình passkey xem API key trên máy chủ (ADMIN_API_KEY_PASSKEY).');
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
  }, []);

  useEffect(() => {
    if (!loadingStatus && !status?.locked && status?.configured !== false) {
      inputRef.current?.focus();
    }
  }, [loadingStatus, status?.locked, status?.configured]);

  const isCountingLock = lockSeconds > 0;
  useEffect(() => {
    if (!isCountingLock) return;
    const timer = window.setInterval(() => {
      setLockSeconds((prev) => {
        if (prev <= 1) {
          setStatus((current) =>
            current
              ? {
                  ...current,
                  locked: false,
                  failedAttempts: 0,
                  remainingAttempts: current.maxAttempts,
                  lockedUntil: null,
                  retryAfterSeconds: 0,
                }
              : current,
          );
          setError('');
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [isCountingLock]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !submitting) onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose, submitting]);

  const maxAttempts = status?.maxAttempts ?? 5;
  const failedAttempts = status?.failedAttempts ?? 0;
  const remainingAttempts = status?.remainingAttempts ?? maxAttempts;
  const isLocked = Boolean(status?.locked && lockSeconds > 0);
  const isUnconfigured = status?.configured === false;
  const formDisabled = loadingStatus || submitting || isLocked || isUnconfigured;

  async function verifyPasskey() {
    if (formDisabled || !passkey.trim()) return;
    setSubmitting(true);
    setError('');
    try {
      const result = await adminAiPolicy.revealKey(field, passkey);
      setPasskey('');
      onVerified(result);
    } catch (err) {
      const parsed = parsePasskeyError(err);
      setPasskey('');
      setError(parsed.message);
      if (parsed.status) {
        setStatus((prev) => ({
          configured: parsed.status?.configured ?? prev?.configured ?? true,
          locked: parsed.status?.locked ?? Boolean(parsed.locked),
          failedAttempts: parsed.status?.failedAttempts ?? prev?.failedAttempts ?? 0,
          maxAttempts: parsed.status?.maxAttempts ?? prev?.maxAttempts ?? 5,
          remainingAttempts: parsed.status?.remainingAttempts ?? 0,
          lockedUntil: parsed.status?.lockedUntil ?? null,
          retryAfterSeconds: parsed.status?.retryAfterSeconds ?? 0,
        }));
        if (parsed.status.locked && parsed.status.retryAfterSeconds) {
          setLockSeconds(parsed.status.retryAfterSeconds);
        }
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
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !submitting) onClose();
      }}
    >
      <div className="w-full max-w-md rounded-2xl border border-[#e0e8ff] dark:border-border bg-white dark:bg-card p-6 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span
              className={`grid size-10 shrink-0 place-items-center rounded-xl ${
                isLocked
                  ? 'bg-[#ffebe8] dark:bg-red-950/60 text-[#ba1a1a] dark:text-red-300'
                  : 'bg-[#e5f1ff] dark:bg-sky-950 text-[#186392] dark:text-sky-300'
              }`}
            >
              {isLocked ? (
                <ShieldAlert className="size-5" aria-hidden="true" />
              ) : (
                <KeyRound className="size-5" aria-hidden="true" />
              )}
            </span>
            <div>
              <h3
                id="passkey-modal-title"
                className="text-base font-semibold text-[#141b2c] dark:text-foreground"
              >
                Xác thực Passkey để xem API key
              </h3>
              <p className="mt-0.5 text-xs text-[#5c4039] dark:text-muted-foreground">
                Nhập passkey bảo mật đã cấp trước để mở xem <strong>API key {providerLabel}</strong>.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Đóng hộp thoại xác thực"
            className="rounded-lg p-1.5 text-[#5c4039] dark:text-muted-foreground transition-colors hover:bg-[#f1f3ff] dark:hover:bg-muted cursor-pointer"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>

        {/* Attempt counter bar */}
        <div className="mt-4 flex items-center justify-between rounded-xl border border-[#eef0ff] dark:border-border bg-[#f9f9ff] dark:bg-muted/40 px-3.5 py-2.5 text-xs">
          <span className="font-medium text-[#5c4039] dark:text-muted-foreground">
            Giới hạn nhập sai tối đa {maxAttempts} lần
          </span>
          <div className="flex items-center gap-2">
            <div className="flex items-center gap-1" aria-hidden="true">
              {Array.from({ length: maxAttempts }).map((_, i) => (
                <span
                  key={i}
                  className={`size-2 rounded-full ${
                    i < failedAttempts
                      ? 'bg-[#ba1a1a] dark:bg-red-400'
                      : 'bg-[#dbe2f9] dark:bg-border'
                  }`}
                />
              ))}
            </div>
            <span
              className={`font-semibold tabular-nums ${
                isLocked || remainingAttempts <= 1
                  ? 'text-[#ba1a1a] dark:text-red-300'
                  : remainingAttempts <= 3
                    ? 'text-[#ad2c00] dark:text-amber-300'
                    : 'text-[#141b2c] dark:text-foreground'
              }`}
            >
              Còn {remainingAttempts}/{maxAttempts}
            </span>
          </div>
        </div>

        {isLocked && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2.5 rounded-xl border border-[#ba1a1a]/25 bg-[#ffebe8] dark:bg-red-950/55 p-3.5 text-xs leading-5 text-[#ba1a1a] dark:text-red-300"
          >
            <Lock className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <div>
              <p className="font-semibold">Đã bị khóa do nhập sai passkey {maxAttempts}/{maxAttempts} lần.</p>
              <p className="mt-0.5">
                Vui lòng thử lại sau{' '}
                <strong className="font-mono">{formatCountdown(lockSeconds)}</strong>.
              </p>
            </div>
          </div>
        )}

        {error && !isLocked && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-xl border border-[#ba1a1a]/25 bg-[#ffebe8] dark:bg-red-950/55 px-3.5 py-2.5 text-xs font-medium text-[#ba1a1a] dark:text-red-300"
          >
            <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        <div className="mt-4 space-y-4">
          <label className="block space-y-1.5 text-xs font-semibold text-[#5c4039] dark:text-muted-foreground">
            <span>Passkey đã cấp trước</span>
            <input
              ref={inputRef}
              type="password"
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
                  void verifyPasskey();
                }
              }}
              placeholder={isLocked ? 'Đang tạm khóa…' : 'Nhập mã passkey bảo mật'}
              className={`${themeStyles.noNativeReveal} w-full rounded-lg border border-[#dbe2f9] dark:border-border bg-[#f9f9ff] dark:bg-background px-3 py-2.5 text-sm text-[#141b2c] dark:text-foreground placeholder:text-[#907067] focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/20 disabled:cursor-not-allowed disabled:opacity-60`}
            />
          </label>

          <p className="text-[11px] leading-4 text-[#5c4039] dark:text-muted-foreground">
            Thao tác xem API key sẽ được ghi nhận vào Nhật ký quản trị và tự động ẩn lại sau 60 giây.
          </p>

          <div className="flex items-center justify-end gap-2.5 pt-1">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="rounded-lg border border-[#dbe2f9] dark:border-border bg-white dark:bg-card px-4 py-2 text-xs font-semibold text-[#141b2c] dark:text-foreground transition-colors hover:bg-[#f1f3ff] dark:hover:bg-muted cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="button"
              onClick={() => void verifyPasskey()}
              disabled={formDisabled || !passkey.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow-xs transition-colors hover:bg-primary-hover active:bg-primary-pressed disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
            >
              {submitting && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
              {submitting ? 'Đang xác thực…' : 'Xác nhận & Xem key'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );

  return typeof document !== 'undefined' ? createPortal(content, document.body) : null;
}
