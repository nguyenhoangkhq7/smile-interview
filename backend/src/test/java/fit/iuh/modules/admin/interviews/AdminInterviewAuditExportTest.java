package fit.iuh.modules.admin.interviews;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.modules.admin.aipolicy.service.AiPolicySources;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.JwtService;
import jakarta.servlet.Filter;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;
import software.amazon.awssdk.services.s3.S3Client;

import javax.xml.parsers.DocumentBuilderFactory;
import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.matchesPattern;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
class AdminInterviewAuditExportTest {
    private static final String EXPORT = "/api/v1/admin/interview-sessions/export-audit";
    private static final String PREVIEW = "/api/v1/admin/interview-sessions/export-audit/preview";
    private static final String LOG = "/api/v1/admin/audit-logs";
    private static final String NAME = "Nguyễn Offline Audit";
    private static final String EMAIL = "candidate@example.test";
    private static final String PHONE = "+84 (912) 345-678";
    private static final String TECH_TIMESTAMP = "1700000000000";

    @Autowired WebApplicationContext context;
    @Autowired JdbcTemplate db;
    @Autowired UserRepository users;
    @Autowired JwtService tokens;
    @Autowired ObjectMapper json;
    @MockitoBean AiPolicySources ai;
    @MockitoBean S3Client s3;

    @MockitoBean fit.iuh.common.mail.EmailService mail;
    private MockMvc mvc;
    private UUID candidate;
    private UUID actor;
    private UUID profile;
    private UUID draftProfile;
    private String admin;
    private String search;
    private int attempt;

    @BeforeEach
    void setUp() {
        mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        candidate = account("USER");
        actor = account("ADMIN");
        admin = authorization(actor);
        search = "audit-" + actor;
        profile = profileWithDocuments("ACTIVE", "Backend " + search);
        draftProfile = null;
    }

    @AfterEach
    void cleanFixtures() {
        db.update("DELETE FROM admin_audit_log WHERE actor_id = ?", actor);
        db.update("DELETE FROM interview_sessions WHERE standalone_user_id = ? OR application_profile_id IN (?, ?)",
                candidate, profile, draftProfile);
        if (draftProfile != null) {
            db.update("DELETE FROM application_profiles WHERE id = ?", draftProfile);
        }
        db.update("DELETE FROM application_profiles WHERE id = ?", profile);
        db.update("DELETE FROM users WHERE id IN (?,?)", candidate, actor);
    }

    @Test
    void restrictsAccessAndExportsAdaptiveSnapshotTurnsWithSmartPrivacyAndExcelSafeToggle() throws Exception {
        storeBlueprint(profile);
        UUID id = storedRichSession(new Scenario("COMPLETED", "TEXT", "PRACTICE", "PLAN_COMPLETE", "2026-11-07T17:00:00Z"), profile);

        mvc.perform(get(EXPORT).param("id", id.toString())).andExpect(status().isUnauthorized());
        mvc.perform(get(PREVIEW).param("id", id.toString())).andExpect(status().isUnauthorized());
        mvc.perform(get(EXPORT).param("id", id.toString()).header("Authorization", authorization(candidate)))
                .andExpect(status().isForbidden());
        mvc.perform(get(PREVIEW).param("id", id.toString()).header("Authorization", authorization(candidate)))
                .andExpect(status().isForbidden());

        // Default excludePendingTurns=true -> 2 answered turns, pending turn excluded
        String excelCsv = csv(get(EXPORT).param("id", id.toString()).param("dataset", "TURNS"));
        assertThat(csvRecords(excelCsv)).hasSize(3); // header + 2 answered turns
        assertThat(excelCsv)
                .containsPattern("USR-[a-f0-9]{8}")
                .contains("admin_status", "weighted_readiness_percent", "rubric_criteria_json", "evidences_json",
                        "ASK_EASIER", "CODING", "PRACTICE", "python", "2,3", "NO_EVIDENCE",
                        "behavioral_competency", "Mâu thuẫn nhóm", "Nêu rõ rollback",
                        "\"'=SUM(1,2)\"", "[REDACTED_EMAIL]", "[REDACTED_PHONE]", "[REDACTED_NAME]",
                        TECH_TIMESTAMP, "Minh hỏi tiếp")
                .doesNotContain("Đạt: Nêu rõ rollback", "• Nhận biết rollback", NAME, EMAIL, PHONE, "turn-pending");

        // excelSafe=false -> does NOT prepend single quote to =SUM or @Transactional
        String rawCsv = csv(get(EXPORT).param("id", id.toString()).param("dataset", "TURNS")
                .param("excelSafe", "false").param("excludePendingTurns", "false"));
        assertThat(csvRecords(rawCsv)).hasSize(4); // header + 2 answered + 1 pending
        assertThat(rawCsv).contains("\"=SUM(1,2)\"", "\"turn-pending\"", "\"true\"")
                .doesNotContain("\"'=SUM(1,2)\"");

        verifyAudit(id, "TURNS", 1, 2);
        verifyNoInteractions(ai, s3);
    }

