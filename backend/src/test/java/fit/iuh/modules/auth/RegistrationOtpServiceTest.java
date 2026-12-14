package fit.iuh.modules.auth;

import fit.iuh.common.mail.EmailService;
import fit.iuh.modules.auth.entity.RegistrationOtp;
import fit.iuh.modules.auth.repository.RegistrationOtpRepository;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.service.RegistrationOtpService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.http.HttpStatus;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class RegistrationOtpServiceTest {
    private static final String EMAIL = "new@smile.test";
    private final RegistrationOtpRepository repository = mock(RegistrationOtpRepository.class);
    private final UserRepository users = mock(UserRepository.class);
    private final EmailService mail = mock(EmailService.class);
    private final RegistrationOtpService service = new RegistrationOtpService(repository, users, mail);
    private RegistrationOtp record;

    @BeforeEach
    void setUp() {
        ReflectionTestUtils.setField(service, "hmacSecret", "test-only-registration-secret");
        ReflectionTestUtils.setField(service, "ttlMinutes", 5);
        ReflectionTestUtils.setField(service, "cooldownSeconds", 60);
        ReflectionTestUtils.setField(service, "maxAttempts", 5);
        ReflectionTestUtils.setField(service, "maxRequestsPerHour", 5);
        record = new RegistrationOtp();
        record.setEmail(EMAIL);
        when(repository.findForUpdate(EMAIL)).thenReturn(Optional.of(record));
    }

    @Test
    void sendsSixDigitsAndStoresOnlyDigestForNormalizedEmail() {
        var response = service.requestOtp(" New@Smile.Test ");
        String otp = sentOtp();
        assertThat(otp).matches("[0-9]{6}");
        assertThat(record.getOtpHash()).hasSize(64).isNotEqualTo(otp);
        assertThat(record.getExpiresAt()).isAfter(Instant.now().plusSeconds(290));
        assertThat(record.getRequestCount()).isEqualTo(1);
        assertThat(response.resendCooldownSeconds()).isEqualTo(60);
        verify(repository).createIfAbsent(EMAIL);
        verify(users, never()).save(any());
    }

    @Test
    void correctCodeIsConsumedAndCannotBeReplayed() {
        service.requestOtp(EMAIL);
        String otp = sentOtp();
        service.consume("NEW@SMILE.TEST", otp);
        assertThat(record.getOtpHash()).isNull();
        assertStatus(() -> service.consume(EMAIL, otp), HttpStatus.BAD_REQUEST);
    }

    @Test
    void wrongAttemptsAreSavedAndCorrectCodeIsBlockedAfterFiveFailures() {
        service.requestOtp(EMAIL);
        String correct = sentOtp();
        String wrong = correct.equals("000000") ? "000001" : "000000";
        for (int attempt = 1; attempt <= 5; attempt++) {
            assertStatus(() -> service.consume(EMAIL, wrong),
                    attempt == 5 ? HttpStatus.TOO_MANY_REQUESTS : HttpStatus.BAD_REQUEST);
            assertThat(record.getAttemptCount()).isEqualTo(attempt);
        }
        verify(repository, times(5)).saveAndFlush(record);
        assertStatus(() -> service.consume(EMAIL, correct), HttpStatus.TOO_MANY_REQUESTS);
    }

    @Test
    void expiredAndMissingCodesCannotBeConsumed() {
        service.requestOtp(EMAIL);
        String otp = sentOtp();
        record.setExpiresAt(Instant.now().minusSeconds(1));
        assertStatus(() -> service.consume(EMAIL, otp), HttpStatus.BAD_REQUEST);
        when(repository.findForUpdate("other@smile.test")).thenReturn(Optional.empty());
        assertStatus(() -> service.consume("other@smile.test", otp), HttpStatus.BAD_REQUEST);
    }

    @Test
    void resendIsLimitedAndReplacesTheDigestAndAttemptCount() {
        service.requestOtp(EMAIL);
        assertStatus(() -> service.requestOtp(EMAIL), HttpStatus.TOO_MANY_REQUESTS);
        verify(mail, times(1)).sendRegistrationOtp(eq(EMAIL), anyString(), eq(5));
        record.setSentAt(Instant.now().minusSeconds(61));
        record.setAttemptCount(5);
        service.requestOtp(EMAIL);
        assertThat(record.getAttemptCount()).isZero();
        assertThat(record.getRequestCount()).isEqualTo(2);
        ArgumentCaptor<String> codes = ArgumentCaptor.forClass(String.class);
        verify(mail, times(2)).sendRegistrationOtp(eq(EMAIL), codes.capture(), eq(5));
        service.consume(EMAIL, codes.getAllValues().get(1));
    }

    @Test
    void hourlyLimitResetsAfterWindowExpires() {
        service.requestOtp(EMAIL);
        record.setSentAt(Instant.now().minusSeconds(61));
        record.setRequestCount(5);
        assertStatus(() -> service.requestOtp(EMAIL), HttpStatus.TOO_MANY_REQUESTS);
        record.setWindowStartedAt(Instant.now().minusSeconds(3601));
        service.requestOtp(EMAIL);
        assertThat(record.getRequestCount()).isEqualTo(1);
    }

    @Test
    void mailFailureDoesNotReplacePreviousCodeOrReportSuccess() {
        service.requestOtp(EMAIL);
        String otp = sentOtp();
        String hash = record.getOtpHash();
        record.setSentAt(Instant.now().minusSeconds(61));
        doThrow(new IllegalStateException("Mail unavailable")).when(mail)
                .sendRegistrationOtp(eq(EMAIL), anyString(), anyInt());
        assertStatus(() -> service.requestOtp(EMAIL), HttpStatus.SERVICE_UNAVAILABLE);
        assertThat(record.getOtpHash()).isEqualTo(hash);
        assertThat(record.getRequestCount()).isEqualTo(1);
        service.consume(EMAIL, otp);
    }

    @Test
    void existingAccountCannotRequestRegistrationOtp() {
        when(users.existsByEmailIgnoreCase(EMAIL)).thenReturn(true);
        assertStatus(() -> service.requestOtp(EMAIL), HttpStatus.CONFLICT);
        verifyNoInteractions(repository, mail);
    }

    private String sentOtp() {
        ArgumentCaptor<String> code = ArgumentCaptor.forClass(String.class);
        verify(mail).sendRegistrationOtp(eq(EMAIL), code.capture(), eq(5));
        return code.getValue();
    }

    private void assertStatus(Runnable action, HttpStatus expected) {
        assertThatThrownBy(action::run).isInstanceOfSatisfying(ResponseStatusException.class,
                ex -> assertThat(ex.getStatusCode()).isEqualTo(expected));
    }
}
