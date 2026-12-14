package fit.iuh.modules.auth.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public final class RegistrationOtpDtos {
    private RegistrationOtpDtos() {}

    public record RequestOtpRequest(
            @NotBlank(message = "Email không được để trống.")
            @Email(message = "Email không hợp lệ.")
            @Size(max = 254)
            String email) {
        public RequestOtpRequest {
            email = email == null ? null : email.trim();
        }
    }

    public record RequestOtpResponse(String message, int resendCooldownSeconds, int otpExpiresInMinutes) {}
}
