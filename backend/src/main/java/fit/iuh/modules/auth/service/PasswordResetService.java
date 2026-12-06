package fit.iuh.modules.auth.service;

import fit.iuh.common.mail.PasswordResetMailDispatcher;
import fit.iuh.modules.auth.dto.PasswordResetDtos.RequestOtpRequest;
import fit.iuh.modules.auth.dto.PasswordResetDtos.RequestOtpResponse;
import fit.iuh.modules.auth.dto.PasswordResetDtos.ResetPasswordRequest;
import fit.iuh.modules.auth.dto.PasswordResetDtos.ResetPasswordResponse;
import fit.iuh.modules.auth.dto.PasswordResetDtos.VerifyOtpRequest;
import fit.iuh.modules.auth.dto.PasswordResetDtos.VerifyOtpResponse;
import fit.iuh.modules.auth.entity.PasswordResetOtp;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.auth.repository.PasswordResetOtpRepository;
import fit.iuh.modules.auth.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.web.server.ResponseStatusException;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;

/**
 * Handles the 3-step email OTP password reset flow:
 * <ol>
 *   <li>{@link #requestOtp(RequestOtpRequest)} — issue a 6-digit OTP (anti-enumeration + rate-limited)</li>
 *   <li>{@link #verifyOtp(VerifyOtpRequest)} — verify the OTP and mint a single-use reset token</li>
 *   <li>{@link #resetPassword(ResetPasswordRequest)} — consume the reset token, update password, revoke all sessions</li>
 * </ol>
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class PasswordResetService {

    private static final SecureRandom SECURE_RANDOM = new SecureRandom();
    private static final int MIN_PASSWORD_LENGTH = 8;
    private static final int MAX_PASSWORD_BYTES = 72;
    private static final int RESET_TOKEN_BYTES = 32;
    private static final Duration STALE_RETENTION = Duration.ofHours(24);
    private static final String GENERIC_REQUEST_MESSAGE =
            "Nếu email tồn tại trong hệ thống, mã OTP gồm 6 chữ số đã được gửi tới hộp thư của bạn.";

    private final UserRepository userRepository;
    private final PasswordResetOtpRepository otpRepository;
    private final PasswordEncoder passwordEncoder;
    private final RefreshTokenService refreshTokenService;
    private final PasswordResetMailDispatcher mailDispatcher;

    @Value("${app.jwt.secret}")
    private String hmacSecret;

    @Value("${app.password-reset.otp-ttl-minutes:5}")
    private int otpTtlMinutes;

    @Value("${app.password-reset.reset-token-ttl-minutes:10}")
    private int resetTokenTtlMinutes;

    @Value("${app.password-reset.resend-cooldown-seconds:60}")
    private long resendCooldownSeconds;

    @Value("${app.password-reset.max-attempts:5}")
    private int maxAttempts;

    @Value("${app.password-reset.max-requests-per-hour:5}")
    private int maxRequestsPerHour;

    @Transactional
    public RequestOtpResponse requestOtp(RequestOtpRequest request) {
        RequestOtpResponse genericResponse = new RequestOtpResponse(
                GENERIC_REQUEST_MESSAGE,
                resendCooldownSeconds,
                otpTtlMinutes
        );

        String email = request.email().trim();
        Optional<User> foundUser = userRepository.findByEmailIgnoreCase(email);
        if (foundUser.isEmpty()) {
            return genericResponse;
        }

        User user = userRepository.findForUpdate(foundUser.get().getId()).orElse(null);
        if (user == null || !user.isAccountNonLocked() || !user.isEnabled()) {
            log.info("Skipping password reset OTP for unavailable/locked account: {}", email);
            return genericResponse;
        }

        Instant now = Instant.now();

        Optional<PasswordResetOtp> latest = otpRepository.findFirstByUserIdOrderByCreatedAtDesc(user.getId());
        if (latest.isPresent() && latest.get().getCreatedAt().plusSeconds(resendCooldownSeconds).isAfter(now)) {
            log.warn("Password reset OTP request suppressed by cooldown for user={}", user.getId());
            return genericResponse;
        }

        long recentCount = otpRepository.countByUserIdAndCreatedAtAfter(user.getId(), now.minus(Duration.ofHours(1)));
        if (recentCount >= maxRequestsPerHour) {
            log.warn("Password reset OTP hourly limit ({}) reached for user={}", maxRequestsPerHour, user.getId());
            return genericResponse;
        }

        otpRepository.invalidateActiveByUserId(user.getId(), now);

        String rawOtp = generateSixDigitOtp();
        PasswordResetOtp otpEntity = PasswordResetOtp.builder()
                .id(UUID.randomUUID())
                .userId(user.getId())
                .otpHash(hashOtp(user.getId(), rawOtp))
                .expiresAt(now.plus(Duration.ofMinutes(otpTtlMinutes)))
                .attemptCount(0)
                .maxAttempts(maxAttempts)
                .createdAt(now)
                .build();
        otpRepository.saveAndFlush(otpEntity);

        String recipientEmail = user.getEmail();
        String recipientName = user.getDisplayUsername();
        int ttlMinutes = otpTtlMinutes;
        dispatchAfterCommit(() -> mailDispatcher.dispatchPasswordResetOtp(
                recipientEmail, recipientName, rawOtp, ttlMinutes));

        return genericResponse;
    }

    @Transactional(noRollbackFor = ResponseStatusException.class)
    public VerifyOtpResponse verifyOtp(VerifyOtpRequest request) {
        String email = request.email().trim();
        String submittedOtp = request.otp().trim();

        User user = userRepository.findByEmailIgnoreCase(email)
                .filter(u -> u.isAccountNonLocked() && u.isEnabled())
                .orElseThrow(this::invalidOtp);

        PasswordResetOtp activeOtp = otpRepository.findActiveByUserIdForUpdate(user.getId())
                .stream()
                .findFirst()
                .orElseThrow(this::invalidOtp);

        Instant now = Instant.now();
        if (activeOtp.getVerifiedAt() != null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Mã OTP đã được sử dụng. Vui lòng yêu cầu mã mới.");
        }
        if (activeOtp.isOtpExpired(now)) {
            activeOtp.setInvalidatedAt(now);
            otpRepository.save(activeOtp);
            throw invalidOtp();
        }
        if (activeOtp.getAttemptCount() >= activeOtp.getMaxAttempts()) {
            activeOtp.setInvalidatedAt(now);
            otpRepository.save(activeOtp);
            throw tooManyAttempts();
        }

        String candidateHash = hashOtp(user.getId(), submittedOtp);
        boolean matches = MessageDigest.isEqual(
                activeOtp.getOtpHash().getBytes(StandardCharsets.UTF_8),
                candidateHash.getBytes(StandardCharsets.UTF_8)
        );

        if (!matches) {
            int nextAttempts = activeOtp.getAttemptCount() + 1;
            activeOtp.setAttemptCount(nextAttempts);
            if (nextAttempts >= activeOtp.getMaxAttempts()) {
                activeOtp.setInvalidatedAt(now);
                otpRepository.saveAndFlush(activeOtp);
                throw tooManyAttempts();
            }
            otpRepository.saveAndFlush(activeOtp);
            throw invalidOtp();
        }

        String rawResetToken = generateResetToken();
        activeOtp.setVerifiedAt(now);
        activeOtp.setResetTokenHash(sha256Hex(rawResetToken));
        activeOtp.setResetTokenExpiresAt(now.plus(Duration.ofMinutes(resetTokenTtlMinutes)));
        otpRepository.saveAndFlush(activeOtp);

        return new VerifyOtpResponse(rawResetToken, resetTokenTtlMinutes * 60L);
    }

    @Transactional
    public ResetPasswordResponse resetPassword(ResetPasswordRequest request) {
        String newPassword = request.newPassword();
        if (newPassword.length() < MIN_PASSWORD_LENGTH) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Mật khẩu mới phải có ít nhất 8 ký tự.");
        }
        if (newPassword.getBytes(StandardCharsets.UTF_8).length > MAX_PASSWORD_BYTES) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Mật khẩu mới vượt quá giới hạn 72 byte.");
        }
        if (!Objects.equals(newPassword, request.confirmPassword())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Mật khẩu mới và xác nhận mật khẩu không khớp.");
        }

        Instant now = Instant.now();
        PasswordResetOtp otpRecord = otpRepository.findByResetTokenHashForUpdate(sha256Hex(request.resetToken().trim()))
                .orElseThrow(this::invalidResetSession);

        if (otpRecord.getVerifiedAt() == null
                || otpRecord.getConsumedAt() != null
                || otpRecord.getInvalidatedAt() != null
                || otpRecord.isResetTokenExpired(now)) {
            throw invalidResetSession();
        }

        User user = userRepository.findForUpdate(otpRecord.getUserId())
                .filter(u -> u.isAccountNonLocked() && u.isEnabled())
                .orElseThrow(this::invalidResetSession);

        otpRecord.setConsumedAt(now);
        otpRepository.saveAndFlush(otpRecord);

        user.setPassword(passwordEncoder.encode(newPassword));
        user.setTokenVersion(user.getTokenVersion() + 1);
        userRepository.saveAndFlush(user);

        refreshTokenService.revokeAllForUser(user.getId());
        otpRepository.invalidateActiveByUserId(user.getId(), now);

        log.info("Password reset completed via OTP for user={}", user.getEmail());
        return new ResetPasswordResponse("Đặt lại mật khẩu thành công. Vui lòng đăng nhập bằng mật khẩu mới.");
    }

    @Scheduled(cron = "0 15 3 * * *")
    @Transactional
    public void purgeStaleOtps() {
        Instant cutoff = Instant.now().minus(STALE_RETENTION);
        int deleted = otpRepository.deleteStaleBefore(cutoff);
        if (deleted > 0) {
            log.info("Purged {} stale password reset OTP records older than {}", deleted, cutoff);
        }
    }

    private void dispatchAfterCommit(Runnable action) {
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    action.run();
                }
            });
        } else {
            action.run();
        }
    }

    private ResponseStatusException invalidOtp() {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST, "Mã OTP không chính xác hoặc đã hết hạn.");
    }

    private ResponseStatusException tooManyAttempts() {
        return new ResponseStatusException(
                HttpStatus.BAD_REQUEST,
                "Bạn đã nhập sai mã OTP quá số lần cho phép. Vui lòng yêu cầu mã mới."
        );
    }

    private ResponseStatusException invalidResetSession() {
        return new ResponseStatusException(
                HttpStatus.BAD_REQUEST,
                "Phiên đặt lại mật khẩu không hợp lệ hoặc đã hết hạn. Vui lòng thực hiện lại."
        );
    }

    private String hashOtp(UUID userId, String otp) {
        try {
            byte[] keyMaterial = MessageDigest.getInstance("SHA-256")
                    .digest(("password-reset-otp:" + hmacSecret).getBytes(StandardCharsets.UTF_8));
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(keyMaterial, "HmacSHA256"));
            byte[] digest = mac.doFinal((userId.toString() + ":" + otp).getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (GeneralSecurityException ex) {
            throw new IllegalStateException("HMAC-SHA256 unavailable", ex);
        }
    }

    private static String generateSixDigitOtp() {
        return String.format("%06d", SECURE_RANDOM.nextInt(1_000_000));
    }

    private static String generateResetToken() {
        byte[] bytes = new byte[RESET_TOKEN_BYTES];
        SECURE_RANDOM.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }

    private static String sha256Hex(String value) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                    .digest(value.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }
}
