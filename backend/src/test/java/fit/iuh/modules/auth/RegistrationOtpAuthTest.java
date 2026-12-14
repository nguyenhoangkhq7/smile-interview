package fit.iuh.modules.auth;

import fit.iuh.common.mail.EmailService;
import fit.iuh.modules.auth.repository.RegistrationOtpRepository;
import fit.iuh.modules.auth.repository.UserRepository;
import jakarta.servlet.Filter;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;

import java.time.Instant;
import java.util.Locale;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
class RegistrationOtpAuthTest {
    @Autowired WebApplicationContext context;
    @Autowired UserRepository users;
    @Autowired RegistrationOtpRepository otps;
    @Autowired PasswordEncoder passwordEncoder;
    @MockitoBean EmailService mail;
    private MockMvc mvc;
    private String email;

    @BeforeEach
    void setUp() {
        reset(mail);
        email = "register-" + UUID.randomUUID() + "@smile.test";
        mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
    }

    @AfterEach
    void cleanUp() {
        users.findByEmailIgnoreCase(email).ifPresent(users::delete);
        otps.deleteById(email);
    }

    @Test
    void registrationRequiresOtpAndCreatesAccountOnlyAfterVerification() throws Exception {
        mvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON)
                .content("{\"username\":\"New User\",\"email\":\"" + email + "\",\"password\":\"Password123!\"}"))
                .andExpect(status().isBadRequest());
        String code = requestCode();
        assertThat(users.existsByEmailIgnoreCase(email)).isFalse();
        assertThat(otps.findById(email).orElseThrow().getOtpHash()).isNotEqualTo(code);
        register(code, 201);
        var user = users.findByEmailIgnoreCase(email).orElseThrow();
        assertThat(passwordEncoder.matches("Password123!", user.getPassword())).isTrue();
        assertThat(otps.findById(email).orElseThrow().getOtpHash()).isNull();
        register(code, 409);
    }

    @Test
    void failedAttemptsCommitAcrossRequestsAndEventuallyBlockCorrectCode() throws Exception {
        String correct = requestCode();
        String wrong = correct.equals("000000") ? "000001" : "000000";
        for (int attempt = 1; attempt <= 5; attempt++) {
            register(wrong, attempt == 5 ? 429 : 400);
            assertThat(otps.findById(email).orElseThrow().getAttemptCount()).isEqualTo(attempt);
        }
        register(correct, 429);
        assertThat(users.existsByEmailIgnoreCase(email)).isFalse();
    }

    @Test
    void expiredOtpAndOtpForAnotherEmailAreRejected() throws Exception {
        String code = requestCode();
        mvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"username\":\"New User\",\"email\":\"other-" + email + "\",\"password\":\"Password123!\",\"otp\":\"" + code + "\"}"))
                .andExpect(status().isBadRequest());
        var otp = otps.findById(email).orElseThrow();
        otp.setExpiresAt(Instant.now().minusSeconds(1));
        otps.saveAndFlush(otp);
        register(code, 400);
        assertThat(users.existsByEmailIgnoreCase(email)).isFalse();
    }

    @Test
    void resendCooldownIsEnforcedAndMailFailureRollsBackTheRecord() throws Exception {
        requestCode();
        mvc.perform(post("/api/auth/register-otp").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + email + "\"}"))
                .andExpect(status().isTooManyRequests());
        var otp = otps.findById(email).orElseThrow();
        otp.setSentAt(Instant.now().minusSeconds(61));
        otps.saveAndFlush(otp);
        String originalHash = otp.getOtpHash();
        doThrow(new IllegalStateException("Mail unavailable")).when(mail)
                .sendRegistrationOtp(eq(email), anyString(), anyInt());
        mvc.perform(post("/api/auth/register-otp").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + email + "\"}"))
                .andExpect(status().isServiceUnavailable());
        assertThat(otps.findById(email).orElseThrow().getOtpHash()).isEqualTo(originalHash);
        assertThat(otps.findById(email).orElseThrow().getRequestCount()).isEqualTo(1);
    }

    private String requestCode() throws Exception {
        mvc.perform(post("/api/auth/register-otp").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\" " + email.toUpperCase(Locale.ROOT) + " \"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.otpExpiresInMinutes").value(5))
                .andExpect(jsonPath("$.otp").doesNotExist());
        ArgumentCaptor<String> code = ArgumentCaptor.forClass(String.class);
        verify(mail).sendRegistrationOtp(eq(email), code.capture(), eq(5));
        return code.getValue();
    }

    private void register(String code, int expectedStatus) throws Exception {
        var result = mvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON)
                .content("{\"username\":\"New User\",\"email\":\"" + email + "\",\"password\":\"Password123!\",\"otp\":\"" + code + "\"}"))
                .andExpect(status().is(expectedStatus));
        if (expectedStatus == 201) {
            result.andExpect(jsonPath("$.accessToken").isNotEmpty())
                    .andExpect(header().string("Set-Cookie", org.hamcrest.Matchers.containsString("HttpOnly")));
        }
    }
}
