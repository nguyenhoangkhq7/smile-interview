package fit.iuh.modules.admin.interviews.service;

import fit.iuh.modules.admin.interviews.repository.AdminInterviewRepository.AuditSession;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.regex.Pattern;

final class InterviewAuditPrivacy {
    private static final int HASH_BYTES = 4;
    private static final Pattern EMAIL = Pattern.compile(
            "(?<![\\p{L}\\p{N}._%+'-])[\\p{L}\\p{N}._%+'-]++@[\\p{L}\\p{N}.-]+\\.[\\p{L}]{2,63}");
    private static final Pattern PHONE = Pattern.compile(
            "(?<![\\p{L}\\p{N}_-])(?:\\+|\\()?\\d(?:[ .()\\t-]{0,3}\\d){8,14}(?![\\p{L}\\p{N}_-])");
    private final boolean anonymize;
    private final Pattern name;

    InterviewAuditPrivacy(boolean anonymize, String candidateName) {
        this.anonymize = anonymize;
        name = anonymize && candidateName != null && !candidateName.isBlank()
                ? Pattern.compile("(?iu)(?<![\\p{L}\\p{N}])" + Pattern.quote(candidateName.strip())
                        + "(?![\\p{L}\\p{N}])")
                : null;
    }

    String candidateRef(AuditSession session) {
        if (!anonymize) return session.candidateName();
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                    .digest(session.userId().toString().getBytes(StandardCharsets.UTF_8));
            return "USR-" + HexFormat.of().formatHex(digest, 0, HASH_BYTES);
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }

    String redact(String value) {
        if (!anonymize || value == null) return value;
        String contacts = redactContacts(value);
        return name == null ? contacts : name.matcher(contacts).replaceAll("[REDACTED_NAME]");
    }

    static String redactContacts(String value) {
        String emails = EMAIL.matcher(value).replaceAll("[REDACTED_EMAIL]");
        return PHONE.matcher(emails).replaceAll("[REDACTED_PHONE]");
    }
}
