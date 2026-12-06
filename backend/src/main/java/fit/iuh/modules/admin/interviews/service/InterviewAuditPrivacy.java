package fit.iuh.modules.admin.interviews.service;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.HexFormat;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Pattern;

final class InterviewAuditPrivacy {
    private static final int HASH_BYTES = 4;
    private static final String HMAC_ALGORITHM = "HmacSHA256";
    private static final String DEFAULT_SALT = "smile-interview-offline-audit-v2";
    private static final Set<String> PROTECTED_COMMON_TOKENS = Set.of(
            "minh", "admin", "user", "test", "java", "python", "react", "node", "sql", "api", "dev", "qa"
    );
    private static final Pattern EMAIL = Pattern.compile(
            "(?<![\\p{L}\\p{N}._%+'-])[\\p{L}\\p{N}._%+'-]++@[\\p{L}\\p{N}.-]+\\.[\\p{L}]{2,63}");
    private static final Pattern PHONE = Pattern.compile(
            "(?<![\\p{L}\\p{N}_-])(?:"
                    + "\\+\\d{1,3}[ .()-]{0,3}\\d{2,4}(?:[ .()-]{0,3}\\d{2,4}){2,3}"
                    + "|(?:\\+?84|0)(?:3|5|7|8|9)(?:[ .()-]{0,2}\\d){8}"
                    + "|(?:\\(\\d{2,4}\\)[ .-]?)\\d{3,4}[ .-]?\\d{3,4}"
                    + ")(?![\\p{L}\\p{N}_-])");

    private final boolean anonymize;
    private final byte[] hmacKey;
    private final Pattern namePattern;

    InterviewAuditPrivacy(boolean anonymize, String candidateName) {
        this(anonymize, candidateName, DEFAULT_SALT);
    }

    InterviewAuditPrivacy(boolean anonymize, String candidateName, String secret) {
        this.anonymize = anonymize;
        String effectiveSecret = secret == null || secret.isBlank() ? DEFAULT_SALT : secret;
        this.hmacKey = effectiveSecret.getBytes(StandardCharsets.UTF_8);
        this.namePattern = buildNamePattern(anonymize, candidateName);
    }

    private static Pattern buildNamePattern(boolean anonymize, String candidateName) {
        if (!anonymize || candidateName == null) return null;
        String trimmed = candidateName.strip();
        if (trimmed.isEmpty()) return null;
        String lower = trimmed.toLowerCase(Locale.ROOT);
        boolean multiWord = trimmed.contains(" ");
        if (!multiWord && (trimmed.length() < 4 || PROTECTED_COMMON_TOKENS.contains(lower))) {
            return null;
        }
        return Pattern.compile("(?iu)(?<![\\p{L}\\p{N}])" + Pattern.quote(trimmed) + "(?![\\p{L}\\p{N}])");
    }

    String candidateRef(UUID userId, String candidateName) {
        if (!anonymize) return candidateName;
        if (userId == null) return "USR-unknown";
        try {
            Mac mac = Mac.getInstance(HMAC_ALGORITHM);
            mac.init(new SecretKeySpec(hmacKey, HMAC_ALGORITHM));
            byte[] digest = mac.doFinal(userId.toString().getBytes(StandardCharsets.UTF_8));
            return "USR-" + HexFormat.of().formatHex(digest, 0, HASH_BYTES);
        } catch (GeneralSecurityException ex) {
            throw new IllegalStateException("HMAC-SHA256 unavailable", ex);
        }
    }

    /** Redacts emails, phones, and candidate name (used for candidate-authored text and CV). */
    String redactCandidate(String value) {
        if (!anonymize || value == null) return value;
        String contacts = redactContacts(value);
        return namePattern == null ? contacts : namePattern.matcher(contacts).replaceAll("[REDACTED_NAME]");
    }

    /** Redacts emails and phones only (safe for JD, AI questions, rubric criteria, and system text). */
    String redactNeutral(String value) {
        if (!anonymize || value == null) return value;
        return redactContacts(value);
    }

    String redact(String value) {
        return redactCandidate(value);
    }

    static String redactContacts(String value) {
        if (value == null) return null;
        String emails = EMAIL.matcher(value).replaceAll("[REDACTED_EMAIL]");
        return PHONE.matcher(emails).replaceAll("[REDACTED_PHONE]");
    }
}
