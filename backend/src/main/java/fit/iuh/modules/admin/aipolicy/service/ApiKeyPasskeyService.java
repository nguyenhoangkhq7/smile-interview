package fit.iuh.modules.admin.aipolicy.service;

import fit.iuh.modules.admin.aipolicy.dto.AiPolicyDtos.PasskeyStatus;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

@Service
public class ApiKeyPasskeyService {
    public enum Outcome { VERIFIED, INVALID, LOCKED, JUST_LOCKED, NOT_CONFIGURED }

    public record Verification(Outcome outcome, PasskeyStatus status) {}

    private static final class AttemptState {
        int failedAttempts;
        Instant lockedUntil;
    }

    private final ConcurrentHashMap<UUID, AttemptState> attempts = new ConcurrentHashMap<>();
    private final String configuredPasskey;
    private final int maxAttempts;
    private final Duration lockDuration;
    private final Clock clock;

    @Autowired
    public ApiKeyPasskeyService(
            @Value("${app.security.api-key-passkey:}") String configuredPasskey,
            @Value("${app.security.api-key-passkey-max-attempts:5}") int maxAttempts,
            @Value("${app.security.api-key-passkey-lock-minutes:15}") long lockMinutes) {
        this(configuredPasskey, maxAttempts, Duration.ofMinutes(Math.max(1, lockMinutes)), Clock.systemUTC());
    }

    ApiKeyPasskeyService(String configuredPasskey, int maxAttempts, Duration lockDuration, Clock clock) {
        this.configuredPasskey = configuredPasskey == null ? "" : configuredPasskey.trim();
        this.maxAttempts = Math.max(1, maxAttempts);
        this.lockDuration = lockDuration;
        this.clock = clock;
    }

    public boolean isConfigured() {
        return !configuredPasskey.isEmpty();
    }

    public PasskeyStatus status(UUID actorId) {
        AttemptState state = attempts.computeIfAbsent(actorId, ignored -> new AttemptState());
        synchronized (state) {
            Instant now = clock.instant();
            expireIfElapsed(state, now);
            return snapshot(state, now);
        }
    }

    public Verification verify(UUID actorId, String suppliedPasskey) {
        AttemptState state = attempts.computeIfAbsent(actorId, ignored -> new AttemptState());
        synchronized (state) {
            Instant now = clock.instant();
            expireIfElapsed(state, now);
            if (!isConfigured()) {
                return new Verification(Outcome.NOT_CONFIGURED, snapshot(state, now));
            }
            if (isLocked(state, now)) {
                return new Verification(Outcome.LOCKED, snapshot(state, now));
            }
            String candidate = suppliedPasskey == null ? "" : suppliedPasskey;
            if (constantTimeEquals(configuredPasskey, candidate)) {
                state.failedAttempts = 0;
                state.lockedUntil = null;
                return new Verification(Outcome.VERIFIED, snapshot(state, now));
            }
            state.failedAttempts++;
            if (state.failedAttempts >= maxAttempts) {
                state.lockedUntil = now.plus(lockDuration);
                return new Verification(Outcome.JUST_LOCKED, snapshot(state, now));
            }
            return new Verification(Outcome.INVALID, snapshot(state, now));
        }
    }

    private void expireIfElapsed(AttemptState state, Instant now) {
        if (state.lockedUntil != null && !now.isBefore(state.lockedUntil)) {
            state.failedAttempts = 0;
            state.lockedUntil = null;
        }
    }

    private static boolean isLocked(AttemptState state, Instant now) {
        return state.lockedUntil != null && now.isBefore(state.lockedUntil);
    }

    private PasskeyStatus snapshot(AttemptState state, Instant now) {
        boolean locked = isLocked(state, now);
        long retryAfter = locked ? Math.max(1, Duration.between(now, state.lockedUntil).toSeconds()) : 0;
        int remaining = locked ? 0 : Math.max(0, maxAttempts - state.failedAttempts);
        return new PasskeyStatus(
                isConfigured(),
                locked,
                state.failedAttempts,
                maxAttempts,
                remaining,
                locked ? state.lockedUntil : null,
                retryAfter
        );
    }

    private static boolean constantTimeEquals(String expected, String actual) {
        return MessageDigest.isEqual(sha256(expected), sha256(actual));
    }

    private static byte[] sha256(String value) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8));
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }
}
