package fit.iuh.modules.admin.interviews.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.modules.admin.audit.model.AuditAction;
import fit.iuh.modules.admin.audit.service.AdminAuditService;
import fit.iuh.modules.admin.interviews.model.InterviewAuditRequest;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.io.IOException;
import java.time.*;
import java.util.*;

import static fit.iuh.modules.admin.interviews.service.HrSheetReader.invalid;
import static org.springframework.http.HttpStatus.*;

@Service
@RequiredArgsConstructor
public class HrBatchService {
    private final JdbcTemplate db;
    private final AdminInterviewAuditExportService exports;
    private final HrReviewAccess access;
    private final AdminAuditService log;
    private final ObjectMapper json;

    public record Create(@NotBlank @Size(max=160) String title, @NotBlank @Size(max=100) String reviewer,
                         @NotBlank @Email @Size(max=254) String email, @NotNull LocalDate deadline,
                         @NotNull @Size(max=1200) String notes, @NotNull @Pattern(regexp="BOTH|INTERVIEW|CV") String scope,
                         @Valid @NotNull InterviewAuditRequest filters) {}
    public record Preview(UUID id, int profiles, int sessions, int skills, int conditions, int turns,
                          int total, List<String> warnings) {}
    public record Caller(UUID admin, String session) {}
    public record Validation(int total, int reviewed, List<String> missing, int revision) {}

    @Scheduled(fixedDelay = 900000)
    public void purgePreviews() {
        db.update("DELETE FROM ai_audit_batches WHERE published_at IS NULL AND created_at < now()-interval '30 minutes'");
    }

    private void checkDate(LocalDate date) {
        if (date == null || date.isBefore(LocalDate.now(InterviewAuditRequest.TIME_ZONE)))
            throw invalid("Hạn nộp phải từ hôm nay trở đi.");
    }

