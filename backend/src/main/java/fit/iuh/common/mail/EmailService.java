package fit.iuh.common.mail;

/**
 * Abstraction for sending transactional emails (console, Brevo HTTP API, or SMTP).
 */
public interface EmailService {
    void sendRegistrationOtp(String toEmail, String otpCode, int expiresInMinutes);
    void sendAuditOtp(String email, String code);


    /**
     * Send a 6-digit password reset OTP email to the recipient.
     *
     * @param toEmail          recipient email address
     * @param recipientName    display name for greeting
     * @param otpCode          6-digit one-time passcode
     * @param expiresInMinutes OTP validity window in minutes
     */
    void sendPasswordResetOtp(String toEmail, String recipientName, String otpCode, int expiresInMinutes);
}
