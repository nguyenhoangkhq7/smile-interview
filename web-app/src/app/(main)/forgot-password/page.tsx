'use client';

import { useEffect, useRef, useState, type ClipboardEvent, type FormEvent, type KeyboardEvent } from 'react';
import Link from 'next/link';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Circle,
  Eye,
  EyeOff,
  KeyRound,
  LoaderCircle,
  Lock,
  Mail,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { toast } from 'sonner';
import styles from './forgot-password.module.css';
import { passwordResetService } from '@/services/passwordResetService';
import { apiErrorMessage, exceedsPasswordByteLimit } from '@/services/profileService';
import { useAuthStore } from '@/store/authStore';

type Step = 'email' | 'otp' | 'password' | 'done';

const OTP_LENGTH = 6;
const MIN_PASSWORD_LENGTH = 8;

const STEP_LIST: Array<{ id: Exclude<Step, 'done'>; number: number; label: string }> = [
  { id: 'email', number: 1, label: 'Email' },
  { id: 'otp', number: 2, label: 'Mã OTP' },
  { id: 'password', number: 3, label: 'Mật khẩu mới' },
];

function stepIndex(step: Step): number {
  if (step === 'email') return 0;
  if (step === 'otp') return 1;
  if (step === 'password') return 2;
  return 3;
}

