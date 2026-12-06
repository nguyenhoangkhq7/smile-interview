package fit.iuh.modules.admin.interviews;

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

import java.nio.charset.StandardCharsets;
import java.time.OffsetDateTime;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.matchesPattern;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
class AdminInterviewAuditExportTest {
    private static final String EXPORT = "/api/v1/admin/interview-sessions/export-audit";
    private static final String LOG = "/api/v1/admin/audit-logs";
    private static final String NAME = "Nguyễn Offline Audit";
    private static final String EMAIL = "candidate@example.test";
    private static final String PHONE = "+84 (912) 345-678";
    private static final String PRIVATE = "PRIVATE_SNAPSHOT_MARKER";
    private static final String TURNS_HEADER = "\uFEFFsession_id,profile_id,candidate_ref,role_title,session_status,"
            + "termination_reason,interaction_mode,created_at,analysis_runtime_revision,analysis_degraded,matching_score,"
            + "readiness_percent,user_rating,config_max_questions,config_focused_mode,turn_index,turn_id,skill_id,"
            + "objective_id,objective_claim,objective_target_depth,objective_criteria,question_mode,question,answer,"
            + "turn_feedback,evidence_performances,evidence_excerpts,evidence_rationales,objective_assessment,"
            + "objective_strengths,objective_weaknesses,audit_question_score,audit_eval_score,audit_issue_tag,audit_note";
    private static final String ANALYSIS_HEADER = "\uFEFFsession_id,profile_id,candidate_ref,role_title,created_at,"
            + "analysis_runtime_revision,analysis_degraded,matching_score,eligibility_state,jd_skill_id,jd_skill_name,"
            + "semantic_alignment,matched_cv_skill,required_proficiency,priority,importance_weight,context_job,"
            + "cv_evidence_spans,jd_evidence_spans,job_tasks_summary";
    private static final String ANALYSIS_AUDIT = ",audit_extraction_ok,audit_alignment_ok,audit_hallucination,audit_note";

    @Autowired WebApplicationContext context;
    @Autowired JdbcTemplate db;
    @Autowired UserRepository users;
    @Autowired JwtService tokens;
    @Autowired ObjectMapper json;
    @MockitoBean AiPolicySources ai;
    @MockitoBean S3Client s3;

