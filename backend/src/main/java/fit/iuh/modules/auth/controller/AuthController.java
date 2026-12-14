package fit.iuh.modules.auth.controller;

import fit.iuh.modules.auth.dto.AuthResponse;
import fit.iuh.modules.auth.dto.ChangePasswordRequest;
import fit.iuh.modules.auth.dto.LoginRequest;
import fit.iuh.modules.auth.dto.RegisterRequest;
import fit.iuh.modules.auth.dto.RegistrationOtpDtos;
import fit.iuh.modules.auth.service.RegistrationOtpService;
import fit.iuh.modules.auth.dto.UpdateProfileRequest;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.auth.security.InvalidRefreshTokenException;
import fit.iuh.modules.auth.security.RefreshTokenCookieManager;
import fit.iuh.modules.auth.service.AuthService;
import fit.iuh.modules.auth.service.AuthService.AuthSession;
import fit.iuh.modules.session.entity.Resume;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.util.Map;

/**
 * REST controller exposing authentication endpoints under {@code /api/auth}.
 *
 * <ul>
 *   <li>{@code POST /api/auth/register}         — register a new user and issue tokens</li>
 *   <li>{@code POST /api/auth/login}             — authenticate and issue access JWT + HttpOnly refresh cookie</li>
 *   <li>{@code POST /api/auth/refresh}           — rotate refresh cookie and issue a fresh access JWT</li>
 *   <li>{@code POST /api/auth/logout}            — revoke current refresh token family and clear cookie</li>
 *   <li>{@code POST /api/auth/logout-all}        — revoke all sessions for the authenticated user</li>
 *   <li>{@code GET  /api/auth/me}                — return the currently authenticated user profile</li>
 *   <li>{@code POST /api/auth/change-password}   — change password, revoke old sessions, and issue fresh tokens</li>
 *   <li>{@code PUT  /api/auth/profile}           — update user profile details</li>
 *   <li>{@code POST /api/auth/avatar}            — upload a new profile avatar</li>
 *   <li>{@code POST /api/auth/default-resume}    — upload and set a new default CV</li>
 * </ul>
 */
@RestController
@RequestMapping("/api/auth")
@RequiredArgsConstructor
public class AuthController {

    private final AuthService authService;
    private final RefreshTokenCookieManager refreshCookieManager;
    private final RegistrationOtpService registrationOtpService;

    @PostMapping("/register-otp")
    public ResponseEntity<RegistrationOtpDtos.RequestOtpResponse> requestRegistrationOtp(
            @Valid @RequestBody RegistrationOtpDtos.RequestOtpRequest request) {
        return ResponseEntity.ok(registrationOtpService.requestOtp(request.email()));
    }

    @PostMapping("/register")
    public ResponseEntity<AuthResponse> register(
            @Valid @RequestBody RegisterRequest request,
            HttpServletResponse httpResponse) {

        AuthSession session = authService.register(request);
        refreshCookieManager.addRefreshCookie(httpResponse, session.refreshToken());
        return ResponseEntity.status(HttpStatus.CREATED).body(session.response());
    }

    @PostMapping("/login")
    public ResponseEntity<AuthResponse> login(
            @Valid @RequestBody LoginRequest request,
            HttpServletResponse httpResponse) {

        AuthSession session = authService.login(request);
        refreshCookieManager.addRefreshCookie(httpResponse, session.refreshToken());
        return ResponseEntity.ok(session.response());
    }

    @PostMapping("/refresh")
    public ResponseEntity<AuthResponse> refresh(
            HttpServletRequest httpRequest,
            HttpServletResponse httpResponse) {

        String rawRefreshToken = refreshCookieManager.extractRefreshToken(httpRequest).orElse(null);
        try {
            AuthSession session = authService.refresh(rawRefreshToken);
            refreshCookieManager.addRefreshCookie(httpResponse, session.refreshToken());
            return ResponseEntity.ok(session.response());
        } catch (InvalidRefreshTokenException ex) {
            refreshCookieManager.clearRefreshCookie(httpResponse);
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, ex.getMessage());
        }
    }

    @PostMapping("/logout")
    public ResponseEntity<Map<String, String>> logout(
            HttpServletRequest httpRequest,
            HttpServletResponse httpResponse) {

        refreshCookieManager.extractRefreshToken(httpRequest)
                .ifPresent(authService::logout);
        refreshCookieManager.clearRefreshCookie(httpResponse);
        return ResponseEntity.ok(Map.of("message", "Đăng xuất thành công."));
    }

    @PostMapping("/logout-all")
    public ResponseEntity<Map<String, String>> logoutAll(
            @AuthenticationPrincipal User user,
            HttpServletResponse httpResponse) {

        authService.logoutAll(requireUser(user));
        refreshCookieManager.clearRefreshCookie(httpResponse);
        return ResponseEntity.ok(Map.of("message", "Đã đăng xuất khỏi tất cả thiết bị."));
    }

    @GetMapping("/me")
    public ResponseEntity<AuthResponse> me(@AuthenticationPrincipal User user) {
        return ResponseEntity.ok(authService.toAuthResponse(null, requireUser(user)));
    }

    @PostMapping("/change-password")
    public ResponseEntity<AuthResponse> changePassword(
            @AuthenticationPrincipal User user,
            @Valid @RequestBody ChangePasswordRequest request,
            HttpServletResponse httpResponse) {

        AuthSession session = authService.changePassword(requireUser(user), request);
        refreshCookieManager.addRefreshCookie(httpResponse, session.refreshToken());
        return ResponseEntity.ok(session.response());
    }

    @PutMapping("/profile")
    public ResponseEntity<AuthResponse> updateProfile(
            @AuthenticationPrincipal User user,
            @Valid @RequestBody UpdateProfileRequest request) {

        User updated = authService.updateProfile(requireUser(user), request);
        return ResponseEntity.ok(authService.toAuthResponse(null, updated));
    }

    @PostMapping(value = "/avatar", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<AuthResponse> uploadAvatar(
            @AuthenticationPrincipal User user,
            @RequestParam("file") MultipartFile file) {

        User updated = authService.uploadAvatar(requireUser(user), file);
        return ResponseEntity.ok(authService.toAuthResponse(null, updated));
    }

    @PostMapping(value = "/default-resume", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<Map<String, Object>> uploadDefaultResume(
            @AuthenticationPrincipal User user,
            @RequestParam("file") MultipartFile file) {

        Resume savedResume = authService.uploadAndSetDefaultResume(requireUser(user), file);
        return ResponseEntity.ok(Map.of(
                "success", true,
                "defaultResumeId", savedResume.getId().toString(),
                "resume", savedResume
        ));
    }

    private User requireUser(User user) {
        if (user == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Authentication required");
        }
        return user;
    }
}