export default function ForgotPasswordPage() {
  const [step, setStep] = useState<Step>('email');
  const [email, setEmail] = useState('');
  const [otpDigits, setOtpDigits] = useState<string[]>(Array(OTP_LENGTH).fill(''));
  const [otpExpiresInMinutes, setOtpExpiresInMinutes] = useState(5);
  const [cooldown, setCooldown] = useState(0);
  const [resetToken, setResetToken] = useState('');

  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);

  const [loading, setLoading] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const otpRefs = useRef<Array<HTMLInputElement | null>>([]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = window.setInterval(() => {
      setCooldown((prev) => (prev > 1 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldown]);

  useEffect(() => {
    if (step === 'otp') {
      otpRefs.current[0]?.focus();
    }
  }, [step]);

  const otpValue = otpDigits.join('');
  const hasMinLength = newPassword.length >= MIN_PASSWORD_LENGTH;
  const withinByteLimit = !exceedsPasswordByteLimit(newPassword);
  const passwordsMatch = confirmPassword.length > 0 && newPassword === confirmPassword;
  const canSubmitPassword = hasMinLength && withinByteLimit && passwordsMatch;

  async function handleRequestOtp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;

    const trimmedEmail = email.trim();
    if (!trimmedEmail) {
      setError('Vui lòng nhập địa chỉ email của bạn.');
      return;
    }

    setError('');
    setNotice('');
    setLoading(true);
    try {
      const response = await passwordResetService.requestOtp(trimmedEmail);
      setEmail(trimmedEmail);
      setOtpDigits(Array(OTP_LENGTH).fill(''));
      setOtpExpiresInMinutes(response.otpExpiresInMinutes || 5);
      setCooldown(response.cooldownSeconds || 60);
      setNotice(response.message);
      setStep('otp');
    } catch (err) {
      setError(apiErrorMessage(err, 'Không thể gửi mã OTP lúc này. Vui lòng thử lại.'));
    } finally {
      setLoading(false);
    }
  }

  async function handleResendOtp() {
    if (resending || cooldown > 0) return;
    setError('');
    setNotice('');
    setResending(true);
    try {
      const response = await passwordResetService.requestOtp(email);
      setOtpDigits(Array(OTP_LENGTH).fill(''));
      setOtpExpiresInMinutes(response.otpExpiresInMinutes || 5);
      setCooldown(response.cooldownSeconds || 60);
      setNotice('Đã gửi lại mã OTP mới. Vui lòng kiểm tra hộp thư (kể cả mục Spam).');
      toast.success('Đã gửi lại mã OTP.');
      otpRefs.current[0]?.focus();
    } catch (err) {
      setError(apiErrorMessage(err, 'Không thể gửi lại mã OTP. Vui lòng thử lại.'));
    } finally {
      setResending(false);
    }
  }

  function handleOtpChange(index: number, rawValue: string) {
    setError('');
    const digitsOnly = rawValue.replace(/\D/g, '');
    if (!digitsOnly) {
      setOtpDigits((prev) => {
        const next = [...prev];
        next[index] = '';
        return next;
      });
      return;
    }

    setOtpDigits((prev) => {
      const next = [...prev];
      const chars = digitsOnly.slice(0, OTP_LENGTH - index).split('');
      chars.forEach((ch, offset) => {
        next[index + offset] = ch;
      });
      return next;
    });

    const nextFocusIndex = Math.min(index + digitsOnly.length, OTP_LENGTH - 1);
    otpRefs.current[nextFocusIndex]?.focus();
  }

  function handleOtpKeyDown(index: number, event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Backspace') {
      if (otpDigits[index]) {
        setOtpDigits((prev) => {
          const next = [...prev];
          next[index] = '';
          return next;
        });
        return;
      }
      if (index > 0) {
        event.preventDefault();
        setOtpDigits((prev) => {
          const next = [...prev];
          next[index - 1] = '';
          return next;
        });
        otpRefs.current[index - 1]?.focus();
      }
      return;
    }

    if (event.key === 'ArrowLeft' && index > 0) {
      event.preventDefault();
      otpRefs.current[index - 1]?.focus();
    } else if (event.key === 'ArrowRight' && index < OTP_LENGTH - 1) {
      event.preventDefault();
      otpRefs.current[index + 1]?.focus();
    }
  }

  function handleOtpPaste(event: ClipboardEvent<HTMLInputElement>) {
    event.preventDefault();
    const pasted = event.clipboardData.getData('text').replace(/\D/g, '').slice(0, OTP_LENGTH);
    if (!pasted) return;
    setError('');
    const next = Array(OTP_LENGTH).fill('');
    pasted.split('').forEach((ch, idx) => {
      next[idx] = ch;
    });
    setOtpDigits(next);
    const focusIdx = Math.min(pasted.length, OTP_LENGTH - 1);
    otpRefs.current[focusIdx]?.focus();
  }

  async function handleVerifyOtp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;
    if (otpValue.length !== OTP_LENGTH) {
      setError('Vui lòng nhập đủ 6 chữ số của mã OTP.');
      return;
    }

    setError('');
    setNotice('');
    setLoading(true);
    try {
      const response = await passwordResetService.verifyOtp(email, otpValue);
      setResetToken(response.resetToken);
      setNewPassword('');
      setConfirmPassword('');
      setStep('password');
    } catch (err) {
      setError(apiErrorMessage(err, 'Mã OTP không chính xác hoặc đã hết hạn.'));
    } finally {
      setLoading(false);
    }
  }

  async function handleResetPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;

    if (!hasMinLength) {
      setError('Mật khẩu mới phải có ít nhất 8 ký tự.');
      return;
    }
    if (!withinByteLimit) {
      setError('Mật khẩu mới vượt quá giới hạn 72 byte.');
      return;
    }
    if (!passwordsMatch) {
      setError('Mật khẩu mới và xác nhận mật khẩu chưa khớp.');
      return;
    }

    setError('');
    setLoading(true);
    try {
      const response = await passwordResetService.resetPassword(resetToken, newPassword, confirmPassword);
      useAuthStore.getState().logout();
      setResetToken('');
      setNewPassword('');
      setConfirmPassword('');
      setStep('done');
      toast.success(response.message || 'Đặt lại mật khẩu thành công.');
    } catch (err) {
      setError(apiErrorMessage(err, 'Không thể đặt lại mật khẩu. Vui lòng thử lại từ đầu.'));
    } finally {
      setLoading(false);
    }
  }

  const currentIdx = stepIndex(step);

  return (
    <div className={styles.page}>
      <div className={styles.wrap}>
        <div className={styles.card}>
          {/* 3-step progress indicator */}
          <div className={styles.steps} aria-label="Tiến trình khôi phục mật khẩu">
            {STEP_LIST.map((item, idx) => {
              const isDone = currentIdx > idx;
              const isActive = currentIdx === idx;
              return (
                <div key={item.id} className="contents">
                  <div
                    className={`${styles.stepItem} ${
                      isDone ? styles.stepItemDone : isActive ? styles.stepItemActive : ''
                    }`}
                  >
                    <span className={styles.stepBadge}>
                      {isDone ? '✓' : item.number}
                    </span>
                    <span>{item.label}</span>
                  </div>
                  {idx < STEP_LIST.length - 1 && (
                    <div className={`${styles.stepLine} ${isDone ? styles.stepLineDone : ''}`} />
                  )}
                </div>
              );
            })}
          </div>

          {/* Header */}
          <div className={styles.cardHead}>
            <div className={styles.cardIcon}>
              {step === 'email' && <Mail size={22} aria-hidden="true" />}
              {step === 'otp' && <KeyRound size={22} aria-hidden="true" />}
              {step === 'password' && <Lock size={22} aria-hidden="true" />}
              {step === 'done' && <ShieldCheck size={24} aria-hidden="true" />}
            </div>

            {step === 'email' && (
              <>
                <h1 className={styles.cardTitle}>Quên mật khẩu?</h1>
                <p className={styles.cardSub}>
                  Nhập email tài khoản của bạn để nhận mã OTP gồm 6 chữ số đặt lại mật khẩu.
                </p>
              </>
            )}

            {step === 'otp' && (
              <>
                <h1 className={styles.cardTitle}>Nhập mã xác thực OTP</h1>
                <p className={styles.cardSub}>
                  Nhập mã 6 chữ số đã gửi tới <span className={styles.emailHighlight}>{email}</span>.
                  Mã có hiệu lực trong {otpExpiresInMinutes} phút.
                </p>
              </>
            )}

            {step === 'password' && (
              <>
                <h1 className={styles.cardTitle}>Tạo mật khẩu mới</h1>
                <p className={styles.cardSub}>
                  Đặt mật khẩu mới có ít nhất 8 ký tự cho tài khoản{' '}
                  <span className={styles.emailHighlight}>{email}</span>.
                </p>
              </>
            )}

            {step === 'done' && (
              <>
                <h1 className={styles.cardTitle}>Đổi mật khẩu thành công!</h1>
                <p className={styles.cardSub}>
                  Mật khẩu của bạn đã được cập nhật và các phiên đăng nhập cũ đã được đăng xuất để bảo mật.
                </p>
              </>
            )}
          </div>

          {/* Info notice banner */}
          {notice && step !== 'done' && (
            <div
              role="status"
              className="mb-4 flex items-start gap-2 rounded-lg border border-emerald-soft-border bg-emerald-soft px-3.5 py-2.5 text-sm text-emerald-soft-text"
            >
              <CheckCircle2 size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>{notice}</span>
            </div>
          )}

          {/* Error banner */}
          {error && (
            <div
              role="alert"
              className="mb-4 flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive-soft px-3.5 py-2.5 text-sm text-destructive"
            >
              <AlertCircle size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}

          {/* Step 1: Enter email */}
          {step === 'email' && (
            <form onSubmit={handleRequestOtp} className={styles.form}>
              <div className={styles.field}>
                <label htmlFor="forgot-email" className={styles.label}>
                  Email đăng nhập
                </label>
                <div className={styles.inputWrap}>
                  <span className={styles.inputIcon}>
                    <Mail size={15} aria-hidden="true" />
                  </span>
                  <input
                    id="forgot-email"
                    type="email"
                    placeholder="you@example.com"
                    required
                    value={email}
                    onChange={(event) => {
                      setEmail(event.target.value);
                      setError('');
                    }}
                    className={styles.input}
                    autoComplete="email"
                    autoFocus
                  />
                </div>
              </div>

              <button type="submit" disabled={loading} className={styles.submitBtn}>
                {loading ? (
                  <LoaderCircle size={16} className={styles.spinner} aria-hidden="true" />
                ) : (
                  <ArrowRight size={16} aria-hidden="true" />
                )}
                {loading ? 'Đang gửi mã OTP...' : 'Gửi mã OTP'}
              </button>
            </form>
          )}

          {/* Step 2: Enter 6-digit OTP */}
          {step === 'otp' && (
            <form onSubmit={handleVerifyOtp} className={styles.form}>
              <div className={styles.field}>
                <label className={styles.label}>Mã OTP (6 chữ số)</label>
                <div className={styles.otpGrid} role="group" aria-label="Nhập 6 chữ số OTP">
                  {otpDigits.map((digit, index) => (
                    <input
                      key={index}
                      ref={(el) => {
                        otpRefs.current[index] = el;
                      }}
                      type="text"
                      inputMode="numeric"
                      pattern="[0-9]*"
                      maxLength={OTP_LENGTH}
                      autoComplete={index === 0 ? 'one-time-code' : 'off'}
                      aria-label={`Chữ số OTP thứ ${index + 1}`}
                      value={digit}
                      onChange={(event) => handleOtpChange(index, event.target.value)}
                      onKeyDown={(event) => handleOtpKeyDown(index, event)}
                      onPaste={handleOtpPaste}
                      className={styles.otpInput}
                      disabled={loading}
                    />
                  ))}
                </div>
              </div>

              <div className={styles.otpMetaRow}>
                <button
                  type="button"
                  onClick={() => {
                    setStep('email');
                    setError('');
                    setNotice('');
                  }}
                  className={styles.inlineActionBtn}
                  disabled={loading}
                >
                  <ArrowLeft size={13} aria-hidden="true" />
                  Đổi email
                </button>

                <button
                  type="button"
                  onClick={handleResendOtp}
                  disabled={cooldown > 0 || resending || loading}
                  className={styles.inlineActionBtn}
                >
                  <RefreshCw size={13} className={resending ? styles.spinner : ''} aria-hidden="true" />
                  {resending
                    ? 'Đang gửi lại...'
                    : cooldown > 0
                      ? `Gửi lại sau ${cooldown}s`
                      : 'Gửi lại mã OTP'}
                </button>
              </div>

              <button
                type="submit"
                disabled={loading || otpValue.length !== OTP_LENGTH}
                className={styles.submitBtn}
              >
                {loading ? (
                  <LoaderCircle size={16} className={styles.spinner} aria-hidden="true" />
                ) : (
                  <ArrowRight size={16} aria-hidden="true" />
                )}
                {loading ? 'Đang xác thực...' : 'Xác thực mã OTP'}
              </button>
            </form>
          )}

          {/* Step 3: Set new password */}
          {step === 'password' && (
            <form onSubmit={handleResetPassword} className={styles.form}>
              <div className={styles.field}>
                <label htmlFor="reset-new-password" className={styles.label}>
                  Mật khẩu mới
                </label>
                <div className={styles.inputWrap}>
                  <span className={styles.inputIcon}>
                    <Lock size={15} aria-hidden="true" />
                  </span>
                  <input
                    id="reset-new-password"
                    type={showNewPassword ? 'text' : 'password'}
                    placeholder="Ít nhất 8 ký tự"
                    required
                    minLength={MIN_PASSWORD_LENGTH}
                    maxLength={72}
                    value={newPassword}
                    onChange={(event) => {
                      setNewPassword(event.target.value);
                      setError('');
                    }}
                    className={`${styles.input} ${styles.inputWithEye} ${
                      newPassword.length > 0 && (!hasMinLength || !withinByteLimit) ? styles.inputError : ''
                    }`}
                    autoComplete="new-password"
                    autoFocus
                  />
                  <button
                    type="button"
                    className={styles.eyeBtn}
                    onClick={() => setShowNewPassword((prev) => !prev)}
                    aria-label={showNewPassword ? 'Ẩn mật khẩu mới' : 'Hiện mật khẩu mới'}
                  >
                    {showNewPassword ? <EyeOff size={15} aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />}
                  </button>
                </div>
              </div>

              <div className={styles.field}>
                <label htmlFor="reset-confirm-password" className={styles.label}>
                  Xác nhận mật khẩu mới
                </label>
                <div className={styles.inputWrap}>
                  <span className={styles.inputIcon}>
                    <Lock size={15} aria-hidden="true" />
                  </span>
                  <input
                    id="reset-confirm-password"
                    type={showConfirmPassword ? 'text' : 'password'}
                    placeholder="Nhập lại mật khẩu mới"
                    required
                    minLength={MIN_PASSWORD_LENGTH}
                    maxLength={72}
                    value={confirmPassword}
                    onChange={(event) => {
                      setConfirmPassword(event.target.value);
                      setError('');
                    }}
                    className={`${styles.input} ${styles.inputWithEye} ${
                      confirmPassword.length > 0 && !passwordsMatch ? styles.inputError : ''
                    }`}
                    autoComplete="new-password"
                  />
                  <button
                    type="button"
                    className={styles.eyeBtn}
                    onClick={() => setShowConfirmPassword((prev) => !prev)}
                    aria-label={showConfirmPassword ? 'Ẩn xác nhận mật khẩu' : 'Hiện xác nhận mật khẩu'}
                  >
                    {showConfirmPassword ? <EyeOff size={15} aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />}
                  </button>
                </div>
              </div>

              {/* Live password constraints checklist */}
              <div className={styles.rulesBox} aria-live="polite">
                <p className={styles.rulesTitle}>Yêu cầu mật khẩu mới:</p>
                <div
                  className={`${styles.ruleItem} ${
                    hasMinLength
                      ? styles.ruleItemMet
                      : newPassword.length > 0
                        ? styles.ruleItemError
                        : ''
                  }`}
                >
                  {hasMinLength ? (
                    <CheckCircle2 size={14} aria-hidden="true" />
                  ) : (
                    <Circle size={14} aria-hidden="true" />
                  )}
                  <span>Ít nhất 8 ký tự ({newPassword.length}/8)</span>
                </div>
                <div
                  className={`${styles.ruleItem} ${
                    newPassword.length > 0 && withinByteLimit
                      ? styles.ruleItemMet
                      : !withinByteLimit
                        ? styles.ruleItemError
                        : ''
                  }`}
                >
                  {newPassword.length > 0 && withinByteLimit ? (
                    <CheckCircle2 size={14} aria-hidden="true" />
                  ) : (
                    <Circle size={14} aria-hidden="true" />
                  )}
                  <span>Không vượt quá 72 byte</span>
                </div>
                <div
                  className={`${styles.ruleItem} ${
                    passwordsMatch
                      ? styles.ruleItemMet
                      : confirmPassword.length > 0
                        ? styles.ruleItemError
                        : ''
                  }`}
                >
                  {passwordsMatch ? (
                    <CheckCircle2 size={14} aria-hidden="true" />
                  ) : (
                    <Circle size={14} aria-hidden="true" />
                  )}
                  <span>Xác nhận mật khẩu trùng khớp</span>
                </div>
              </div>

              <button
                type="submit"
                disabled={loading || !canSubmitPassword}
                className={styles.submitBtn}
              >
                {loading ? (
                  <LoaderCircle size={16} className={styles.spinner} aria-hidden="true" />
                ) : (
                  <ShieldCheck size={16} aria-hidden="true" />
                )}
                {loading ? 'Đang cập nhật mật khẩu...' : 'Cập nhật mật khẩu'}
              </button>

              <button
                type="button"
                disabled={loading}
                onClick={() => {
                  setResetToken('');
                  setStep('email');
                  setError('');
                  setNotice('');
                }}
                className={styles.secondaryBtn}
              >
                Bắt đầu lại
              </button>
            </form>
          )}

          {/* Step 4: Done */}
          {step === 'done' && (
            <div className={styles.form}>
              <Link href="/login" className={styles.submitBtn}>
                <ArrowRight size={16} aria-hidden="true" />
                Đăng nhập bằng mật khẩu mới
              </Link>
            </div>
          )}

          {step !== 'done' && (
            <p className={styles.footerText}>
              Đã nhớ mật khẩu?{' '}
              <Link href="/login" className={styles.footerLink}>
                Quay lại đăng nhập
              </Link>
            </p>
          )}
        </div>

        <Link href="/" className={styles.backLink}>
          ← Quay lại trang chủ
        </Link>
      </div>
    </div>
  );
}
