package fit.iuh.modules.auth.service;

import fit.iuh.modules.auth.entity.RefreshToken;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.auth.repository.RefreshTokenRepository;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.InvalidRefreshTokenException;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;
import java.util.UUID;

/**
 * Manages DB-backed refresh tokens with rotation, reuse detection, and per-session revocation.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class RefreshTokenService {

    private static final int TOKEN_BYTE_LENGTH = 32;
    private static final Duration CLEANUP_RETENTION = Duration.ofDays(7);
    private static final SecureRandom SECURE_RANDOM = new SecureRandom();

    private final RefreshTokenRepository refreshTokenRepository;
    private final UserRepository userRepository;

    @Value("${app.jwt.refresh-expiration-ms:2592000000}")
    private long refreshExpirationMs;

    public record RotatedToken(User user, String rawRefreshToken) {}

    @Transactional
    public String issue(User user) {
        return persistToken(user, UUID.randomUUID(), Instant.now()).rawToken();
    }

    @Transactional(noRollbackFor = InvalidRefreshTokenException.class)
    public RotatedToken rotate(String rawRefreshToken) {
        if (rawRefreshToken == null || rawRefreshToken.isBlank()) {
            throw new InvalidRefreshTokenException("Thiếu refresh token.");
        }

        Instant now = Instant.now();
        RefreshToken existing = refreshTokenRepository
                .findByTokenHashForUpdate(sha256Hex(rawRefreshToken))
                .orElseThrow(() -> new InvalidRefreshTokenException("Refresh token không hợp lệ."));

        if (existing.isRevoked()) {
            if (existing.getReplacedById() != null) {
                log.warn("Detected refresh token reuse for user={} family={}; revoking token family",
                        existing.getUserId(), existing.getFamilyId());
                refreshTokenRepository.revokeActiveByFamilyId(existing.getFamilyId(), now);
            }
            throw new InvalidRefreshTokenException("Refresh token đã bị thu hồi.");
        }

        if (existing.isExpired(now)) {
            existing.setRevokedAt(now);
            refreshTokenRepository.save(existing);
            throw new InvalidRefreshTokenException("Refresh token đã hết hạn.");
        }

        User user = userRepository.findById(existing.getUserId())
                .orElseThrow(() -> new InvalidRefreshTokenException("Tài khoản không tồn tại."));

        if (!user.isAccountNonLocked() || !user.isEnabled() || existing.getUserTokenVersion() != user.getTokenVersion()) {
            refreshTokenRepository.revokeActiveByFamilyId(existing.getFamilyId(), now);
            throw new InvalidRefreshTokenException("Phiên đăng nhập không còn hiệu lực.");
        }

        PersistedToken replacement = persistToken(user, existing.getFamilyId(), now);
        existing.setRevokedAt(now);
        existing.setReplacedById(replacement.entity().getId());
        refreshTokenRepository.save(existing);

        return new RotatedToken(user, replacement.rawToken());
    }

    @Transactional
    public void revoke(String rawRefreshToken) {
        if (rawRefreshToken == null || rawRefreshToken.isBlank()) {
            return;
        }
        refreshTokenRepository.findByTokenHashForUpdate(sha256Hex(rawRefreshToken))
                .ifPresent(token -> refreshTokenRepository.revokeActiveByFamilyId(token.getFamilyId(), Instant.now()));
    }

    @Transactional
    public void revokeAllForUser(UUID userId) {
        if (userId == null) {
            return;
        }
        refreshTokenRepository.revokeAllActiveByUserId(userId, Instant.now());
    }

    @Scheduled(cron = "0 0 3 * * *")
    @Transactional
    public void purgeStaleTokens() {
        Instant cutoff = Instant.now().minus(CLEANUP_RETENTION);
        int deleted = refreshTokenRepository.deleteExpiredOrRevokedBefore(cutoff);
        if (deleted > 0) {
            log.info("Purged {} stale refresh token records older than {}", deleted, cutoff);
        }
    }

    private record PersistedToken(RefreshToken entity, String rawToken) {}

    private PersistedToken persistToken(User user, UUID familyId, Instant now) {
        String rawToken = generateRawToken();
        RefreshToken entity = RefreshToken.builder()
                .id(UUID.randomUUID())
                .userId(user.getId())
                .familyId(familyId)
                .tokenHash(sha256Hex(rawToken))
                .userTokenVersion(user.getTokenVersion())
                .expiresAt(now.plusMillis(refreshExpirationMs))
                .createdAt(now)
                .build();
        RefreshToken saved = refreshTokenRepository.saveAndFlush(entity);
        return new PersistedToken(saved, rawToken);
    }

    private static String generateRawToken() {
        byte[] bytes = new byte[TOKEN_BYTE_LENGTH];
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
