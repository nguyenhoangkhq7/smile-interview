import axiosClient from '@/lib/axiosClient';

export interface RequestOtpResponse {
  message: string;
  cooldownSeconds: number;
  otpExpiresInMinutes: number;
}

export interface VerifyOtpResponse {
  resetToken: string;
  expiresInSeconds: number;
}

export interface ResetPasswordResponse {
  message: string;
}

export const passwordResetService = {
  async requestOtp(email: string): Promise<RequestOtpResponse> {
    const { data } = await axiosClient.post<RequestOtpResponse>(
      '/api/auth/forgot-password/request-otp',
      { email: email.trim() }
    );
    return data;
  },

  async verifyOtp(email: string, otp: string): Promise<VerifyOtpResponse> {
    const { data } = await axiosClient.post<VerifyOtpResponse>(
      '/api/auth/forgot-password/verify-otp',
      { email: email.trim(), otp: otp.trim() }
    );
    return data;
  },

  async resetPassword(
    resetToken: string,
    newPassword: string,
    confirmPassword: string
  ): Promise<ResetPasswordResponse> {
    const { data } = await axiosClient.post<ResetPasswordResponse>(
      '/api/auth/forgot-password/reset-password',
      { resetToken, newPassword, confirmPassword }
    );
    return data;
  },
};
