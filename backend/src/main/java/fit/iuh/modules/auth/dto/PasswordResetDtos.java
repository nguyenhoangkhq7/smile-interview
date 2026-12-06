package fit.iuh.modules.auth.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * Request/response DTOs for the 3-step OTP password reset flow under {@code /api/auth/forgot-password}.
 */
public final class PasswordResetDtos {

    private PasswordResetDtos() {}

    public record RequestOtpRequest(
            @NotBlank(message = "Email không được để trống.")
            @Email(message = "Địa chỉ email không hợp lệ.")
            String email
    ) {
        public RequestOtpRequest {
            email = email == null ? null : email.trim();
        }
    }

    public record RequestOtpResponse(
            String message,
            long cooldownSeconds,
            int otpExpiresInMinutes
    ) {}

    public record VerifyOtpRequest(
            @NotBlank(message = "Email không được để trống.")
            @Email(message = "Địa chỉ email không hợp lệ.")
            String email,

            @NotBlank(message = "Mã OTP không được để trống.")
            @Pattern(regexp = "^\\d{6}$", message = "Mã OTP phải gồm đúng 6 chữ số.")
            String otp
    ) {
        public VerifyOtpRequest {
            email = email == null ? null : email.trim();
            otp = otp == null ? null : otp.trim();
        }
    }

    public record VerifyOtpResponse(
            String resetToken,
            long expiresInSeconds
    ) {}

    public record ResetPasswordRequest(
            @NotBlank(message = "Phiên đặt lại mật khẩu không hợp lệ.")
            String resetToken,

            @NotBlank(message = "Mật khẩu mới không được để trống.")
            @Size(min = 8, message = "Mật khẩu mới phải có ít nhất 8 ký tự.")
            String newPassword,

            @NotBlank(message = "Vui lòng xác nhận mật khẩu mới.")
            String confirmPassword
    ) {
        public ResetPasswordRequest {
            resetToken = resetToken == null ? null : resetToken.trim();
        }
    }

    public record ResetPasswordResponse(
            String message
    ) {}
}