    @Test
    void exportsHrWorkbookAsXlsxAndZipWithUnclippedDocumentsAndDropdowns() throws Exception {
        storeRichAnalysis(profile);
        storeBlueprint(profile);
        UUID id = storedRichSession(new Scenario("COMPLETED", "TEXT", "ASSESSMENT", "PLAN_COMPLETE", "2026-11-08T03:00:00Z"), profile);

        // 1. Standalone .xlsx (includeDocuments=false)
        byte[] xlsxBytes = mvc.perform(get(EXPORT)
                        .param("id", id.toString())
                        .param("dataset", "HR_WORKBOOK")
                        .param("includeDocuments", "false")
                        .header("Authorization", admin))
                .andExpect(status().isOk())
                .andExpect(content().contentType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
                .andExpect(header().string("Content-Disposition", matchesPattern("attachment; filename=\"hr-audit-\\d{8}\\.xlsx\"")))
                .andReturn().getResponse().getContentAsByteArray();

        Map<String, String> xlsxEntries = unzipText(xlsxBytes);
        assertValidXmlEntries(xlsxEntries);
        assertThat(xlsxEntries.keySet()).contains(
                "[Content_Types].xml", "_rels/.rels", "xl/workbook.xml", "xl/_rels/workbook.xml.rels", "xl/styles.xml",
                "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml", "xl/worksheets/sheet3.xml",
                "xl/worksheets/sheet4.xml", "xl/worksheets/sheet5.xml");
        assertThat(xlsxEntries.get("xl/workbook.xml"))
                .contains("Hướng dẫn &amp; Tiến độ", "Tổng quan hồ sơ &amp; phiên", "Kiểm định CV-JD",
                        "Điều kiện ứng tuyển", "Kiểm định Phỏng vấn", "fullCalcOnLoad=\"1\"");
        assertThat(xlsxEntries.get("xl/worksheets/sheet1.xml"))
                .contains("COUNTA('Tổng quan hồ sơ &amp; phiên'!Q2:Q2)", "COUNTA('Kiểm định CV-JD'!N2:N2)",
                        "Mức 3 – Làm việc độc lập", "Theo phiên phỏng vấn")
                .doesNotContain("Phạm vi: SESSIONS");
        assertThat(xlsxEntries.get("xl/worksheets/sheet2.xml"))
                .contains("PV-01", "HS-01", "xSplit=\"2\"", "ySplit=\"1\"",
                        "Rất sát thực tế,Khá sát,Lệch nhẹ,Đánh giá sai lệch rõ,Chưa đủ dữ liệu")
                .doesNotContain(NAME, EMAIL, PHONE);
        assertThat(xlsxEntries.get("xl/worksheets/sheet3.xml"))
                .contains("HS-01", "Java", "Liên quan một phần (tương đồng 78%)", "✓ Đã thể hiện", "△ Hạn chế",
                        "xSplit=\"2\"", "dataValidations", "Đúng,Thiếu ý,Bịa trích dẫn")
                .doesNotContain("sim 78%", NAME, EMAIL, PHONE);
        assertThat(xlsxEntries.get("xl/worksheets/sheet4.xml"))
                .contains("Học vấn / Bằng cấp", "Đạt / Có bằng chứng CV", "Đồng ý,Không đồng ý,Cần xem lại");
        assertThat(xlsxEntries.get("xl/worksheets/sheet5.xml"))
                .contains("PV-01", "xSplit=\"3\"", "Kỹ năng hành vi (STAR)", "Thử lại sau gợi ý",
                        "Hạ độ khó chẩn đoán", "• Đạt: Nêu rõ rollback", "Đạt 2/3 test",
                        "Giảm độ khó, giữ độ sâu", "Đích L2 · D4", "Mức L2 · D3",
                        "ht=", "5 - Rất tốt,4 - Tốt,3 - Trung bình,2 - Kém,1 - Rất kém")
                .doesNotContain("behavioral_competency", "[criterion-a]", "Luyện tập: RETRY", NAME, EMAIL, PHONE);

        // 2. HR ZIP package with full unclipped CV & JD documents (includeDocuments=true)
        byte[] zipBytes = mvc.perform(get(EXPORT)
                        .param("id", id.toString())
                        .param("dataset", "HR_WORKBOOK")
                        .param("includeDocuments", "true")
                        .header("Authorization", admin))
                .andExpect(status().isOk())
                .andExpect(content().contentType("application/zip"))
                .andExpect(header().string("Content-Disposition", matchesPattern("attachment; filename=\"hr-audit-package-\\d{8}\\.zip\"")))
                .andReturn().getResponse().getContentAsByteArray();

        Map<String, byte[]> zipEntries = unzipBytes(zipBytes);
        assertThat(zipEntries.keySet()).anyMatch(k -> k.matches("hr-audit-\\d{8}\\.xlsx"));
        assertThat(zipEntries).containsKeys("documents/HS-01_CV.txt", "documents/HS-01_JD.txt");
        String cvDoc = new String(zipEntries.get("documents/HS-01_CV.txt"), StandardCharsets.UTF_8);
        assertThat(cvDoc).contains("RAW_CV_MARKER", "AFTER_EXCERPT", "[REDACTED_NAME]", "[REDACTED_EMAIL]", "[REDACTED_PHONE]")
                .doesNotContain(NAME, EMAIL, PHONE);
        verifyNoInteractions(ai, s3);
    }

    @Test
    void exportsProfileScopedAnalysisTechnicalBundleAndJsonlWithoutDuplicates() throws Exception {
        storeRichAnalysis(profile);
        storeBlueprint(profile);
        // Two sessions on the same ACTIVE profile (should NEVER duplicate the profile in ANALYSIS / Bundle!)
        storedRichSession(new Scenario("COMPLETED", "TEXT", "ASSESSMENT", "PLAN_COMPLETE", "2026-11-08T03:00:00Z"), profile);
        storedRichSession(new Scenario("COMPLETED", "VOICE", "PRACTICE", "PLAN_COMPLETE", "2026-11-08T04:00:00Z"), profile);
        // Plus one DRAFT profile with analysis and 0 sessions!
        draftProfile = profileWithDocuments("DRAFT", "Draft " + search);
        storeRichAnalysis(draftProfile);

        // 1. Standalone ANALYSIS CSV defaults to scope=PROFILES: includes DRAFT, zero duplication for ACTIVE
        String analysisCsv = csv(get(EXPORT).param("dataset", "ANALYSIS").param("search", search));
        assertThat(csvRecords(analysisCsv)).hasSize(3); // header + 1 skill on ACTIVE + 1 skill on DRAFT
        assertThat(analysisCsv)
                .contains("tasks_json", "GNN", "2.5", "0.78", "0.72", "0.375", "0.6", "VERIFIED",
                        "NEEDS_VERIFICATION", "Đã xây dựng REST API bằng Kotlin")
                .doesNotContain("✓ Đã thể hiện", "△ Hạn chế");

        // 2. TECHNICAL_BUNDLE ZIP with scope=PROFILES + includeDocuments=true
        byte[] zipBytes = mvc.perform(get(EXPORT)
                        .param("dataset", "TECHNICAL_BUNDLE")
                        .param("scope", "PROFILES")
                        .param("search", search)
                        .param("includeDocuments", "true")
                        .param("excelSafe", "false")
                        .header("Authorization", admin))
                .andExpect(status().isOk())
                .andExpect(content().contentType("application/zip"))
                .andReturn().getResponse().getContentAsByteArray();

        Map<String, String> files = unzipText(zipBytes);
        assertThat(files.keySet()).contains(
                "manifest.json",
                "01_profiles_documents.csv",
                "02_analysis_skills.csv",
                "03_analysis_tasks.csv",
                "04_analysis_eligibility.csv",
                "05_sessions_summary.csv",
                "06_rubric_criteria.csv",
                "07_interview_turns.csv",
                "08_turn_evidences.csv",
                "documents/HS-01_CV.txt",
                "documents/HS-02_CV.txt");

        JsonNode manifest = json.readTree(files.get("manifest.json"));
        assertThat(manifest.at("/counts/profiles").asInt()).isEqualTo(2);
        assertThat(manifest.at("/counts/sessions").asInt()).isEqualTo(2);
        assertThat(manifest.has("filters")).isTrue();
        assertThat(manifest.at("/schema_guide/08_turn_evidences.csv/primary_key").isArray()).isTrue();
        assertThat(files.get("manifest.json")).doesNotContain("interviewModel", "fastModel");
        assertThat(csvRecords(files.get("01_profiles_documents.csv"))).hasSize(3); // 2 unique profiles!
        assertThat(files.get("03_analysis_tasks.csv")).contains("NEEDS_VERIFICATION", "Kiểm tra giao dịch");
        assertThat(files.get("04_analysis_eligibility.csv")).contains("ELIGIBILITY", "SOURCE_CHECK");
        assertThat(files.get("06_rubric_criteria.csv")).contains("objective_strengths_json", "Hiểu cơ bản", "Nêu rõ rollback", "behavioral_competency");
        assertThat(files.get("07_interview_turns.csv")).contains("ASK_EASIER", "hidden_case_timeout").doesNotContain("\"'=SUM");
        assertThat(files.get("08_turn_evidences.csv")).contains("skill_id", "criterion_description", "Nêu rõ rollback", "NO_EVIDENCE", "DIAGNOSTIC", "false");

        // 3. TECHNICAL_JSONL: strict snake_case NDJSON with zero duplicated CV/JD in skills[] and zero HR fields
        String jsonl = mvc.perform(get(EXPORT)
                        .param("dataset", "TECHNICAL_JSONL")
                        .param("scope", "PROFILES")
                        .param("search", search)
                        .param("includeDocuments", "true")
                        .header("Authorization", admin))
                .andExpect(status().isOk())
                .andExpect(content().contentType("application/x-ndjson;charset=UTF-8"))
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);

        var lines = jsonl.lines().toList();
        assertThat(lines).hasSize(3); // 2 sessions + 1 DRAFT profile without sessions
        JsonNode firstRecord = json.readTree(lines.getFirst());
        assertThat(firstRecord.path("schema_version").asText()).isEqualTo("2.0");
        assertThat(firstRecord.at("/profile/cv_text").asText()).contains("AFTER_EXCERPT");
        assertThat(firstRecord.at("/skills/0/jd_skill_id").asText()).isEqualTo("java");
        assertThat(firstRecord.at("/skills/0/tasks/0/cv_review_status").asText()).isEqualTo("NEEDS_VERIFICATION");
        assertThat(firstRecord.at("/skills/0").has("cv_text")).isFalse();
        assertThat(firstRecord.at("/turns/0/coding_checks/language").asText()).isEqualTo("python");
        assertThat(firstRecord.at("/turns/0/question_difficulty").isNull()).isTrue();
        var diagnostic = firstRecord.at("/turns/1");
        assertThat(diagnostic.path("objective_target_difficulty").asInt()).isEqualTo(4);
        assertThat(diagnostic.path("question_difficulty").asInt()).isEqualTo(3);
        assertThat(diagnostic.path("evidence_role").asText()).isEqualTo("DIAGNOSTIC");
        assertThat(diagnostic.path("variant_id").asText()).isEqualTo("given");
        assertThat(diagnostic.path("requires_review").asBoolean(true)).isFalse();
        assertThat(files.get("07_interview_turns.csv")).contains("objective_target_difficulty", "question_difficulty", "SIMPLIFY");
        assertThat(files.get("08_turn_evidences.csv")).contains("question_difficulty", "variant_id", "given");
        assertThat(jsonl).doesNotContain("jobTasksSummaryForHr", "rubricAnchorsForHr", "cvText", "profileId");
    }

