package fit.iuh.modules.admin.interviews.service;

import fit.iuh.common.mail.EmailService;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

@Service
public class HrReviewAccess {
    private final JdbcTemplate db;
    private final EmailService mail;
    private final SecureRandom random = new SecureRandom();
    private final SecretKeySpec key;

    HrReviewAccess(JdbcTemplate db, EmailService mail, @Value("${app.jwt.secret}") String secret) {
        this.db = db;
        this.mail = mail;
        this.key = new SecretKeySpec(secret.getBytes(StandardCharsets.UTF_8), "HmacSHA256");
    }

    private String sign(String value) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(key);
            return Base64.getUrlEncoder().withoutPadding().encodeToString(
                    mac.doFinal(("hr-review-v1:" + value).getBytes(StandardCharsets.UTF_8)));
        } catch (GeneralSecurityException ex) {
            throw new IllegalStateException(ex);
        }
    }

    private static boolean equal(String a, String b) {
        return a != null && b != null && MessageDigest.isEqual(
                a.getBytes(StandardCharsets.UTF_8), b.getBytes(StandardCharsets.UTF_8));
    }

    String invite(UUID id, UUID nonce) { return sign("invite:" + id + ":" + nonce); }

    private record Grant(UUID nonce, String email, String otp, String session, boolean canSend) {}

    private Grant grant(UUID id) {
        var grants = db.query("""
                SELECT nonce, email, sent_at IS NULL OR sent_at < now()-interval '60 seconds',
                    CASE WHEN sent_at > now()-interval '5 minutes' AND attempts < 5 THEN otp_hash END,
                    CASE WHEN expires_at > now() THEN session_hash END
                FROM ai_audit_batches b JOIN ai_audit_access_tokens t ON t.batch_id=b.id
                WHERE b.id=? AND published_at IS NOT NULL AND NOT revoked AND cancelled_at IS NULL
                  AND completed_at IS NULL AND deadline >= (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
                FOR UPDATE OF b,t
                """, (rs,n) -> new Grant(rs.getObject(1,UUID.class),rs.getString(2),
                rs.getString(4),rs.getString(5),rs.getBoolean(3)), id);
        if (grants.isEmpty()) throw denied();
        return grants.getFirst();
    }

    private static ResponseStatusException denied() {
        return new ResponseStatusException(HttpStatus.FORBIDDEN, "Liên kết hoặc phiên truy cập không còn hiệu lực.");
    }

    private Grant checkLink(UUID id, String link) {
        Grant g = grant(id);
        if (!equal(invite(id, g.nonce()), link)) throw denied();
        return g;
    }

    @Transactional
    public void send(UUID id, String link) {
        var g = checkLink(id, link);
        if (!g.canSend()) throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS, "Vui lòng chờ 60 giây để gửi lại mã.");
        String otp = String.format(Locale.ROOT, "%06d", random.nextInt(1_000_000));
        db.update("UPDATE ai_audit_access_tokens SET sent_at=now(), attempts=0, otp_hash=? WHERE batch_id=?",
                sign(id + ":" + otp), id);
        try {
            mail.sendAuditOtp(g.email(), otp);
        } catch (RuntimeException ex) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Chưa gửi được mã. Vui lòng liên hệ quản trị viên.");
        }
    }

    // Failed attempts must commit, even when the caller gets a validation error.
    @Transactional(noRollbackFor = ResponseStatusException.class)
    public String verify(UUID id, String link, String otp) {
        var g = checkLink(id, link);
        if (g.otp() == null || !equal(g.otp(), sign(id + ":" + otp))) {
            db.update("UPDATE ai_audit_access_tokens SET attempts=least(attempts+1,5) WHERE batch_id=?", id);
            throw HrSheetReader.invalid("Mã sai hoặc đã hết hiệu lực. Kiểm tra email hoặc yêu cầu mã mới.");
        }
        String token = sign("session:" + UUID.randomUUID());
        db.update("""
                UPDATE ai_audit_access_tokens SET otp_hash=NULL, session_hash=?, expires_at=now()+interval '45 minutes'
                WHERE batch_id=?
                """,sign(token),id);
        return token;
    }

    void requireSession(UUID id, String token) {
        if (token == null || !equal(grant(id).session(), sign(token))) throw denied();
    }
}
