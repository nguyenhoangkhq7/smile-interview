package fit.iuh.common.mail;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;

/**
 * Separate Spring bean so {@link Async} invocations go through the proxy cleanly.
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class AsyncPasswordResetMailRunner {

    private final EmailService emailService;

    @Async
    public void sendAsync(String toEmail, String recipientName, String otpCode, int expiresInMinutes) {
        try {
            emailService.sendPasswordResetOtp(toEmail, recipientName, otpCode, expiresInMinutes);
        } catch (Exception ex) {
            log.error("[MAIL] Failed to dispatch password reset OTP email to {}: {}", toEmail, ex.getMessage(), ex);
        }
    }
}