    @Test
    void filtersByPurposeRawStatusCodingAndAppliesLimitAfterTurnFilter() throws Exception {
        storeRichAnalysis(profile);
        storeBlueprint(profile);
        UUID practiceSession = storedRichSession(new Scenario("COMPLETED", "TEXT", "PRACTICE", "PLAN_COMPLETE", "2026-11-08T05:00:00Z"), profile);
        UUID stoppedEarly = storedRichSession(new Scenario("STOPPED_EARLY", "VOICE", "ASSESSMENT", "ADMIN_STOP", "2026-11-08T06:00:00Z"), profile);
        // Newer NOT_STARTED session with 0 turns must NOT crowd out limit=1!
        UUID notStarted = UUID.randomUUID();
        db.update("""
                INSERT INTO interview_sessions(id,standalone_user_id,application_profile_id,attempt_number,role_title,
                    status,interaction_mode,session_purpose,created_at)
                VALUES (?,NULL,?,?,?,'NOT_STARTED','TEXT','PRACTICE',?)
                """, notStarted, profile, ++attempt, search, OffsetDateTime.parse("2026-11-08T09:00:00Z"));

        // Filter purpose=PRACTICE + hasCodingOnly + limit=1 -> must return practiceSession (not crowded out by notStarted!)
        String csvOut = csv(get(EXPORT)
                .param("dataset", "TURNS")
                .param("search", search)
                .param("purpose", "PRACTICE")
                .param("hasCodingOnly", "true")
                .param("limit", "1"));
        assertThat(csvOut).contains(practiceSession.toString()).doesNotContain(stoppedEarly.toString(), notStarted.toString());

        // Preview endpoint reflects exact counts
        mvc.perform(get(PREVIEW)
                        .param("dataset", "HR_WORKBOOK")
                        .param("search", search)
                        .param("rawStatus", "STOPPED_EARLY")
                        .header("Authorization", admin))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.sessionCount").value(1))
                .andExpect(jsonPath("$.profileCount").value(1))
                .andExpect(jsonPath("$.turnCount").value(2))
                .andExpect(jsonPath("$.skillCount").value(1));
    }

