'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import styles from './register.module.css';
import axiosClient from '@/lib/axiosClient';
import { exceedsPasswordByteLimit } from '@/services/profileService';

const MIN_PASSWORD_LENGTH = 8;

export default function RegisterPage() {
  const router = useRouter();

  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [loading, setLoading] = useState(false);
  const [form, setForm] = useState({ fullName: '', email: '', password: '', confirmPassword: '' });
  const [passwordError, setPasswordError] = useState('');
  const [apiError, setApiError] = useState('');
  const [success, setSuccess] = useState(false);
  const [otpSent, setOtpSent] = useState(false);
  const [otpEmail, setOtpEmail] = useState('');
  const [otp, setOtp] = useState('');
  const [otpMessage, setOtpMessage] = useState('');
  const [cooldown, setCooldown] = useState(0);
  const [expiresInMinutes, setExpiresInMinutes] = useState(5);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = setTimeout(() => setCooldown((value) => Math.max(0, value - 1)), 1000);
    return () => clearTimeout(timer);
  }, [cooldown]);

  useEffect(() => {
    if (!success) return;
    const timer = setTimeout(() => router.push('/login'), 1500);
    return () => clearTimeout(timer);
  }, [success, router]);

  const sendOtp = async () => {
    const { data } = await axiosClient.post<{
      message: string; resendCooldownSeconds: number; otpExpiresInMinutes: number;
    }>('/api/auth/register-otp', { email: form.email.trim() });
    setOtpSent(true);
    setOtpEmail(form.email.trim().toLowerCase());
    setOtp('');
    setOtpMessage(data.message);
    setCooldown(data.resendCooldownSeconds);
    setExpiresInMinutes(data.otpExpiresInMinutes);
  };

  const resendOtp = async () => {
    if (loading || cooldown > 0 || success) return;
    setLoading(true);
    setApiError('');
    setOtpMessage('');
    try {
      await sendOtp();
    } catch (err) {
      const error = err as { response?: { data?: { message?: string } } };
      setApiError(error.response?.data?.message || 'Không thể gửi lại mã OTP. Vui lòng thử lại.');
    } finally {
      setLoading(false);
    }
  };

  const strength = (() => {
    const p = form.password;
    if (!p) return null;
    if (p.length < MIN_PASSWORD_LENGTH) return { label: 'Chưa đủ 8 ký tự', cls: styles.strengthWeak, w: '33%' };
    if (p.length < 12) return { label: 'Trung bình', cls: styles.strengthMedium, w: '66%' };
    return { label: 'Mạnh', cls: styles.strengthStrong, w: '100%' };
  })();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (loading || success) return;

    if (form.fullName.trim().length < 2) {
      setApiError('Họ và tên phải có ít nhất 2 ký tự.');
      return;
    }

    if (form.password.length < MIN_PASSWORD_LENGTH) {
      setPasswordError('Mật khẩu phải có ít nhất 8 ký tự.');
      return;
    }
    if (exceedsPasswordByteLimit(form.password)) {
      setPasswordError('Mật khẩu vượt quá giới hạn 72 byte.');
      return;
    }
    if (form.password !== form.confirmPassword) {
      setPasswordError('Mật khẩu xác nhận không khớp.');
      return;
    }
    setPasswordError('');
    setApiError('');
    setLoading(true);

    try {
      if (!otpSent) {
        if (otpEmail === form.email.trim().toLowerCase()) {
          setOtpSent(true);
        } else {
          await sendOtp();
        }
        return;
      }
      await axiosClient.post('/api/auth/register', {
        username: form.fullName,
        email: form.email,
        password: form.password,
        otp,
      });

      setSuccess(true);
      setOtpMessage('');
      setForm({ fullName: '', email: '', password: '', confirmPassword: '' });
      setOtp('');
    } catch (err) {
      const axiosError = err as { response?: { data?: { detail?: string; message?: string } } };
      const msg =
        axiosError?.response?.data?.detail ||
        axiosError?.response?.data?.message ||
        'Đăng ký thất bại. Vui lòng thử lại.';
      setApiError(msg);
    } finally {
      setLoading(false);
    }
  };

  const EyeOpen = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" /><circle cx="12" cy="12" r="3" />
    </svg>
  );
  const EyeOff = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24" /><line x1="1" y1="1" x2="23" y2="23" />
    </svg>
  );

  return (
    <div className={styles.page}>

      <div className={styles.wrap}>
        <div className={styles.card}>
          <div className={styles.cardHead}>
            <div className={styles.cardIcon}>
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10" /><polyline points="12 6 12 12 16 14" />
              </svg>
            </div>
            <h1 className={styles.cardTitle}>{otpSent ? 'Xác thực email' : 'Tạo tài khoản'}</h1>
            <p className={styles.cardSub}>{otpSent ? 'Nhập mã OTP để hoàn tất đăng ký' : 'Miễn phí — bắt đầu ngay hôm nay'}</p>
          </div>

          {/* Success banner */}
          {success && (
            <div role="status" className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-soft-border bg-emerald-soft px-3.5 py-2.5 text-sm text-emerald-soft-text">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                <polyline points="20 6 9 17 4 12" />
              </svg>
              Đăng ký thành công! Đang chuyển hướng đến trang đăng nhập...
            </div>
          )}

          {/* API error banner */}
          {apiError && (
            <div role="alert" className="mb-4 flex items-center gap-2 rounded-lg border border-destructive/30 bg-destructive-soft px-3.5 py-2.5 text-sm text-destructive">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10" /><line x1="12" y1="8" x2="12" y2="12" /><line x1="12" y1="16" x2="12.01" y2="16" />
              </svg>
              {apiError}
            </div>
          )}

          {!success && <form onSubmit={handleSubmit} className={styles.form}>
            {!otpSent && <>
            {/* Full Name */}
            <div className={styles.field}>
              <label htmlFor="fullName" className={styles.label}>Họ và tên</label>
              <div className={styles.inputWrap}>
                <span className={styles.inputIcon}>
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="12" cy="7" r="4" />
                  </svg>
                </span>
                <input id="fullName" type="text" placeholder="Nguyễn Văn An" required minLength={2} maxLength={50} disabled={loading} value={form.fullName}
                  onChange={(e) => setForm({ ...form, fullName: e.target.value })} className={styles.input}
                  autoComplete="name" />
              </div>
            </div>

            {/* Email */}
            <div className={styles.field}>
              <label htmlFor="reg-email" className={styles.label}>Email</label>
              <div className={styles.inputWrap}>
                <span className={styles.inputIcon}>
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z" /><polyline points="22,6 12,13 2,6" />
                  </svg>
                </span>
                <input id="reg-email" type="email" placeholder="you@example.com" required maxLength={254} disabled={loading} value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })} className={styles.input}
                  autoComplete="email" />
              </div>
            </div>

            {/* Password */}
            <div className={styles.field}>
              <label htmlFor="reg-password" className={styles.label}>Mật khẩu</label>
              <div className={styles.inputWrap}>
                <span className={styles.inputIcon}>
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <rect x="3" y="11" width="18" height="11" rx="2" ry="2" /><path d="M7 11V7a5 5 0 0 1 10 0v4" />
                  </svg>
                </span>
                <input id="reg-password" type={showPassword ? 'text' : 'password'} placeholder="Ít nhất 8 ký tự"
                  required disabled={loading} minLength={MIN_PASSWORD_LENGTH} maxLength={72} value={form.password}
                  onChange={(e) => { setForm({ ...form, password: e.target.value }); setPasswordError(''); }}
                  className={`${styles.input} ${styles.inputWithEye}`}
                  autoComplete="new-password" />
                <button type="button" className={styles.eyeBtn} onClick={() => setShowPassword(!showPassword)}>
                  {showPassword ? <EyeOff /> : <EyeOpen />}
                </button>
              </div>
              {strength && (
                <div className={styles.strengthRow}>
                  <div className={styles.strengthBar}>
                    <div className={`${styles.strengthFill} ${strength.cls}`} style={{ width: strength.w }} />
                  </div>
                  <span className={styles.strengthLabel}>{strength.label}</span>
                </div>
              )}
            </div>

            {/* Confirm Password */}
            <div className={styles.field}>
              <label htmlFor="confirm-password" className={styles.label}>Xác nhận mật khẩu</label>
              <div className={styles.inputWrap}>
                <span className={styles.inputIcon}>
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <rect x="3" y="11" width="18" height="11" rx="2" ry="2" /><path d="M7 11V7a5 5 0 0 1 10 0v4" />
                  </svg>
                </span>
                <input id="confirm-password" type={showConfirm ? 'text' : 'password'} placeholder="Nhập lại mật khẩu"
                  required disabled={loading} minLength={MIN_PASSWORD_LENGTH} maxLength={72} value={form.confirmPassword}
                  onChange={(e) => { setForm({ ...form, confirmPassword: e.target.value }); setPasswordError(''); }}
                  className={`${styles.input} ${styles.inputWithEye} ${passwordError ? styles.inputError : ''}`}
                  autoComplete="new-password" />
                <button type="button" className={styles.eyeBtn} onClick={() => setShowConfirm(!showConfirm)}>
                  {showConfirm ? <EyeOff /> : <EyeOpen />}
                </button>
              </div>
              {passwordError && <p className={styles.errorText}>{passwordError}</p>}
            </div>

            {/* Terms */}
            <p className={styles.termsText}>
              Bằng cách đăng ký, bạn đồng ý với{' '}
              <Link href="#" className={styles.termsLink}>Điều khoản sử dụng</Link>{' '}và{' '}
              <Link href="#" className={styles.termsLink}>Chính sách bảo mật</Link>.
            </p>
            </>}

            {otpSent && <>
              <p className={styles.cardSub}>
                Mã gồm 6 chữ số đã được gửi đến <strong>{form.email.trim()}</strong>.
                Mã có hiệu lực trong {expiresInMinutes} phút. Vui lòng kiểm tra cả thư mục spam.
              </p>
              {otpMessage && <p role="status" className={styles.cardSub}>{otpMessage}</p>}
              <div className={styles.field}>
                <label htmlFor="registration-otp" className={styles.label}>Mã xác thực OTP</label>
                <input id="registration-otp" type="text" inputMode="numeric" autoComplete="one-time-code"
                  autoFocus required pattern="[0-9]{6}" maxLength={6} disabled={loading}
                  value={otp} onChange={(event) => setOtp(event.target.value.replace(/[^0-9]/g, ''))}
                  className={`${styles.input} ${styles.otpInput}`} placeholder="000000" />
              </div>
              <div className={styles.otpActions}>
                <button type="button" className={styles.secondaryBtn} disabled={loading || cooldown > 0}
                  onClick={resendOtp}>
                  {cooldown > 0 ? `Gửi lại sau ${cooldown}s` : 'Gửi lại mã OTP'}
                </button>
                <button type="button" className={styles.secondaryBtn} disabled={loading}
                  onClick={() => { setOtpSent(false); setOtp(''); setApiError(''); setOtpMessage(''); }}>
                  Sửa thông tin đăng ký
                </button>
              </div>
            </>}

            {/* Submit */}
            <button type="submit" disabled={loading || success} className={styles.submitBtn}>
              {loading ? (
                <svg width="16" height="16" className={styles.spinner} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M21 12a9 9 0 1 1-6.219-8.56" />
                </svg>
              ) : (
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="5" y1="12" x2="19" y2="12" /><polyline points="12 5 19 12 12 19" />
                </svg>
              )}
              {loading ? (otpSent ? 'Đang xử lý...' : 'Đang gửi mã OTP...') : (otpSent ? 'Xác thực và tạo tài khoản' : 'Gửi mã xác thực')}
            </button>
          </form>}

          <p className={styles.footerText}>
            Đã có tài khoản?{' '}
            <Link href="/login" className={styles.footerLink}>Đăng nhập</Link>
          </p>
        </div>

        <Link href="/" className={styles.backLink}>← Quay lại trang chủ</Link>
      </div>
    </div>
  );
}
