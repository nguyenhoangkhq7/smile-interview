package fit.iuh.common.mail;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/**
 * Dispatches password reset emails asynchronously in production (to keep response
 * timing uniform) and synchronously when {@code app.mail.async=false} (e.g. in tests).
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class PasswordResetMailDispatcher {

    private final EmailService emailService;
    private final AsyncPasswordResetMailRunner asyncRunner;

    @Value("${app.mail.async:true}")
    private boolean asyncEnabled;

    public void dispatchPasswordResetOtp(String toEmail, String recipientName, String otpCode, int expiresInMinutes) {
        if (asyncEnabled) {
            asyncRunner.sendAsync(toEmail, recipientName, otpCode, expiresInMinutes);
            return;
        }
        try {
            emailService.sendPasswordResetOtp(toEmail, recipientName, otpCode, expiresInMinutes);
        } catch (Exception ex) {
            log.error("[MAIL] Failed to dispatch password reset OTP email to {}: {}", toEmail, ex.getMessage(), ex);
        }
    }
}