    @Test
    void rejectsInvalidParametersAndUnknownSessionsWithoutAuditLog() throws Exception {
        mvc.perform(get(EXPORT).param("limit", "999").header("Authorization", admin)).andExpect(status().isBadRequest());
        mvc.perform(get(EXPORT).param("dataset", "INVALID").header("Authorization", admin)).andExpect(status().isBadRequest());
        mvc.perform(get(EXPORT).param("from", "2026-11-09").param("to", "2026-11-08").header("Authorization", admin))
                .andExpect(status().isBadRequest());
        mvc.perform(get(EXPORT).param("rawStatus", "BOGUS").header("Authorization", admin))
                .andExpect(status().isBadRequest());
        mvc.perform(get(EXPORT).param("id", UUID.randomUUID().toString()).header("Authorization", admin))
                .andExpect(status().isNotFound());
        mvc.perform(get(PREVIEW).param("id", UUID.randomUUID().toString()).header("Authorization", admin))
                .andExpect(status().isNotFound());
        mvc.perform(get(LOG).param("actorId", actor.toString()).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(0));
    }

    @Test
    void frozenHrReviewRequiresOtpValidatesWorkbookAndClosesAfterFinalSubmission() throws Exception {
        storeRichAnalysis(profile);
        storeBlueprint(profile);
        UUID session = storedRichSession(new Scenario("COMPLETED","TEXT","ASSESSMENT","PLAN_COMPLETE","2026-11-08T03:00:00Z"),profile);
        String api = "/api/v1/admin/hr-batches";
        mvc.perform(get(api).header("Authorization",authorization(candidate))).andExpect(status().isForbidden());
        String create = """
                {"title":"Java Backend","reviewer":"HR","email":"hr@example.test","deadline":"2099-01-01",
                 "notes":"","scope":"BOTH","filters":{"dataset":"HR_WORKBOOK","id":"%s","includeDocuments":true}}
                """.formatted(session);
        var response = mvc.perform(post(api+"/preview").header("Authorization",admin).contentType("application/json").content(create))
                .andExpect(status().isOk()).andReturn().getResponse();
        UUID id = UUID.fromString(json.readTree(response.getContentAsByteArray()).get("id").asText());
        String path = api+"/"+id;
        String portal = "/api/v1/hr-review/"+id;
        try {
            for (String action : List.of("publish","revoke","renew")) {
                mvc.perform(post(path+"/manage").header("Authorization",admin).contentType("application/json")
                        .content("{\"action\":\""+action+"\"}")).andExpect(status().isOk());
            }
            var link = mvc.perform(post(path+"/manage").header("Authorization",admin).contentType("application/json")
                    .content("{\"action\":\"link\"}")).andExpect(status().isOk()).andReturn().getResponse();
            String invite = json.readTree(link.getContentAsByteArray()).get("key").asText();
            mvc.perform(get(portal).header("X-HR-Key",invite)).andExpect(status().isForbidden());
            mvc.perform(post(portal+"/otp").contentType("application/json").content(json.writeValueAsString(Map.of("link",invite))))
                    .andExpect(status().isOk());
            var code = org.mockito.ArgumentCaptor.forClass(String.class);
            org.mockito.Mockito.verify(mail).sendAuditOtp(org.mockito.Mockito.eq("hr@example.test"),code.capture());
            String challenge = json.writeValueAsString(Map.of("link",invite,"code",code.getValue()));
            var verify = mvc.perform(post(portal+"/verify").contentType("application/json").content(challenge))
                    .andExpect(status().isOk()).andReturn().getResponse();
            String key = json.readTree(verify.getContentAsByteArray()).get("key").asText();
            mvc.perform(post(portal+"/verify").contentType("application/json").content(challenge)).andExpect(status().isBadRequest());
            mvc.perform(get(portal).header("X-HR-Key",key)).andExpect(status().isOk()).andExpect(jsonPath("$.email").doesNotExist());
            var original = mvc.perform(get(portal+"/download").header("X-HR-Key",key)).andExpect(status().isOk())
                    .andReturn().getResponse().getContentAsByteArray();
            assertThat(mvc.perform(get(path+"/download").header("Authorization",admin)).andReturn().getResponse()
                    .getContentAsByteArray()).isEqualTo(original);
            var entries = unzipText(original);
            assertValidXmlEntries(entries);
            assertThat(entries.get("xl/worksheets/sheet5.xml")).contains("sheetProtection","conditionalFormatting","D2:D3");
            mvc.perform(multipart(portal+"/submit").file(excel(original)).header("X-HR-Key",key)
                    .param("mode","final").param("revision","0")).andExpect(status().isBadRequest());
            entries.computeIfPresent("xl/worksheets/sheet2.xml",(k,v)->v.replace(
                    "E2\" s=\"4\" t=\"inlineStr\"><is><t xml:space=\"preserve\">",
                    "E2\" s=\"4\" t=\"inlineStr\"><is><t xml:space=\"preserve\">Khá sát"));
            mvc.perform(multipart(path+"/submit").file(excel(zip(entries))).header("Authorization",admin)
                    .param("mode","draft").param("revision","0")).andExpect(status().isOk()).andExpect(jsonPath("$.reviewed").value(1));
            byte[] draft = mvc.perform(get(portal+"/download").param("filled","true").header("X-HR-Key",key))
                    .andExpect(status().isOk()).andReturn().getResponse().getContentAsByteArray();
            mvc.perform(multipart(portal+"/submit").file(excel(draft)).header("X-HR-Key",key)
                    .param("mode","preview").param("revision","1")).andExpect(status().isOk()).andExpect(jsonPath("$.reviewed").value(1));
            var answers = List.of(Map.of("E","Khá sát"),Map.of("D","Đúng","E","Hợp lý"),Map.of("D","Đồng ý"),
                    Map.of("D","4 - Tốt","E","Hợp lý","F","Đồng ý","G","Không có lỗi"));
            for (int i=0;i<answers.size();i++) {
                String name="xl/worksheets/sheet"+(i+2)+".xml";
                String sheet=entries.get(name);
                for (var a:answers.get(i).entrySet()) sheet=sheet.replaceAll(
                        "(<c r=\""+a.getKey()+"[0-9]+\" s=\"4\"[^>]*><is><t[^>]*>)</t>", "$1"+a.getValue()+"</t>");
                entries.put(name,sheet);
            }
            byte[] done=zip(entries);
            entries.computeIfPresent("xl/worksheets/sheet2.xml",(k,v)->v.replace(session.toString(),UUID.randomUUID().toString()));
            mvc.perform(multipart(portal+"/submit").file(excel(zip(entries))).header("X-HR-Key",key)
                    .param("mode","preview").param("revision","1")).andExpect(status().isBadRequest());
            for (String mode : List.of("preview","final")) {
                mvc.perform(multipart(portal+"/submit").file(excel(done)).header("X-HR-Key",key)
                        .param("mode",mode).param("revision","1")).andExpect(status().isOk()).andExpect(jsonPath("$.missing").isEmpty());
            }
            mvc.perform(get(portal).header("X-HR-Key",key)).andExpect(status().isForbidden());
            mvc.perform(get(api+"/report").param("id",id.toString()).header("Authorization",admin))
                    .andExpect(status().isOk()).andExpect(jsonPath("$[0].rows[0].answers[0]").value("Khá sát"));
        } finally {
            db.update("DELETE FROM ai_audit_batches WHERE id=?",id);
            db.update("DELETE FROM admin_audit_log WHERE target_code=?","#INT-"+id);
        }
    }

