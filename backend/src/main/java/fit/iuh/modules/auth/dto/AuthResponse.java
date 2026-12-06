package fit.iuh.modules.auth.dto;

import java.util.UUID;

/**
 * Response returned after registration, login, token refresh, and {@code GET /api/auth/me}.
 * Refresh tokens are delivered exclusively via an HttpOnly cookie and never serialized here.
 *
 * @param accessToken     the signed JWT access token (null for profile-only responses)
 * @param token           compatibility alias equal to {@code accessToken}
 * @param expiresIn       access token lifetime in seconds (null for profile-only responses)
 * @param id              the user's UUID
 * @param username        the user's display name
 * @param email           the user's email address
 * @param role            the user's assigned role (e.g. {@code "USER"}, {@code "ADMIN"})
 * @param phoneNumber     optional phone number
 * @param avatarUrl       optional avatar URL
 * @param defaultResumeId optional ID of the user's default resume
 */
public record AuthResponse(
        String accessToken,
        String token,
        Long expiresIn,
        UUID id,
        String username,
        String email,
        String role,
        String phoneNumber,
        String avatarUrl,
        String defaultResumeId
) {}
