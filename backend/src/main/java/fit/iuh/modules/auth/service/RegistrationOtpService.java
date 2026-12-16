package fit.iuh.modules.auth.service;

import fit.iuh.common.mail.EmailService;
import fit.iuh.modules.auth.dto.RegistrationOtpDtos.RequestOtpResponse;
import fit.iuh.modules.auth.entity.RegistrationOtp;
import fit.iuh.modules.auth.repository.RegistrationOtpRepository;
import fit.iuh.modules.auth.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.HexFormat;
import java.util.Locale;

@Service
@Slf4j
@RequiredArgsConstructor
public class RegistrationOtpService {
    private static final SecureRandom RANDOM = new SecureRandom();
    private final RegistrationOtpRepository repository;
    private final UserRepository userRepository;
    private final EmailService emailService;

    @Value("${app.jwt.secret}")
    private String hmacSecret;
    @Value("${app.registration.otp-ttl-minutes:5}")
    private int ttlMinutes;
    @Value("${app.registration.resend-cooldown-seconds:60}")
    private int cooldownSeconds;
    @Value("${app.registration.max-attempts:5}")
    private int maxAttempts;
    @Value("${app.registration.max-requests-per-hour:5}")
    private int maxRequestsPerHour;

    @Transactional
    public RequestOtpResponse requestOtp(String rawEmail) {
        String email = normalizeEmail(rawEmail);
        rejectRegisteredEmail(email);
        // INSERT ON CONFLICT also serializes simultaneous first requests for an email.
        repository.createIfAbsent(email);
        RegistrationOtp record = repository.findForUpdate(email).orElseThrow();
        rejectRegisteredEmail(email);
        Instant now = Instant.now();
        if (record.getSentAt() != null && record.getSentAt().plusSeconds(cooldownSeconds).isAfter(now)) {
            long remaining = Math.max(1, Duration.between(now, record.getSentAt().plusSeconds(cooldownSeconds)).toSeconds() + 1);
            throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS,
                    "Vui lòng chờ " + remaining + " giây trước khi yêu cầu mã mới.");
        }
        if (record.getWindowStartedAt() == null || !record.getWindowStartedAt().plusSeconds(3600).isAfter(now)) {
            record.setWindowStartedAt(now);
            record.setRequestCount(0);
        }
        if (record.getRequestCount() >= maxRequestsPerHour) {
            throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS,
                    "Bạn đã yêu cầu quá nhiều mã OTP. Vui lòng thử lại sau một giờ.");
        }

        String otp = String.format(Locale.ROOT, "%06d", RANDOM.nextInt(1_000_000));
        // Fail the request and roll back if delivery fails, keeping the previous OTP usable.
        try {
            emailService.sendRegistrationOtp(email, otp, ttlMinutes);
        } catch (RuntimeException ex) {
            log.error("Failed to send registration OTP", ex);
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,
                    "Chưa thể gửi email xác thực. Vui lòng thử lại sau.", ex);
        }
        record.setOtpHash(hash(email, otp));
        record.setExpiresAt(Instant.now().plus(Duration.ofMinutes(ttlMinutes)));
        record.setSentAt(Instant.now());
        record.setAttemptCount(0);
        record.setRequestCount(record.getRequestCount() + 1);
        repository.save(record);
        return new RequestOtpResponse("Mã xác thực đã được gửi tới email của bạn.", cooldownSeconds, ttlMinutes);
    }

    // Joins register's transaction: consumption and account creation commit together.
    // Both transactions preserve failed attempt counts on validation errors.
    @Transactional(noRollbackFor = ResponseStatusException.class)
    public void consume(String email, String otp) {
        RegistrationOtp record = repository.findForUpdate(normalizeEmail(email)).orElseThrow(this::invalidOtp);
        if (record.getOtpHash() == null || record.getExpiresAt() == null || !record.getExpiresAt().isAfter(Instant.now())) {
            throw invalidOtp();
        }
        if (record.getAttemptCount() >= maxAttempts) {
            throw tooManyAttempts();
        }
        if (otp == null || !MessageDigest.isEqual(record.getOtpHash().getBytes(StandardCharsets.UTF_8),
                hash(record.getEmail(), otp).getBytes(StandardCharsets.UTF_8))) {
            record.setAttemptCount(record.getAttemptCount() + 1);
            repository.saveAndFlush(record);
            if (record.getAttemptCount() >= maxAttempts) throw tooManyAttempts();
            throw invalidOtp();
        }
        record.setOtpHash(null);
        repository.save(record);
    }

    public void rejectRegisteredEmail(String email) {
        if (userRepository.existsByEmailIgnoreCase(email)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Email này đã được đăng ký.");
        }
    }

    public static String normalizeEmail(String email) {
        return email.trim().toLowerCase(Locale.ROOT);
    }

    private ResponseStatusException invalidOtp() {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST, "Mã OTP không chính xác hoặc đã hết hạn.");
    }

    private ResponseStatusException tooManyAttempts() {
        return new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS,
                "Bạn đã nhập sai mã OTP quá số lần cho phép. Vui lòng yêu cầu mã mới.");
    }

    private String hash(String email, String otp) {
        try {
            byte[] key = MessageDigest.getInstance("SHA-256")
                    .digest(("registration-otp:" + hmacSecret).getBytes(StandardCharsets.UTF_8));
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(key, "HmacSHA256"));
            return HexFormat.of().formatHex(mac.doFinal((email + ":" + otp).getBytes(StandardCharsets.UTF_8)));
        } catch (GeneralSecurityException ex) {
            throw new IllegalStateException("HMAC-SHA256 unavailable", ex);
        }
    }
}