    private static org.springframework.mock.web.MockMultipartFile excel(byte[] content) {
        return new org.springframework.mock.web.MockMultipartFile("file","test.xlsx","application/octet-stream",content);
    }

    private static byte[] zip(Map<String,String> entries) throws Exception {
        var buffer = new java.io.ByteArrayOutputStream();
        try (var zip = new java.util.zip.ZipOutputStream(buffer)) {
            for (var item : entries.entrySet()) {
                zip.putNextEntry(new ZipEntry(item.getKey()));
                zip.write(item.getValue().getBytes(StandardCharsets.UTF_8));
                zip.closeEntry();
            }
        }
        return buffer.toByteArray();
    }

    private void verifyAudit(UUID session, String dataset, int sessionCount, int rowCount) throws Exception {
        String events = mvc.perform(get(LOG).param("action", "EXPORT_AI_AUDIT_CSV").param("actorId", actor.toString())
                        .header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(2))
                .andReturn().getResponse().getContentAsString();
        var rows = json.readTree(events).path("rows");
        String firstEventId = rows.get(1).path("id").asText(); // earliest of the two exports
        mvc.perform(get(LOG + "/" + firstEventId).header("Authorization", admin))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.details.dataset").value(dataset))
                .andExpect(jsonPath("$.details.sessionId").value(session.toString()))
                .andExpect(jsonPath("$.details.sessionCount").value(sessionCount))
                .andExpect(jsonPath("$.details.rowCount").value(rowCount));
    }

