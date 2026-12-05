package fit.iuh.modules.admin.aipolicy.service;

import org.junit.jupiter.api.Test;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.util.UUID;

import static fit.iuh.modules.admin.aipolicy.service.ApiKeyPasskeyService.Outcome.*;
import static org.assertj.core.api.Assertions.assertThat;

class ApiKeyPasskeyServiceTest {

    private static final class MutableClock extends Clock {
        private Instant instant;

        MutableClock(Instant start) {
            this.instant = start;
        }

        void advance(Duration delta) {
            instant = instant.plus(delta);
        }

        @Override public ZoneId getZone() { return ZoneId.of("UTC"); }
        @Override public Clock withZone(ZoneId zone) { return this; }
        @Override public Instant instant() { return instant; }
    }

    @Test
    void failsClosedWhenPasskeyIsNotConfigured() {
        var clock = new MutableClock(Instant.parse("2026-12-05T07:00:00Z"));
        var service = new ApiKeyPasskeyService("", 5, Duration.ofMinutes(15), clock);
        UUID admin = UUID.randomUUID();

        var result = service.verify(admin, "anything");
        assertThat(result.outcome()).isEqualTo(NOT_CONFIGURED);
        assertThat(result.status().configured()).isFalse();
    }

    @Test
    void locksAfterFiveWrongAttemptsAndRejectsEvenCorrectPasskeyWhileLocked() {
        var clock = new MutableClock(Instant.parse("2026-12-05T07:00:00Z"));
        var service = new ApiKeyPasskeyService("SecretPass#2026", 5, Duration.ofMinutes(15), clock);
        UUID admin = UUID.randomUUID();
        UUID otherAdmin = UUID.randomUUID();

        for (int attempt = 1; attempt <= 4; attempt++) {
            var res = service.verify(admin, "wrong-" + attempt);
            assertThat(res.outcome()).isEqualTo(INVALID);
            assertThat(res.status().failedAttempts()).isEqualTo(attempt);
            assertThat(res.status().remainingAttempts()).isEqualTo(5 - attempt);
            assertThat(res.status().locked()).isFalse();
        }

        // 5th wrong attempt triggers lockout
        var fifth = service.verify(admin, "wrong-5");
        assertThat(fifth.outcome()).isEqualTo(JUST_LOCKED);
        assertThat(fifth.status().locked()).isTrue();
        assertThat(fifth.status().remainingAttempts()).isZero();
        assertThat(fifth.status().retryAfterSeconds()).isEqualTo(900);

        // Even the right passkey is rejected while locked
        var blocked = service.verify(admin, "SecretPass#2026");
        assertThat(blocked.outcome()).isEqualTo(LOCKED);
        assertThat(blocked.status().locked()).isTrue();

        // Another admin is unaffected
        assertThat(service.verify(otherAdmin, "SecretPass#2026").outcome()).isEqualTo(VERIFIED);

        // After lockout window expires, attempts reset and correct passkey succeeds
        clock.advance(Duration.ofMinutes(15));
        assertThat(service.status(admin).locked()).isFalse();
        assertThat(service.status(admin).remainingAttempts()).isEqualTo(5);

        var unlocked = service.verify(admin, "SecretPass#2026");
        assertThat(unlocked.outcome()).isEqualTo(VERIFIED);
        assertThat(unlocked.status().failedAttempts()).isZero();
        assertThat(unlocked.status().remainingAttempts()).isEqualTo(5);
    }

    @Test
    void resetsFailedAttemptsAfterValidPasskey() {
        var clock = new MutableClock(Instant.parse("2026-12-05T07:00:00Z"));
        var service = new ApiKeyPasskeyService("SecretPass#2026", 5, Duration.ofMinutes(15), clock);
        UUID admin = UUID.randomUUID();

        assertThat(service.verify(admin, "bad-1").status().remainingAttempts()).isEqualTo(4);
        assertThat(service.verify(admin, "bad-2").status().remainingAttempts()).isEqualTo(3);

        var ok = service.verify(admin, "SecretPass#2026");
        assertThat(ok.outcome()).isEqualTo(VERIFIED);
        assertThat(ok.status().failedAttempts()).isZero();
        assertThat(ok.status().remainingAttempts()).isEqualTo(5);
    }
}