    @Transactional(isolation = Isolation.REPEATABLE_READ)
    public Preview preview(Create c, UUID actor) throws IOException {
        checkDate(c.deadline());
        var f = c.filters();
        if (f.dataset() != InterviewAuditRequest.Dataset.HR_WORKBOOK || !f.includeAuditColumns()
                || !f.excludePendingTurns() || (c.scope().equals("CV") != (f.scope() == InterviewAuditRequest.Scope.PROFILES)))
            throw invalid("Phạm vi dữ liệu không phù hợp với phiếu kiểm định.");
        var bundle = exports.freeze(f, c.scope());
        if (!c.scope().equals("CV") && bundle.turns().isEmpty()) throw invalid("Không có câu trả lời phù hợp. Hãy đổi bộ lọc.");
        if (!c.scope().equals("INTERVIEW") && bundle.skills().isEmpty()) throw invalid("Mẫu chưa có kỹ năng CV–JD. Hãy đổi bộ lọc hoặc chọn riêng phỏng vấn.");
        UUID id = UUID.randomUUID();
        var wb = HrAuditWorkbookExporter.buildWorkbook(bundle, id);
        int total = 0;
        for (int i=1; i<=4; i++) total += wb.sheet(i).rowCount()-1;
        var warnings = new ArrayList<String>();
        if (!f.anonymize()) warnings.add("Tài liệu có thể chứa thông tin định danh ứng viên.");
        if (bundle.sessions().stream().anyMatch(s -> "IN_PROGRESS".equals(s.rawStatus())))
            warnings.add("Có phiên đang diễn ra. Kết quả AI có thể chưa đầy đủ.");
        byte[] workbook = wb.toBytes();
        if (workbook.length > 10_000_000) throw invalid("Mẫu quá lớn. Vui lòng giảm số lượng.");
        new HrSheetReader().read(workbook);
        var p = new Preview(id,bundle.profiles().size(),bundle.sessions().size(),bundle.skills().size(),
                bundle.eligibilities().size(),bundle.turns().size(),total,warnings);
        db.update("""
                INSERT INTO ai_audit_batches (id,owner_id,title,reviewer,email,notes,scope,deadline,
                    profiles,sessions,skills,conditions,turns,total,anonymized,workbook,documents)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, id, actor, c.title().strip(), c.reviewer().strip(), c.email(), c.notes(), c.scope(), c.deadline(),
                p.profiles(), p.sessions(), p.skills(), p.conditions(), p.turns(), total, f.anonymize(), workbook,
                f.includeDocuments() ? HrAuditWorkbookExporter.documents(bundle) : null);
        return p;
    }

    private static final String FIELDS = """
            SELECT id,title,reviewer,notes,scope,deadline,profiles,sessions,skills,conditions,turns,total,
                   anonymized,documents IS NOT NULL AS documents,reviewed,revision,
                   CASE WHEN completed_at IS NOT NULL THEN 'DONE' WHEN cancelled_at IS NOT NULL THEN 'CANCELLED'
                        WHEN deadline < (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date THEN 'EXPIRED'
                        WHEN revision>0 THEN 'DRAFT' WHEN downloaded_at IS NOT NULL THEN 'DOWNLOADED'
                        ELSE 'WAITING' END AS status
            """;
    private static final String FROM = """
            FROM ai_audit_batches b JOIN ai_audit_access_tokens t ON b.id=t.batch_id WHERE published_at IS NOT NULL
            """;

    public List<Map<String,Object>> list() {
        return db.queryForList(FIELDS + ",email,revoked,published_at,completed_at " + FROM + " ORDER BY published_at DESC");
    }

    @Transactional
    public Map<String,Object> info(UUID id, String session) {
        access.requireSession(id,session);
        return db.queryForMap(FIELDS + FROM + " AND id=?",id);
    }

    public String report(UUID id) {
        return db.queryForObject("""
                SELECT coalesce(jsonb_agg(jsonb_build_object('id',batch_id,'rows',reviews)), '[]'::jsonb)::text
                FROM ai_audit_review_rows WHERE is_final AND (CAST(? AS uuid) IS NULL OR batch_id=?)
                """,String.class,id,id);
    }

    @Transactional
    public String manage(UUID id, String action, LocalDate date, UUID actor) {
        if (action.equals("publish")) {
            int changed = db.update("""
                    UPDATE ai_audit_batches SET published_at=now() WHERE id=? AND owner_id=? AND published_at IS NULL
                    AND created_at > now()-interval '30 minutes' AND deadline >= (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
                    """,id,actor);
            if (changed != 1) throw invalid("Bản xem trước hết hạn hoặc đã được tạo.");
            db.update("INSERT INTO ai_audit_access_tokens(batch_id,nonce) VALUES(?,?)",id,UUID.randomUUID());
        } else {
            var b = lock(id);
            if (b.get("completed_at") != null || b.get("cancelled_at") != null) throw invalid("Đợt này đã đóng.");
            switch (action) {
                case "extend" -> {
                    checkDate(date);
                    if (db.update("UPDATE ai_audit_batches SET deadline=? WHERE id=? AND deadline<?",date,id,date)==0)
                        throw invalid("Hạn mới phải sau hạn hiện tại.");
                }
                case "cancel" -> db.update("UPDATE ai_audit_batches SET cancelled_at=now() WHERE id=?",id);
                case "revoke", "renew" -> db.update("""
                        UPDATE ai_audit_access_tokens SET revoked=?,nonce=?,otp_hash=NULL,session_hash=NULL WHERE batch_id=?
                        """,action.equals("revoke"),UUID.randomUUID(),id);
                case "link" -> {
                    checkDate(((java.sql.Date)b.get("deadline")).toLocalDate());
                    var nonces = db.queryForList("SELECT nonce FROM ai_audit_access_tokens WHERE batch_id=? AND NOT revoked", UUID.class,id);
                    if (nonces.isEmpty()) throw invalid("Liên kết đã bị thu hồi.");
                    audit(actor,id,"link");
                    return access.invite(id,nonces.getFirst());
                }
                default -> throw invalid("Thao tác không hợp lệ.");
            }
        }
        audit(actor,id,action);
        return "";
    }

    private Map<String,Object> lock(UUID id) {
        var rows = db.queryForList("""
                SELECT deadline,completed_at,cancelled_at,revision FROM ai_audit_batches
                WHERE id=? AND published_at IS NOT NULL FOR UPDATE
                """,id);
        if (rows.isEmpty()) throw new ResponseStatusException(NOT_FOUND,"Không tìm thấy đợt kiểm định.");
        return rows.getFirst();
    }

    private void audit(UUID actor, UUID id, String action) {
        if (actor != null) log.record(actor, AuditAction.HR_REVIEW, id, "Kiểm định HR · " + action);
        else db.update("""
                INSERT INTO admin_audit_log(actor_name,action,target_code,summary)
                VALUES ('Chuyên gia HR','HR_REVIEW',?,?)
                ""","#INT-"+id,"Kiểm định HR · " + action);
    }

    @Transactional
    public byte[] download(UUID id, Caller caller, boolean documents, boolean filled) throws IOException {
        if (caller.admin()==null) {
            access.requireSession(id,caller.session());
            db.update("UPDATE ai_audit_batches SET downloaded_at=coalesce(downloaded_at,now()) WHERE id=?",id);
        }
        var b = lock(id);
        if (b.get("cancelled_at") != null) throw invalid("Đợt đã hủy.");
        byte[] file = db.queryForObject(documents ? "SELECT documents FROM ai_audit_batches WHERE id=?"
                : "SELECT workbook FROM ai_audit_batches WHERE id=?",byte[].class,id);
        if (file == null) throw invalid("Đợt này không kèm tài liệu.");
        if (filled && !documents && (Integer)b.get("revision") > 0) {
            var rows = db.queryForObject("SELECT reviews::text FROM ai_audit_review_rows WHERE batch_id=? AND revision=?",
                    String.class,id,b.get("revision"));
            file = HrReviews.resume(file,Arrays.asList(json.readValue(rows, HrReviews.Review[].class)));
        }
        audit(caller.admin(),id,documents ? "documents" : "excel");
        return file;
    }

    @Transactional(rollbackFor=IOException.class)
    public Validation submit(UUID id, Caller caller, MultipartFile file, String mode, int revision) throws IOException {
        if (caller.admin()==null) access.requireSession(id, caller.session());
        var b = lock(id);
        if (b.get("completed_at")!=null || b.get("cancelled_at")!=null) throw invalid("Đợt đã đóng.");
        checkDate(((java.sql.Date)b.get("deadline")).toLocalDate());
        if (!b.get("revision").equals(revision)) throw invalid("Đã có bản nộp mới. Vui lòng tải lại trang.");
        if (!Set.of("preview","draft","final").contains(mode) || file.isEmpty() || file.getSize()>15_000_000
                || !Objects.toString(file.getOriginalFilename(),"").toLowerCase(Locale.ROOT).endsWith(".xlsx"))
            throw invalid("Chọn tệp .xlsx tối đa 15 MB.");
        byte[] original = db.queryForObject("SELECT workbook FROM ai_audit_batches WHERE id=?",byte[].class,id);
        var result = HrReviews.validate(original, file.getBytes());
        boolean finish = mode.equals("final");
        if (finish && result.reviewed()!=result.total()) throw invalid("Chưa chấm đủ các ô bắt buộc.");
        if (!mode.equals("preview")) {
            if (!finish && result.rows().stream().allMatch(r -> r.note().isBlank() && r.answers().stream().allMatch(String::isBlank)))
                throw invalid("Chưa có đánh giá nào để lưu nháp.");
            revision++;
            db.update("""
                    INSERT INTO ai_audit_submissions(batch_id, revision, actor_id, is_final)
                    VALUES(?,?,?,?)
                    """,id,revision,caller.admin(),finish);
            Integer saved = db.queryForObject("SELECT store_hr_reviews(?,?,CAST(? AS jsonb))",Integer.class,
                    id,revision,json.writeValueAsString(result.rows()));
            if (!Objects.equals(saved,result.total())) throw new IllegalStateException("Review row count mismatch");
            db.update("""
                    UPDATE ai_audit_batches SET revision=?,reviewed=?,completed_at=CASE WHEN ? THEN now() END WHERE id=?
                    """,revision,result.reviewed(),finish,id);
            audit(caller.admin(),id,mode);
        }
        return new Validation(result.total(),result.reviewed(),result.missing(),revision);
    }
}