    private MockMvc mvc;
    private UUID candidate;
    private UUID actor;
    private UUID profile;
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
        profile = profileWithDocuments();
    }

    @AfterEach
    void cleanFixtures() {
        db.update("DELETE FROM admin_audit_log WHERE actor_id = ?", actor);
        db.update("DELETE FROM interview_sessions WHERE standalone_user_id = ? OR application_profile_id = ?", candidate, profile);
        db.update("DELETE FROM application_profiles WHERE id = ?", profile);
        db.update("DELETE FROM users WHERE id IN (?,?)", candidate, actor);
    }

    @Test
    void restrictsExportsToAdminsAndStreamsOneAuditedTurnWithMaskedPii() throws Exception {
        storeBlueprint();
        UUID id = storedSession(new Scenario("COMPLETED", "TEXT", 3, "PLAN_COMPLETE", "2026-11-07T17:00:00Z"), profile);
        mvc.perform(get(EXPORT).param("id", id.toString())).andExpect(status().isUnauthorized());
        mvc.perform(get(EXPORT).param("id", id.toString()).header("Authorization", authorization(candidate)))
                .andExpect(status().isForbidden());

        String csv = csv(get(EXPORT).param("id", id.toString()));
        assertThat(csv.lines().toList()).hasSize(2).first().isEqualTo(TURNS_HEADER);
        assertThat(csv).containsPattern("USR-[a-f0-9]{8}").contains(id.toString(), profile.toString(),
                "2026-11-08T00:00:00+07:00", "7,\"true\",0.4200,65,3,8,\"DEBUGGING\",1",
                "\"turn-a\",\"java\",\"objective-a\",\"Giải thích giao dịch\",3,\"criterion-a: Nhận biết rollback\"",
                "\"'=SUM(1,2)\"", "\"'+ liên hệ [REDACTED_EMAIL] [REDACTED_PHONE]\"", "\"'- Phản hồi\"",
                "\"AT_TARGET\",\"'@ [REDACTED_NAME]\",\"Gọi [REDACTED_PHONE]\"",
                "\"DEMONSTRATED_AT_TARGET\",\"Mô tả rollback\",\"Thiếu ví dụ\"")
                .doesNotContain(NAME, EMAIL, PHONE, PRIVATE, "RAW_CV_MARKER", "RAW_JD_MARKER");
        verifyAudit(id);
        verifyNoInteractions(ai, s3);
    }

    @Test
    void exportsNormalizedSkillsWithOptionalRedactedDocumentExcerpts() throws Exception {
        storeSkills();
        UUID id = storedSession(new Scenario("COMPLETED", "TEXT", 3, "PLAN_COMPLETE", "2026-11-07T17:00:00Z"), profile);
        String standard = csv(analysis(id));
        assertThat(standard.lines().toList()).hasSize(2).first().isEqualTo(ANALYSIS_HEADER + ANALYSIS_AUDIT);
        assertThat(standard).contains("\"partial\",\"java\",\"Java\",\"PARTIAL\",\"Kotlin\",3.0,2.0,0.8",
                "\"'@ ngữ cảnh\"", "[REDACTED_EMAIL]", "[REDACTED_PHONE]", "REQUIRED [3.0] Kiểm tra giao dịch")
                .doesNotContain(NAME, EMAIL, PHONE, PRIVATE, "RAW_CV_MARKER", "RAW_JD_MARKER");

        String excerpts = csv(analysis(id).param("includeDocuments", "true"));
        assertThat(excerpts.lines().toList()).hasSize(2).first()
                .isEqualTo(ANALYSIS_HEADER + ",cv_text_excerpt,jd_text_excerpt" + ANALYSIS_AUDIT);
        assertThat(excerpts).contains("RAW_CV_MARKER [REDACTED_NAME] [REDACTED_EMAIL] [REDACTED_PHONE]",
                        "RAW_JD_MARKER [REDACTED_PHONE]")
                .doesNotContain(NAME, EMAIL, PHONE, "a".repeat(4001), "AFTER_EXCERPT", PRIVATE);

        String unmasked = csv(analysis(id).param("anonymize", "false"));
        assertThat(unmasked).contains(NAME, EMAIL, PHONE).doesNotContain(PRIVATE, "RAW_CV_MARKER", "RAW_JD_MARKER");
        verifyNoInteractions(ai, s3);
    }

    @Test
    void filtersBatchesByStatusModeRatingAnalysisTerminationAndVietnamCalendarDay() throws Exception {
        UUID target = storedSession(new Scenario("STOPPED_EARLY", "VOICE", 2, "ADMIN_STOP", "2026-11-07T17:00:00Z"), profile);
        UUID text = storedSession(new Scenario("STOPPED_EARLY", "TEXT", 2, "ADMIN_STOP", "2026-11-08T02:00:00Z"), profile);
        UUID complete = storedSession(new Scenario("COMPLETED", "VOICE", 3, "PLAN_COMPLETE", "2026-11-08T03:00:00Z"), profile);
        UUID rating = storedSession(new Scenario("CANCELLED", "VOICE", 4, "ADMIN_STOP", "2026-11-08T04:00:00Z"), profile);
        UUID old = storedSession(new Scenario("STOPPED_EARLY", "VOICE", 1, "ADMIN_STOP", "2026-11-07T16:59:59Z"), profile);
        UUID next = storedSession(new Scenario("STOPPED_EARLY", "VOICE", 1, "ADMIN_STOP", "2026-11-08T17:00:00Z"), profile);
        UUID noAnalysis = storedSession(new Scenario("STOPPED_EARLY", "VOICE", 1, "ADMIN_STOP", "2026-11-08T05:00:00Z"), null);
        UUID otherStatus = storedSession(new Scenario("COMPLETED", "VOICE", 1, "ADMIN_STOP", "2026-11-08T06:00:00Z"), profile);
        db.update("UPDATE interview_sessions SET termination_reason = NULL WHERE id = ?", complete);
        var batch = get(EXPORT).param("search", search).param("status", "ANOMALY").param("mode", "VOICE")
                .param("from", "2026-11-08").param("to", "2026-11-08")
                .param("degradedOnly", "true").param("nonCompleteOnly", "true").param("maxRating", "3");
        assertThat(csv(batch)).contains(target.toString()).doesNotContain(text.toString(), complete.toString(),
                rating.toString(), old.toString(), next.toString(), noAnalysis.toString(), otherStatus.toString());
        assertThat(csv(get(EXPORT).param("search", search).param("nonCompleteOnly", "true"))).doesNotContain(complete.toString());
        assertThat(csv(get(EXPORT).param("search", "#" + target))).contains(target.toString()).doesNotContain(next.toString());
        assertThat(csv(get(EXPORT).param("id", complete.toString()).param("search", "unrelated").param("status", "ANOMALY")))
                .contains(complete.toString()).doesNotContain(target.toString());
    }

    @Test
    void rejectsInvalidParametersAndUnknownSessions() throws Exception {
        mvc.perform(get(EXPORT).param("limit", "999").header("Authorization", admin)).andExpect(status().isBadRequest());
        mvc.perform(get(EXPORT).param("dataset", "INVALID").header("Authorization", admin)).andExpect(status().isBadRequest());
        mvc.perform(get(EXPORT).param("from", "2026-11-09").param("to", "2026-11-08").header("Authorization", admin))
                .andExpect(status().isBadRequest());
        mvc.perform(get(EXPORT).param("id", UUID.randomUUID().toString()).header("Authorization", admin))
                .andExpect(status().isNotFound());
        mvc.perform(get(LOG).param("actorId", actor.toString()).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(0));
    }

    private void verifyAudit(UUID session) throws Exception {
        String events = mvc.perform(get(LOG).param("action", "EXPORT_AI_AUDIT_CSV").param("actorId", actor.toString())
                        .header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(1))
                .andExpect(jsonPath("$.rows[0].targetType").value("INTERVIEW"))
                .andReturn().getResponse().getContentAsString();
        var eventId = json.readTree(events).at("/rows/0/id").asText();
        mvc.perform(get(LOG + "/" + eventId).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.details.dataset").value("TURNS"))
                .andExpect(jsonPath("$.details.sessionId").value(session.toString()))
                .andExpect(jsonPath("$.details.sessionCount").value(1))
                .andExpect(jsonPath("$.details.rowCount").value(1))
                .andExpect(jsonPath("$.details.anonymize").value(true))
                .andExpect(jsonPath("$.details.includeDocuments").value(false));
    }

    private MockHttpServletRequestBuilder analysis(UUID id) {
        return get(EXPORT).param("id", id.toString()).param("dataset", "ANALYSIS");
    }

    private String csv(MockHttpServletRequestBuilder request) throws Exception {
        return mvc.perform(request.header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(request().asyncNotStarted())
                .andExpect(content().contentType("text/csv;charset=UTF-8"))
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(header().string("Content-Disposition", matchesPattern(
                        "attachment; filename=\"ai-audit-(turns|analysis)-\\d{8}\\.csv\"")))
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
    }

    private UUID profileWithDocuments() {
        UUID cv = UUID.randomUUID(), jd = UUID.randomUUID(), id = UUID.randomUUID();
        db.update("INSERT INTO resumes(id,user_id,file_name,raw_text) VALUES (?,?,?,?)", cv, candidate, "cv.pdf",
                "RAW_CV_MARKER " + NAME + " " + EMAIL + " " + PHONE + " " + "a".repeat(4100) + "AFTER_EXCERPT");
        db.update("INSERT INTO job_descriptions(id,user_id,title,raw_text) VALUES (?,?,?,?)",
                jd, candidate, "JD", "RAW_JD_MARKER " + PHONE);
        db.update("""
                INSERT INTO application_profiles(id,title,role_title,resume_id,jd_id,analysis_matching_score,
                    analysis_degraded,analysis_runtime_revision,analysis_eligibility_state,analysis_analyzed_at)
                VALUES (?, 'Offline audit', 'Backend', ?, ?, 0.42, true, 7, 'partial', now())
                """, id, cv, jd);
        return id;
    }

    private void storeBlueprint() {
        db.query("SELECT store_profile_blueprint_if_absent(?, CAST(? AS jsonb))", rs -> {}, profile, """
                {"objectives":[{"objective_id":"objective-a","requirement_id":"req-a","skill_id":"java",
                "claim":"Giải thích giao dịch","requirement_kind":"REQUIRED","target_depth":3,"depth_basis":"INFERRED",
                "estimated_seconds":60,"rubric_fingerprint":"fixture","criteria":[{"criterion_id":"criterion-a",
                "description":"Nhận biết rollback","essential":true,"below_target":"Sai","at_target":"Đúng",
                "above_target":"Có ví dụ"}]}]}
                """);
    }

    private void storeSkills() {
        UUID cvSkill = UUID.randomUUID(), jdSkill = UUID.randomUUID(), task = UUID.randomUUID();
        db.update("""
                INSERT INTO profile_cv_skills(id,application_profile_id,skill_code,skill_name,skill_type,sort_order)
                VALUES (?,?,'kotlin','Kotlin','explicit',0)
                """, cvSkill, profile);
        db.update("""
                INSERT INTO profile_skills(id,application_profile_id,skill_code,skill_name,matched_cv_skill_id,
                    semantic_alignment,required_proficiency,priority,importance_weight,context_job,sort_order)
                VALUES (?,?,'java','Java',?,'PARTIAL',3,2,0.8,'@ ngữ cảnh',0)
                """, jdSkill, profile, cvSkill);
        db.update("""
                INSERT INTO profile_skill_tasks(id,profile_skill_id,task_code,requirement_kind,required_level,level_basis,sort_order)
                VALUES (?,?,'task-a','REQUIRED',3,'INFERRED',0)
                """, task, jdSkill);
        storeSpans(new SkillEvidence(cvSkill, jdSkill, task));
    }

    private void storeSpans(SkillEvidence skills) {
        db.update("""
                INSERT INTO profile_evidence_texts(id,cv_skill_id,profile_skill_id,skill_task_id,kind,content,sort_order)
                VALUES (?, ?, NULL, NULL,'CV_SKILL',?,0), (?, NULL, ?, NULL,'SKILL_JD',?,0),
                       (?, NULL, NULL, ?,'TASK_EVIDENCE','Kiểm tra giao dịch',0)
                """, UUID.randomUUID(), skills.cv(), EMAIL, UUID.randomUUID(), skills.jd(), PHONE,
                UUID.randomUUID(), skills.task());
    }

    private UUID storedSession(Scenario scenario, UUID profileId) {
        UUID id = UUID.randomUUID();
        db.update("""
                INSERT INTO interview_sessions(id,standalone_user_id,application_profile_id,attempt_number,role_title,
                    status,interaction_mode,user_rating,termination_reason,created_at,ended_at,weighted_readiness_percent)
                VALUES (?,?,?,?,?,?,?,?,?,?,now(),65)
                """, id, profileId == null ? candidate : null, profileId, profileId == null ? null : ++attempt, search,
                scenario.status(), scenario.mode(), scenario.rating(), scenario.reason(), OffsetDateTime.parse(scenario.createdAt()));
        storePublicPayload(id, scenario);
        return id;
    }

    private void storePublicPayload(UUID id, Scenario scenario) {
        String state = """
                {"turns":[{"turn_id":"turn-a","objective_id":"objective-a","mode":"DEBUGGING",
                    "question":"=SUM(1,2)","answer":"+ liên hệ %s %s","feedback":"- Phản hồi"}],
                 "pending_turn":{"turn_id":"turn-a"},"is_finished":true,
                 "report":{"termination_reason":"%s","objectives":[{"objective_id":"objective-a",
                    "skill_id":"java","assessment":"DEMONSTRATED_AT_TARGET",
                    "strengths":["Mô tả rollback"],"weaknesses":["Thiếu ví dụ"],"evidence":[{"turn_id":"turn-a",
                    "response_excerpt":"@ %s","performance":"AT_TARGET","rationale":"Gọi %s"}]}]}}
                """.formatted(EMAIL, PHONE, scenario.reason(), NAME, PHONE);
        db.query("SELECT store_interview_payloads(?, CAST(? AS jsonb), CAST(? AS jsonb))", rs -> {},
                id, "{\"secret\":\"" + PRIVATE + "\"}", state);
        db.query("SELECT store_interview_configuration(CAST(? AS jsonb), ?)", rs -> {},
                "{\"interaction_mode\":\"" + scenario.mode() + "\",\"max_questions\":8,\"focused_question_mode\":\"DEBUGGING\"}", id);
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

    private record Scenario(String status, String mode, int rating, String reason, String createdAt) {}
    private record SkillEvidence(UUID cv, UUID jd, UUID task) {}
}
