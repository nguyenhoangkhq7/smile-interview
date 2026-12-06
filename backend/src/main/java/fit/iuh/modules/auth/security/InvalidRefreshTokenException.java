package fit.iuh.modules.auth.security;

/**
 * Thrown when a refresh token is missing, expired, revoked, or reused.
 */
public class InvalidRefreshTokenException extends RuntimeException {

    public InvalidRefreshTokenException(String message) {
        super(message);
    }
}