    private String csv(MockHttpServletRequestBuilder request) throws Exception {
        return mvc.perform(request.header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(request().asyncNotStarted())
                .andExpect(content().contentType("text/csv;charset=UTF-8"))
                .andExpect(header().string("Cache-Control", "no-store"))
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
    }

    private static Map<String, byte[]> unzipBytes(byte[] bytes) throws Exception {
        var result = new LinkedHashMap<String, byte[]>();
        try (var zis = new ZipInputStream(new ByteArrayInputStream(bytes), StandardCharsets.UTF_8)) {
            for (ZipEntry entry; (entry = zis.getNextEntry()) != null; ) {
                result.put(entry.getName(), zis.readAllBytes());
            }
        }
        return result;
    }

    private static Map<String, String> unzipText(byte[] bytes) throws Exception {
        var raw = unzipBytes(bytes);
        var result = new LinkedHashMap<String, String>();
        raw.forEach((k, v) -> result.put(k, new String(v, StandardCharsets.UTF_8)));
        return result;
    }

    private static List<String> csvRecords(String csv) {
        var records = new ArrayList<String>();
        var current = new StringBuilder();
        boolean inQuotes = false;
        for (int i = 0; i < csv.length(); i++) {
            char c = csv.charAt(i);
            if (c == '"') {
                if (inQuotes && i + 1 < csv.length() && csv.charAt(i + 1) == '"') {
                    current.append("\"\"");
                    i++;
                } else {
                    inQuotes = !inQuotes;
                    current.append(c);
                }
            } else if (!inQuotes && (c == '\r' || c == '\n')) {
                if (c == '\r' && i + 1 < csv.length() && csv.charAt(i + 1) == '\n') i++;
                if (!current.isEmpty()) {
                    records.add(current.toString());
                    current.setLength(0);
                }
            } else {
                current.append(c);
            }
        }
        if (!current.isEmpty()) records.add(current.toString());
        return records;
    }

    private static void assertValidXmlEntries(Map<String, String> entries) throws Exception {
        var factory = DocumentBuilderFactory.newInstance();
        factory.setNamespaceAware(true);
        var builder = factory.newDocumentBuilder();
        for (var entry : entries.entrySet()) {
            builder.parse(new ByteArrayInputStream(entry.getValue().getBytes(StandardCharsets.UTF_8)));
        }
    }

    private UUID profileWithDocuments(String status, String roleTitle) {
        UUID cv = UUID.randomUUID(), jd = UUID.randomUUID(), id = UUID.randomUUID();
        db.update("INSERT INTO resumes(id,user_id,file_name,raw_text) VALUES (?,?,?,?)", cv, candidate, "cv.pdf",
                "RAW_CV_MARKER " + NAME + " " + EMAIL + " " + PHONE + " " + "a".repeat(4200) + " AFTER_EXCERPT");
        db.update("INSERT INTO job_descriptions(id,user_id,title,raw_text) VALUES (?,?,?,?)",
                jd, candidate, "JD", "RAW_JD_MARKER " + PHONE + " " + "b".repeat(4200) + " JD_END");
        db.update("""
                INSERT INTO application_profiles(id,status,title,company,role_title,resume_id,jd_id,
                    analysis_matching_score,analysis_degraded,analysis_scoring_method,
                    analysis_scoring_weight_total,analysis_scoring_weighted_coverage,
                    analysis_runtime_revision,analysis_eligibility_state,analysis_analyzed_at)
                VALUES (?,?,'Offline audit','Smile Corp',?,?,?,0.7200,true,'GNN',1.0,0.65,7,'partial',now())
                """, id, status, roleTitle, cv, jd);
        return id;
    }

    private void storeBlueprint(UUID profileId) {
        db.query("SELECT store_profile_blueprint_if_absent(?, CAST(? AS jsonb))", rs -> {}, profileId, """
                {"objectives":[{"objective_id":"objective-a","requirement_id":"req-a","skill_id":"java",
                "claim":"Giải thích giao dịch","requirement_kind":"REQUIRED","target_depth":3,"depth_basis":"INFERRED",
                "estimated_seconds":60,"rubric_fingerprint":"fixture","criteria":[{"criterion_id":"criterion-a",
                "description":"Nhận biết rollback","essential":true,"below_target":"Sai cơ chế",
                "at_target":"Nêu rõ rollback","above_target":"Phân tích isolation levels"}]}]}
                """);
    }

    private void storeRichAnalysis(UUID profileId) {
        UUID cvSkill = UUID.randomUUID(), jdSkill = UUID.randomUUID(), task = UUID.randomUUID(), cond = UUID.randomUUID();
        db.update("""
                INSERT INTO profile_cv_skills(id,application_profile_id,skill_code,skill_name,skill_type,sort_order)
                VALUES (?,?,'kotlin','Kotlin','explicit',0)
                """, cvSkill, profileId);
        db.update("""
                INSERT INTO profile_skills(id,application_profile_id,skill_code,skill_name,matched_cv_skill_id,
                    semantic_alignment,required_proficiency,priority,importance_weight,context_job,jd_task_coverage,
                    estimated_proficiency,semantic_similarity,transfer_score,gap_magnitude,coverage_score,sort_order)
                VALUES (?,?,'java','Java',?,'PARTIAL',3,0.45,0.8,'@ ngữ cảnh','VERIFIED',
                    2.5,0.78,0.72,0.375,0.6,0)
                """, jdSkill, profileId, cvSkill);
        db.update("""
                INSERT INTO profile_skill_tasks(id,profile_skill_id,task_code,requirement_kind,required_level,
                    level_basis,cv_review_status,sort_order)
                VALUES (?,?,'task-a','REQUIRED',3,'INFERRED','NEEDS_VERIFICATION',0)
                """, task, jdSkill);
        db.update("""
                INSERT INTO profile_skill_task_cv_findings(id,skill_task_id,finding_kind,statement,cv_quote,sort_order)
                VALUES (?,?,'DEMONSTRATED','Đã xây dựng REST API bằng Kotlin','Dự án Kotlin REST API',0),
                       (?,?,'LIMITATION','Chưa nêu kinh nghiệm transaction phân tán','Dự án Kotlin REST API',1)
                """, UUID.randomUUID(), task, UUID.randomUUID(), task);
        db.update("""
                INSERT INTO profile_eligibility_conditions(id,application_profile_id,condition_code,condition_type,
                    priority,jd_quote,status,reason,sort_order)
                VALUES (?,?,'ELIG-1','education','required','Tốt nghiệp CNTT','met','CV ghi Cử nhân CNTT',0)
                """, cond, profileId);
        db.update("""
                INSERT INTO profile_source_checks(application_profile_id,position,topic,jd_quote,cv_quote,status)
                VALUES (?,0,'Xử lý bất đồng bộ','Async I/O','Chưa rõ','NEEDS_VERIFICATION')
                """, profileId);
        db.update("""
                INSERT INTO profile_evidence_texts(id,cv_skill_id,profile_skill_id,skill_task_id,eligibility_condition_id,kind,content,sort_order)
                VALUES (?, ?, NULL, NULL, NULL,'CV_SKILL',?,0),
                       (?, NULL, ?, NULL, NULL,'SKILL_JD',?,0),
                       (?, NULL, NULL, ?, NULL,'TASK_EVIDENCE','Kiểm tra giao dịch',0),
                       (?, NULL, NULL, ?, NULL,'TASK_VERIFY','Hỏi về @Transactional propagation',0),
                       (?, NULL, NULL, NULL, ?,'ELIGIBILITY_CV','Cử nhân CNTT',0)
                """,
                UUID.randomUUID(), cvSkill, EMAIL,
                UUID.randomUUID(), jdSkill, PHONE,
                UUID.randomUUID(), task,
                UUID.randomUUID(), task,
                UUID.randomUUID(), cond);
    }

    private UUID storedRichSession(Scenario scenario, UUID profileId) {
        UUID id = UUID.randomUUID();
        OffsetDateTime created = OffsetDateTime.parse(scenario.createdAt());
        db.update("""
                INSERT INTO interview_sessions(id,standalone_user_id,application_profile_id,attempt_number,role_title,
                    status,interaction_mode,session_purpose,focused_question_mode,
                    termination_reason,created_at,started_at,ended_at,weighted_readiness_percent)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,75)
                """, id, profileId == null ? candidate : null, profileId, profileId == null ? null : ++attempt, search,
                scenario.status(), scenario.mode(), scenario.purpose(), "CODING", scenario.reason(),
                created, created.plusSeconds(10), created.plusSeconds(610));

        // Insert projected 3NF turns so fast indexed selection & preview work identically to production
        db.update("""
                INSERT INTO interview_turns(id,session_id,external_turn_id,turn_index,objective_code,question_mode,
                    question_depth,action,question_text,answer_text,submitted_code,feedback_text,is_pending)
                VALUES (?,?,'turn-a',1,'objective-a','CODING',2,'ASK_EASIER','=SUM(1,2)','+ answer','def solve(): pass','Phản hồi',false),
                       (?,?,'turn-b',2,'obj-behav','BEHAVIORAL',2,'INITIAL','Kể về xung đột nhóm','Tôi đã trao đổi lại',NULL,'Ổn',false),
                       (?,?,'turn-pending',3,'objective-a','CODING',3,'FOLLOW_UP','Câu hỏi đang mở',NULL,NULL,NULL,true)
                """, UUID.randomUUID(), id, UUID.randomUUID(), id, UUID.randomUUID(), id);

        String snapshot = """
                {"schema_version":2,"session_id":"%s","state_version":3,"is_finished":true,
                 "termination_reason":"%s",
                 "policy":{"core_importance":0.7,"min_failure_contexts":2,"allow_extension_probes":true,"fallback_depth":2},
                 "skills":[{"jd_skill_id":"java","jd_skill_name":"Java Backend"}],
                 "objectives":{
                   "objective-a":{
                     "objective":{"objective_id":"objective-a","skill_id":"java","claim":"Giải thích giao dịch",
                       "requirement_kind":"REQUIRED","target_depth":3,"extension_depth":4,
                       "criteria":[{"criterion_id":"criterion-a","description":"Nhận biết rollback","essential":true,
                         "below_target":"Sai cơ chế","at_target":"Nêu rõ rollback","above_target":"Phân tích isolation"}]},
                     "lifecycle":"CLOSED","assessment":"DEMONSTRATED_BELOW_TARGET","stop_reason":"SUFFICIENT_EVIDENCE",
                     "probe_reason":"Hạ độ khó kiểm tra nền tảng","hinted_criteria":["criterion-a"],
                     "evidence_history":[
                       {"turn_id":"turn-a","criterion_id":"criterion-a","question_depth":2,"observation":"CONTRADICTS",
                        "performance":"BELOW","independent":false,"is_extension":false,"explicit_inability":false,
                        "evidence_scope":"tx-rollback","response_excerpt":"@ %s","rationale":"Minh hỏi tiếp vì sai ca biên"}
                     ]},
                   "obj-behav":{
                     "objective":{"objective_id":"obj-behav","skill_id":"behavioral_competency","claim":"Mâu thuẫn nhóm",
                       "requirement_kind":"REQUIRED","target_depth":2,"target_difficulty":4,
                       "criteria":[{"criterion_id":"crit-b","description":"Giải quyết bất đồng","essential":true,
                         "below_target":"Né tránh","at_target":"Trình bày STAR rõ hành động","above_target":"Đo lường kết quả"}]},
                     "lifecycle":"CLOSED","assessment":"INSUFFICIENT_EVIDENCE",
                     "evidence_history":[
                       {"turn_id":"turn-b","criterion_id":"crit-b","question_depth":2,"observation":"NO_EVIDENCE",
                        "question_difficulty":3,"evidence_role":"DIAGNOSTIC","variant_id":"given",
                        "performance":"UNDETERMINED","independent":true,"is_extension":false,"explicit_inability":false,
                        "evidence_scope":"team-conflict","response_excerpt":"","rationale":"Chưa nêu kết quả cụ thể"}
                     ]}
                 },
                 "turns":[
                   {"turn_id":"turn-a","objective_id":"objective-a","skill_id":"java","mode":"CODING","action":"ASK_EASIER",
                    "question_depth":2,"practice_step":"RETRY",
                    "question":{"text":"=SUM(1,2)","criterion_ids":["criterion-a"],"evidence_scope":"tx-rollback","requires_code":true},
                    "clarifications":[{"kind":"HINT","question":"Cho gợi ý","answer":"Xem lại rollback khi RuntimeException"}],
                    "answer":"+ liên hệ %s %s timestamp=%s","submitted_code":"def solve(): return %s","transcript":"Giải thích",
                    "coding_checks":{"language":"python","passed":2,"total":3,"compile_error":"","hidden_failed_summaries":["hidden_case_timeout"]},
                    "judgment":{"feedback":"- Phản hồi","explicit_inability":false,"observations":[{"criterion_id":"criterion-a",
                      "observation":"CONTRADICTS","performance":"BELOW","response_excerpt":"@ %s","rationale":"Sai ca biên"}]}},
                   {"turn_id":"turn-b","objective_id":"obj-behav","skill_id":"behavioral_competency","mode":"BEHAVIORAL","action":"SIMPLIFY",
                    "question_depth":2,"question_difficulty":3,"evidence_role":"DIAGNOSTIC","variant_id":"given",
                    "question":{"text":"Kể về xung đột nhóm","criterion_ids":["crit-b"],"evidence_scope":"team-conflict","requires_code":false},
                    "clarifications":[],"answer":"Tôi đã trao đổi lại",
                    "judgment":{"feedback":"Cần nêu thêm kết quả","explicit_inability":false,"observations":[{"criterion_id":"crit-b",
                      "observation":"NO_EVIDENCE","performance":"UNDETERMINED","response_excerpt":"","rationale":"Chưa nêu kết quả cụ thể"}]}}
                 ],
                 "pending_turn":{"turn_id":"turn-pending","objective_id":"objective-a","skill_id":"java","mode":"CODING","action":"FOLLOW_UP",
                    "question_depth":3,"question":{"text":"Câu hỏi đang mở","criterion_ids":["criterion-a"]}},
                 "conversation":{"phase":"FINISHED","opening_text":"Chào mừng bạn","introduction":"Xin chào tôi là %s"},
                 "coaching":{"overall_summary":"Cần củng cố transaction và STAR."}
                }
                """.formatted(id, scenario.reason(), NAME, EMAIL, PHONE, TECH_TIMESTAMP, TECH_TIMESTAMP, NAME, NAME);

        String publicJson = """
                {"turns":[
                   {"turn_id":"turn-a","objective_id":"objective-a","mode":"CODING","question":"=SUM(1,2)","answer":"+ liên hệ %s %s","feedback":"- Phản hồi"},
                   {"turn_id":"turn-b","objective_id":"obj-behav","mode":"BEHAVIORAL","question":"Kể về xung đột nhóm","answer":"Tôi đã trao đổi lại","feedback":"Cần nêu thêm kết quả"}
                 ],
                 "pending_turn":{"turn_id":"turn-pending","objective_id":"objective-a","mode":"CODING","question":"Câu hỏi đang mở"},
                 "is_finished":true,
                 "report":{"termination_reason":"%s","objectives":[
                   {"objective_id":"objective-a","skill_id":"java","is_core":true,"importance_weight":0.8,
                    "assessment":"DEMONSTRATED_BELOW_TARGET","strengths":["Hiểu cơ bản"],"weaknesses":["Sai ca biên"],"evidence":[]}
                 ]}}
                """.formatted(EMAIL, PHONE, scenario.reason());

        db.query("SELECT store_interview_payloads(?, CAST(? AS jsonb), CAST(? AS jsonb))", rs -> {}, id, snapshot, publicJson);
        db.query("SELECT store_interview_configuration(CAST(? AS jsonb), ?)", rs -> {},
                "{\"interaction_mode\":\"" + scenario.mode() + "\",\"session_purpose\":\"" + scenario.purpose()
                        + "\",\"max_questions\":8,\"duration_seconds\":1200,\"max_questions_per_objective\":3,\"focused_question_mode\":\"CODING\"}", id);
        return id;
    }

    private UUID account(String role) {
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO users(id,username,email,password_hash,role) VALUES (?,?,?,?,?)",
                id, "USER".equals(role) ? NAME : "Offline audit admin", id + "@example.test", "unused", role);
        return id;
    }

    private String authorization(UUID id) {
        return "Bearer " + tokens.generateToken(users.findById(id).orElseThrow());
    }

    private record Scenario(String status, String mode, String purpose, String reason, String createdAt) {}
}
