package fit.iuh.modules.auth;

import com.jayway.jsonpath.JsonPath;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.auth.repository.RefreshTokenRepository;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.RefreshTokenCookieManager;
import jakarta.servlet.Filter;
import jakarta.servlet.http.Cookie;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;

import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
class RefreshTokenAuthTest {

    private static final String PASSWORD = "Password123!";

    @Autowired WebApplicationContext context;
    @Autowired UserRepository userRepository;
    @Autowired RefreshTokenRepository refreshTokenRepository;
    @Autowired PasswordEncoder passwordEncoder;
    @Autowired RefreshTokenCookieManager cookieManager;

    private MockMvc mvc;
    private User testUser;

    @BeforeEach
    void setUp() {
        mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class))
                .build();

        String suffix = UUID.randomUUID().toString().substring(0, 8);
        testUser = userRepository.save(User.builder()
                .username("Refresh User")
                .email("refresh-" + suffix + "@smile.test")
                .password(passwordEncoder.encode(PASSWORD))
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
    void loginSetsHttpOnlyRefreshCookieAndRotatesOnRefresh() throws Exception {
        MvcResult loginResult = mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"password\":\"" + PASSWORD + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.accessToken").isNotEmpty())
                .andExpect(jsonPath("$.token").isNotEmpty())
                .andExpect(jsonPath("$.expiresIn").value(3600))
                .andExpect(jsonPath("$.refreshToken").doesNotExist())
                .andReturn();

        String setCookie = findRefreshSetCookie(loginResult);
        assertThat(setCookie)
                .contains("HttpOnly")
                .contains("Path=/api/auth")
                .contains("SameSite=Lax");
        String firstRefreshToken = extractCookieValue(setCookie);
        assertThat(firstRefreshToken).isNotBlank();

        // Refresh rotates the refresh token and returns a valid access token
        MvcResult refreshResult = mvc.perform(post("/api/auth/refresh")
                        .cookie(new Cookie(cookieManager.getCookieName(), firstRefreshToken)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.accessToken").isNotEmpty())
                .andExpect(jsonPath("$.expiresIn").value(3600))
                .andReturn();

        String rotatedRefreshToken = extractCookieValue(findRefreshSetCookie(refreshResult));
        assertThat(rotatedRefreshToken).isNotBlank().isNotEqualTo(firstRefreshToken);

        String refreshedAccessToken = JsonPath.read(refreshResult.getResponse().getContentAsString(), "$.accessToken");
        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + refreshedAccessToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.email").value(testUser.getEmail()));

        // Reusing the already-rotated first refresh token triggers reuse detection and revokes the entire family
        MvcResult reuseResult = mvc.perform(post("/api/auth/refresh")
                        .cookie(new Cookie(cookieManager.getCookieName(), firstRefreshToken)))
                .andExpect(status().isUnauthorized())
                .andReturn();
        assertThat(findRefreshSetCookie(reuseResult)).contains("Max-Age=0");

        // Because the whole family was revoked, the newer rotated token must also be rejected
        mvc.perform(post("/api/auth/refresh")
                        .cookie(new Cookie(cookieManager.getCookieName(), rotatedRefreshToken)))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void logoutRevokesRefreshTokenAndClearsCookie() throws Exception {
        MvcResult loginResult = mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"password\":\"" + PASSWORD + "\"}"))
                .andExpect(status().isOk())
                .andReturn();

        String refreshToken = extractCookieValue(findRefreshSetCookie(loginResult));

        MvcResult logoutResult = mvc.perform(post("/api/auth/logout")
                        .cookie(new Cookie(cookieManager.getCookieName(), refreshToken)))
                .andExpect(status().isOk())
                .andReturn();
        assertThat(findRefreshSetCookie(logoutResult)).contains("Max-Age=0");

        mvc.perform(post("/api/auth/refresh")
                        .cookie(new Cookie(cookieManager.getCookieName(), refreshToken)))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void changePasswordRevokesOldSessionsAndIssuesFreshSession() throws Exception {
        MvcResult loginResult = mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"password\":\"" + PASSWORD + "\"}"))
                .andExpect(status().isOk())
                .andReturn();

        String oldAccessToken = JsonPath.read(loginResult.getResponse().getContentAsString(), "$.accessToken");
        String oldRefreshToken = extractCookieValue(findRefreshSetCookie(loginResult));

        String newPassword = "NewPassword456!";
        MvcResult changeResult = mvc.perform(post("/api/auth/change-password")
                        .header("Authorization", "Bearer " + oldAccessToken)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"currentPassword\":\"" + PASSWORD + "\",\"newPassword\":\"" + newPassword + "\",\"confirmPassword\":\"" + newPassword + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.accessToken").isNotEmpty())
                .andReturn();

        String newAccessToken = JsonPath.read(changeResult.getResponse().getContentAsString(), "$.accessToken");
        String newRefreshToken = extractCookieValue(findRefreshSetCookie(changeResult));

        // Old access & refresh tokens are invalidated
        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + oldAccessToken))
                .andExpect(status().isUnauthorized());
        mvc.perform(post("/api/auth/refresh")
                        .cookie(new Cookie(cookieManager.getCookieName(), oldRefreshToken)))
                .andExpect(status().isUnauthorized());

        // New access & refresh tokens work
        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + newAccessToken))
                .andExpect(status().isOk());
        mvc.perform(post("/api/auth/refresh")
                        .cookie(new Cookie(cookieManager.getCookieName(), newRefreshToken)))
                .andExpect(status().isOk());
    }

    @Test
    void logoutAllRevokesAllActiveSessions() throws Exception {
        MvcResult session1 = mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"password\":\"" + PASSWORD + "\"}"))
                .andExpect(status().isOk())
                .andReturn();
        MvcResult session2 = mvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"email\":\"" + testUser.getEmail() + "\",\"password\":\"" + PASSWORD + "\"}"))
                .andExpect(status().isOk())
                .andReturn();

        String access1 = JsonPath.read(session1.getResponse().getContentAsString(), "$.accessToken");
        String refresh1 = extractCookieValue(findRefreshSetCookie(session1));
        String access2 = JsonPath.read(session2.getResponse().getContentAsString(), "$.accessToken");
        String refresh2 = extractCookieValue(findRefreshSetCookie(session2));

        MvcResult logoutAllResult = mvc.perform(post("/api/auth/logout-all")
                        .header("Authorization", "Bearer " + access1))
                .andExpect(status().isOk())
                .andReturn();
        assertThat(findRefreshSetCookie(logoutAllResult)).contains("Max-Age=0");

        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + access1))
                .andExpect(status().isUnauthorized());
        mvc.perform(get("/api/auth/me").header("Authorization", "Bearer " + access2))
                .andExpect(status().isUnauthorized());
        mvc.perform(post("/api/auth/refresh").cookie(new Cookie(cookieManager.getCookieName(), refresh1)))
                .andExpect(status().isUnauthorized());
        mvc.perform(post("/api/auth/refresh").cookie(new Cookie(cookieManager.getCookieName(), refresh2)))
                .andExpect(status().isUnauthorized());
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
