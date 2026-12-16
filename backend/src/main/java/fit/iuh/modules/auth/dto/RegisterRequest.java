package fit.iuh.modules.auth.dto;

import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/**
 * Request body for {@code POST /api/auth/register}.
 *
 * @param username display name chosen by the user
 * @param email    unique email address (used as login principal)
 * @param password plain-text password (will be BCrypt-hashed before storage)
 */
public record RegisterRequest(

        @NotBlank(message = "Username must not be blank")
        @Size(min = 2, max = 50, message = "Username must be between 2 and 50 characters")
        String username,

        @NotBlank(message = "Email must not be blank")
        @Email(message = "Email must be a valid email address")
        @Size(max = 254)
        String email,

        @NotBlank(message = "Password must not be blank")
        @Size(min = 8, message = "Mật khẩu phải có ít nhất 8 ký tự.")
        String password,

        @NotBlank(message = "Vui lòng nhập mã OTP được gửi tới email.")
        @Pattern(regexp = "^[0-9]{6}$", message = "Mã OTP phải gồm đúng 6 chữ số.")
        String otp
) {
    public RegisterRequest {
        username = username == null ? null : username.trim();
        email = email == null ? null : email.trim();
        otp = otp == null ? null : otp.trim();
    }
}
