package fit.iuh.common.mail;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.mail.internet.InternetAddress;
import jakarta.mail.internet.MimeMessage;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.mail.javamail.MimeMessageHelper;
import org.springframework.stereotype.Service;
import org.springframework.web.util.HtmlUtils;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Default {@link EmailService} supporting four providers configured via {@code app.mail.provider}:
 * <ul>
 *   <li>{@code console} — logs OTPs to application logs for local development</li>
 *   <li>{@code resend}  — sends via Resend HTTPS API (port 443, AWS EC2 friendly)</li>
 *   <li>{@code brevo}   — sends via Brevo Transactional Email HTTPS API (port 443, AWS EC2 friendly)</li>
 *   <li>{@code smtp}    — fallback using Spring {@link JavaMailSender}</li>
 * </ul>
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class DefaultEmailService implements EmailService {

    private static final String SUBJECT_PASSWORD_RESET = "Mã xác thực đặt lại mật khẩu — Smile Interview";
    private static final HttpClient HTTP_CLIENT = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(10))
            .build();

    private final ObjectMapper objectMapper;
    private final ObjectProvider<JavaMailSender> mailSenderProvider;

    @Value("${app.mail.provider:console}")
    private String provider;

    @Value("${app.mail.from-email:no-reply@smile-interview.local}")
    private String fromEmail;

    @Value("${app.mail.from-name:Smile Interview}")
    private String fromName;

    @Value("${app.mail.resend.api-key:}")
    private String resendApiKey;

    @Value("${app.mail.resend.api-url:https://api.resend.com/emails}")
    private String resendApiUrl;

    @Value("${app.mail.brevo.api-key:}")
    private String brevoApiKey;

    @Value("${app.mail.brevo.api-url:https://api.brevo.com/v3/smtp/email}")
    private String brevoApiUrl;

    @Value("${spring.mail.host:}")
    private String smtpHost;

    @Override
    public void sendRegistrationOtp(String toEmail, String otpCode, int expiresInMinutes) {
        String subject = "Mã xác thực đăng ký tài khoản — Smile Interview";
        String text = "Mã OTP đăng ký Smile Interview của bạn là: " + otpCode
                + ". Mã có hiệu lực trong " + expiresInMinutes + " phút và chỉ dùng một lần. "
                + "Nếu bạn không đăng ký tài khoản, hãy bỏ qua email này. Không chia sẻ mã với bất kỳ ai.";
        String html = "<html lang=\"vi\"><body><h2>Xác thực đăng ký Smile Interview</h2><p>"
                + HtmlUtils.htmlEscape(text) + "</p></body></html>";
        String normalizedProvider = provider == null ? "console" : provider.trim().toLowerCase(Locale.ROOT);
        switch (normalizedProvider) {
            case "console" -> log.info("[MAIL][CONSOLE] Registration OTP for {} is {} (expires in {} minutes)",
                    toEmail, otpCode, expiresInMinutes);
            case "resend" -> sendViaResend(toEmail, subject, html, text);
            case "brevo" -> sendViaBrevo(toEmail, "bạn", subject, html, text);
            case "smtp" -> sendViaSmtp(toEmail, subject, html, text);
            default -> throw new IllegalStateException("Unsupported app.mail.provider: " + provider);
        }
    }

    @Override
    public void sendPasswordResetOtp(String toEmail, String recipientName, String otpCode, int expiresInMinutes) {
        String normalizedProvider = provider == null ? "console" : provider.trim().toLowerCase(Locale.ROOT);
        String safeName = (recipientName == null || recipientName.isBlank()) ? "bạn" : recipientName.trim();
        String htmlContent = buildPasswordResetHtml(safeName, otpCode, expiresInMinutes);
        String textContent = buildPasswordResetText(safeName, otpCode, expiresInMinutes);

        switch (normalizedProvider) {
            case "console" -> log.info(
                    "[MAIL][CONSOLE] Password reset OTP for {} is {} (expires in {} minutes)",
                    toEmail, otpCode, expiresInMinutes
            );
            case "resend" -> sendViaResend(toEmail, SUBJECT_PASSWORD_RESET, htmlContent, textContent);
            case "brevo" -> sendViaBrevo(toEmail, safeName, SUBJECT_PASSWORD_RESET, htmlContent, textContent);
            case "smtp" -> sendViaSmtp(toEmail, SUBJECT_PASSWORD_RESET, htmlContent, textContent);
            default -> throw new IllegalStateException("Unsupported app.mail.provider: " + provider);
        }
    }

    @Override
    public void sendAuditOtp(String email, String code) {
        String subject = "Smile Interview · Xác minh chuyên gia kiểm định";
        String body = "Mã truy cập phiếu kiểm định của bạn là " + code
                + ". Mã có hiệu lực 5 phút. Vui lòng không chia sẻ mã này.";
        switch (provider.strip().toLowerCase(Locale.ROOT)) {
            case "resend" -> sendViaResend(email, subject, body, body);
            case "brevo" -> sendViaBrevo(email, "Chuyên gia", subject, body, body);
            case "smtp" -> sendViaSmtp(email, subject, body, body);
            case "console" -> log.info("[MAIL][CONSOLE] Audit test OTP {}", code);
            default -> throw new IllegalStateException("Unsupported mail provider");
        }
    }

    private void sendViaResend(
            String toEmail,
            String subject,
            String htmlContent,
            String textContent) {

        if (resendApiKey == null || resendApiKey.isBlank()) {
            throw new IllegalStateException("APP_MAIL_RESEND_API_KEY is required when APP_MAIL_PROVIDER=resend");
        }
        if (fromEmail == null || fromEmail.isBlank()) {
            throw new IllegalStateException("APP_MAIL_FROM is required when APP_MAIL_PROVIDER=resend");
        }

        String trimmedFrom = fromEmail.trim();
        String displayName = (fromName == null || fromName.isBlank()) ? "Smile Interview" : fromName.trim();
        String formattedFrom = (trimmedFrom.contains("<") && trimmedFrom.contains(">"))
                ? trimmedFrom
                : displayName + " <" + trimmedFrom + ">";

        try {
            Map<String, Object> payload = Map.of(
                    "from", formattedFrom,
                    "to", List.of(toEmail),
                    "subject", subject,
                    "html", htmlContent,
                    "text", textContent
            );

            String body = objectMapper.writeValueAsString(payload);
            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(resendApiUrl.trim()))
                    .timeout(Duration.ofSeconds(15))
                    .header("accept", "application/json")
                    .header("content-type", "application/json")
                    .header("user-agent", "smile-interview-backend/1.0")
                    .header("authorization", "Bearer " + resendApiKey.trim())
                    .POST(HttpRequest.BodyPublishers.ofString(body, StandardCharsets.UTF_8))
                    .build();

            HttpResponse<String> response = HTTP_CLIENT.send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() < 200 || response.statusCode() >= 300) {
                log.error("[MAIL][RESEND] Failed to send email to {} | status={} body={}",
                        toEmail, response.statusCode(), response.body());
                throw new IllegalStateException("Resend API returned HTTP " + response.statusCode());
            }
            log.info("[MAIL][RESEND] Email sent to {}", toEmail);
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Interrupted while sending email via Resend", ex);
        } catch (IllegalStateException ex) {
            throw ex;
        } catch (Exception ex) {
            throw new IllegalStateException("Failed to send email via Resend", ex);
        }
    }

    private void sendViaBrevo(
            String toEmail,
            String recipientName,
            String subject,
            String htmlContent,
            String textContent) {

        if (brevoApiKey == null || brevoApiKey.isBlank()) {
            throw new IllegalStateException("APP_MAIL_BREVO_API_KEY is required when APP_MAIL_PROVIDER=brevo");
        }
        if (fromEmail == null || fromEmail.isBlank()) {
            throw new IllegalStateException("APP_MAIL_FROM is required when APP_MAIL_PROVIDER=brevo");
        }

        try {
            Map<String, Object> payload = Map.of(
                    "sender", Map.of(
                            "name", fromName == null || fromName.isBlank() ? "Smile Interview" : fromName.trim(),
                            "email", fromEmail.trim()
                    ),
                    "to", List.of(Map.of(
                            "email", toEmail,
                            "name", recipientName
                    )),
                    "subject", subject,
                    "htmlContent", htmlContent,
                    "textContent", textContent
            );

            String body = objectMapper.writeValueAsString(payload);
            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(brevoApiUrl.trim()))
                    .timeout(Duration.ofSeconds(15))
                    .header("accept", "application/json")
                    .header("content-type", "application/json")
                    .header("api-key", brevoApiKey.trim())
                    .POST(HttpRequest.BodyPublishers.ofString(body, StandardCharsets.UTF_8))
                    .build();

            HttpResponse<String> response = HTTP_CLIENT.send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() < 200 || response.statusCode() >= 300) {
                log.error("[MAIL][BREVO] Failed to send email to {} | status={} body={}",
                        toEmail, response.statusCode(), response.body());
                throw new IllegalStateException("Brevo API returned HTTP " + response.statusCode());
            }
            log.info("[MAIL][BREVO] Email sent to {}", toEmail);
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Interrupted while sending email via Brevo", ex);
        } catch (IllegalStateException ex) {
            throw ex;
        } catch (Exception ex) {
            throw new IllegalStateException("Failed to send email via Brevo", ex);
        }
    }

    private void sendViaSmtp(String toEmail, String subject, String htmlContent, String textContent) {
        JavaMailSender mailSender = mailSenderProvider.getIfAvailable();
        if (mailSender == null || smtpHost == null || smtpHost.isBlank()) {
            throw new IllegalStateException("SMTP mail host is not configured (set MAIL_HOST when APP_MAIL_PROVIDER=smtp)");
        }
        try {
            MimeMessage message = mailSender.createMimeMessage();
            MimeMessageHelper helper = new MimeMessageHelper(message, true, StandardCharsets.UTF_8.name());
            helper.setFrom(new InternetAddress(
                    fromEmail.trim(),
                    fromName == null || fromName.isBlank() ? "Smile Interview" : fromName.trim(),
                    StandardCharsets.UTF_8.name()
            ));
            helper.setTo(toEmail);
            helper.setSubject(subject);
            helper.setText(textContent, htmlContent);
            mailSender.send(message);
            log.info("[MAIL][SMTP] Email sent to {}", toEmail);
        } catch (Exception ex) {
            throw new IllegalStateException("Failed to send email via SMTP", ex);
        }
    }

    private static String buildPasswordResetHtml(String recipientName, String otpCode, int expiresInMinutes) {
        String escapedName = HtmlUtils.htmlEscape(recipientName);
        String escapedOtp = HtmlUtils.htmlEscape(otpCode);
        return """
                <!DOCTYPE html>
                <html lang="vi">
                <head><meta charset="UTF-8" /></head>
                <body style="margin:0;padding:24px;background-color:#f8fafc;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#0f172a;">
                  <div style="max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:16px;padding:32px;">
                    <h2 style="margin:0 0 12px;font-size:20px;color:#0f172a;">Đặt lại mật khẩu Smile Interview</h2>
                    <p style="margin:0 0 16px;font-size:14px;line-height:1.6;color:#334155;">
                      Xin chào <strong>%s</strong>,
                    </p>
                    <p style="margin:0 0 20px;font-size:14px;line-height:1.6;color:#334155;">
                      Chúng tôi nhận được yêu cầu đặt lại mật khẩu cho tài khoản của bạn. Vui lòng nhập mã xác thực OTP bên dưới để tiếp tục:
                    </p>
                    <div style="text-align:center;margin:24px 0;padding:18px 16px;background:#f1f5f9;border-radius:12px;border:1px dashed #94a3b8;">
                      <span style="font-size:32px;font-weight:800;letter-spacing:10px;color:#0f172a;font-family:'Courier New',monospace;">%s</span>
                    </div>
                    <p style="margin:0 0 12px;font-size:13px;line-height:1.6;color:#475569;">
                      Mã OTP có hiệu lực trong <strong>%d phút</strong> và chỉ dùng một lần.
                    </p>
                    <p style="margin:0;font-size:12px;line-height:1.6;color:#64748b;">
                      Nếu bạn không yêu cầu đặt lại mật khẩu, hãy bỏ qua email này và không chia sẻ mã OTP với bất kỳ ai.
                    </p>
                  </div>
                </body>
                </html>
                """.formatted(escapedName, escapedOtp, expiresInMinutes);
    }

    private static String buildPasswordResetText(String recipientName, String otpCode, int expiresInMinutes) {
        return """
                Xin chào %s,

                Mã OTP đặt lại mật khẩu Smile Interview của bạn là: %s

                Mã có hiệu lực trong %d phút và chỉ dùng một lần.
                Nếu bạn không yêu cầu thao tác này, hãy bỏ qua email này và không chia sẻ mã với bất kỳ ai.
                """.formatted(recipientName, otpCode, expiresInMinutes);
    }
}
