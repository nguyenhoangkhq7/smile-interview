package fit.iuh.modules.auth;

import com.jayway.jsonpath.JsonPath;
import fit.iuh.common.mail.EmailService;
import fit.iuh.modules.auth.entity.PasswordResetOtp;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.auth.repository.PasswordResetOtpRepository;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.RefreshTokenCookieManager;
import jakarta.servlet.Filter;
import jakarta.servlet.http.Cookie;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.reset;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
class PasswordResetAuthTest {

    private static final String INITIAL_PASSWORD = "InitialPass123!";
    private static final String NEW_PASSWORD = "NewStrongPass99!";

    @Autowired WebApplicationContext context;
    @Autowired UserRepository userRepository;
    @Autowired PasswordResetOtpRepository otpRepository;
    @Autowired PasswordEncoder passwordEncoder;
    @Autowired RefreshTokenCookieManager cookieManager;

    @MockitoBean EmailService emailService;

    private MockMvc mvc;
    private User testUser;

    @BeforeEach
    void setUp() {
        reset(emailService);
        mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class))
                .build();

        String suffix = UUID.randomUUID().toString().substring(0, 8);
        testUser = userRepository.save(User.builder()
                .username("Reset User")
                .email("reset-" + suffix + "@smile.test")
                .password(passwordEncoder.encode(INITIAL_PASSWORD))
                .role(Role.USER)
                .build());
    }

    @AfterEach
    void tearDown() {
        if (testUser != null && testUser.getId() != null) {
            userRepository.deleteById(testUser.getId());
        }
    }

    @Test
    void fullOtpResetFlowUpdatesPasswordRevokesSessionsAndPreventsReuse() throws Exception {
        // 1. Login first to obtain active access + refresh tokens
        MvcResult loginBefore = mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"password\":\"" + INITIAL_PASSWORD + "\"}"))
                .andExpect(status().isOk())
                .andReturn();

        String oldAccessToken = JsonPath.read(loginBefore.getResponse().getContentAsString(), "$.accessToken");
        String oldRefreshToken = extractCookieValue(findRefreshSetCookie(loginBefore));

        // 2. Request OTP (case-insensitive email with whitespace)
        mvc.perform(post("/api/auth/forgot-password/request-otp")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"  " + testUser.getEmail().toUpperCase() + "  \"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.cooldownSeconds").value(60))
                .andExpect(jsonPath("$.otpExpiresInMinutes").value(5));

        ArgumentCaptor<String> otpCaptor = ArgumentCaptor.forClass(String.class);
        verify(emailService, times(1)).sendPasswordResetOtp(
                eq(testUser.getEmail()),
                eq("Reset User"),
                otpCaptor.capture(),
                eq(5)
        );
        String otp = otpCaptor.getValue();
        assertThat(otp).matches("^\\d{6}$");

        // 3. Verify OTP -> get single-use reset token
        MvcResult verifyResult = mvc.perform(post("/api/auth/forgot-password/verify-otp")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"otp\":\"" + otp + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.resetToken").isNotEmpty())
                .andExpect(jsonPath("$.expiresInSeconds").value(600))
                .andReturn();

        String resetToken = JsonPath.read(verifyResult.getResponse().getContentAsString(), "$.resetToken");

        // Re-verifying the same OTP is rejected
        mvc.perform(post("/api/auth/forgot-password/verify-otp")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"otp\":\"" + otp + "\"}"))
                .andExpect(status().isBadRequest());

        // Short password (< 8 chars) is rejected before consuming the token
        mvc.perform(post("/api/auth/forgot-password/reset-password")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"resetToken\":\"" + resetToken + "\",\"newPassword\":\"1234567\",\"confirmPassword\":\"1234567\"}"))
                .andExpect(status().isBadRequest());

        // 4. Reset password with valid >= 8-char password
        mvc.perform(post("/api/auth/forgot-password/reset-password")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"resetToken\":\"" + resetToken + "\",\"newPassword\":\"" + NEW_PASSWORD + "\",\"confirmPassword\":\"" + NEW_PASSWORD + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.message").isNotEmpty());

        // Reusing resetToken is rejected
        mvc.perform(post("/api/auth/forgot-password/reset-password")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"resetToken\":\"" + resetToken + "\",\"newPassword\":\"AnotherPass123\",\"confirmPassword\":\"AnotherPass123\"}"))
                .andExpect(status().isBadRequest());

        // 5. Old JWT & refresh token are revoked
        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + oldAccessToken))
                .andExpect(status().isUnauthorized());
        mvc.perform(post("/api/auth/refresh")
                        .cookie(new Cookie(cookieManager.getCookieName(), oldRefreshToken)))
                .andExpect(status().isUnauthorized());

        // 6. Old password fails, new password succeeds
        mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"password\":\"" + INITIAL_PASSWORD + "\"}"))
                .andExpect(status().isUnauthorized());
        mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"password\":\"" + NEW_PASSWORD + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.accessToken").isNotEmpty());
    }

    @Test
    void unknownAndLockedAccountsReturnGeneric200WithoutSendingEmail() throws Exception {
        mvc.perform(post("/api/auth/forgot-password/request-otp")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"missing-user@smile.test\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.message").isNotEmpty());

        testUser.setLockedAt(Instant.now());
        testUser.setLockReason("Locked for test");
        userRepository.saveAndFlush(testUser);

        mvc.perform(post("/api/auth/forgot-password/request-otp")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.message").isNotEmpty());

        verifyNoInteractions(emailService);
    }

    @Test
    void cooldownSuppressesImmediateResendAndFiveWrongAttemptsInvalidateOtp() throws Exception {
        mvc.perform(post("/api/auth/forgot-password/request-otp")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\"}"))
                .andExpect(status().isOk());

        // Second immediate request inside 60s cooldown returns 200 but sends no second email
        mvc.perform(post("/api/auth/forgot-password/request-otp")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\"}"))
                .andExpect(status().isOk());

        ArgumentCaptor<String> otpCaptor = ArgumentCaptor.forClass(String.class);
        verify(emailService, times(1)).sendPasswordResetOtp(anyString(), anyString(), otpCaptor.capture(), anyInt());
        String validOtp = otpCaptor.getValue();
        String wrongOtp = validOtp.equals("000000") ? "111111" : "000000";

        // 5 wrong attempts exhaust max_attempts and invalidate the OTP
        for (int attempt = 0; attempt < 5; attempt++) {
            mvc.perform(post("/api/auth/forgot-password/verify-otp")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("{\"email\":\"" + testUser.getEmail() + "\",\"otp\":\"" + wrongOtp + "\"}"))
                    .andExpect(status().isBadRequest());
        }

        // Even the real OTP is now rejected
        mvc.perform(post("/api/auth/forgot-password/verify-otp")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"otp\":\"" + validOtp + "\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void expiredOtpIsRejected() throws Exception {
        mvc.perform(post("/api/auth/forgot-password/request-otp")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\"}"))
                .andExpect(status().isOk());

        ArgumentCaptor<String> otpCaptor = ArgumentCaptor.forClass(String.class);
        verify(emailService, times(1)).sendPasswordResetOtp(anyString(), anyString(), otpCaptor.capture(), anyInt());

        PasswordResetOtp stored = otpRepository.findFirstByUserIdOrderByCreatedAtDesc(testUser.getId()).orElseThrow();
        stored.setExpiresAt(Instant.now().minusSeconds(10));
        otpRepository.saveAndFlush(stored);

        mvc.perform(post("/api/auth/forgot-password/verify-otp")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"otp\":\"" + otpCaptor.getValue() + "\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void registerAndChangePasswordEnforceMinimumEightCharacters() throws Exception {
        String suffix = UUID.randomUUID().toString().substring(0, 8);
        mvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"username\":\"Short Pass\",\"email\":\"short-" + suffix + "@smile.test\",\"password\":\"1234567\"}"))
                .andExpect(status().isBadRequest());

        MvcResult loginResult = mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"password\":\"" + INITIAL_PASSWORD + "\"}"))
                .andExpect(status().isOk())
                .andReturn();
        String accessToken = JsonPath.read(loginResult.getResponse().getContentAsString(), "$.accessToken");

        mvc.perform(post("/api/auth/change-password")
                        .header("Authorization", "Bearer " + accessToken)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"currentPassword\":\"" + INITIAL_PASSWORD + "\",\"newPassword\":\"1234567\",\"confirmPassword\":\"1234567\"}"))
                .andExpect(status().isBadRequest());
    }

    private String findRefreshSetCookie(MvcResult result) {
        List<String> headers = result.getResponse().getHeaders(HttpHeaders.SET_COOKIE);
        return headers.stream()
                .filter(header -> header.startsWith(cookieManager.getCookieName() + "="))
                .findFirst()
                .orElseThrow(() -> new AssertionError("Missing refresh Set-Cookie header in: " + headers));
    }

    private String extractCookieValue(String setCookieHeader) {
        int eq = setCookieHeader.indexOf('=');
        int semi = setCookieHeader.indexOf(';');
        return semi > eq ? setCookieHeader.substring(eq + 1, semi) : setCookieHeader.substring(eq + 1);
    }
}
