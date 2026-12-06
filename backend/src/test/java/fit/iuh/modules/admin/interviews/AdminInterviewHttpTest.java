package fit.iuh.modules.admin.interviews;

import fit.iuh.modules.admin.aipolicy.service.AiPolicySources;
import fit.iuh.modules.admin.interviews.dto.AdminInterviewDtos.*;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.JwtService;
import jakarta.servlet.Filter;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.context.WebApplicationContext;
import software.amazon.awssdk.core.ResponseInputStream;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.model.GetObjectRequest;
import software.amazon.awssdk.services.s3.model.GetObjectResponse;

import java.io.ByteArrayInputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.containsString;
import static org.hamcrest.Matchers.not;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@Transactional
class AdminInterviewHttpTest {
    private static final String PATH = "/api/v1/admin/interview-sessions";
    @Autowired WebApplicationContext context;
    @Autowired JdbcTemplate db;
    @Autowired UserRepository users;
    @Autowired JwtService tokens;
    @MockitoBean AiPolicySources ai;
    @MockitoBean S3Client s3;

    @Test
    void exposesSavedDocumentsAndMatchingOnlyThroughAdminEndpoints() throws Exception {
        var mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        UUID owner = account("USER");
        UUID id = session(owner, "Document test", "COMPLETED", true);
        String admin = authorization(account("ADMIN"));
        String candidate = authorization(owner);
        UUID cv = UUID.randomUUID(), jd = UUID.randomUUID(), profile = UUID.randomUUID();
        String cvUrl = "https://smile-interview.s3.ap-southeast-1.amazonaws.com/resumes/archive/cv.pdf";
        String jdText = "Nhiệm vụ JD đã lưu.";
        String cvText = "CV đã lưu " + "a".repeat(1800) + " phần cuối.";
        db.update("INSERT INTO resumes(id,user_id,file_name,raw_text,file_url) VALUES (?,?,?,?,?)",
                cv, owner, "Bản CV.pdf", cvText, cvUrl);
        db.update("INSERT INTO job_descriptions(id,user_id,title,raw_text) VALUES (?,?,?,?)", jd, owner, "JD lưu", jdText);
        db.update("""
                INSERT INTO application_profiles(id, title, role_title, resume_id, jd_id, created_at)
                VALUES (?, 'Profile', 'Backend', ?, ?, now())
                """, profile, cv, jd);
        db.update("""
                UPDATE application_profiles SET analysis_matching_score=0.19, analysis_degraded=true,
                    analysis_analyzed_at=now(), analysis_runtime_revision=0 WHERE id=?
                """, profile);
        UUID cvSkillId = UUID.randomUUID();
        UUID skillId = UUID.randomUUID();
        UUID taskId = UUID.randomUUID();
        db.update("""
                INSERT INTO profile_cv_skills(id, application_profile_id, skill_code, skill_name, skill_type, sort_order)
                VALUES (?, ?, 'kotlin', 'Kotlin', 'explicit', 0)
                """, cvSkillId, profile);
        db.update("""
                INSERT INTO profile_evidence_texts(id, cv_skill_id, kind, content, sort_order)
                VALUES (?, ?, 'CV_SKILL', 'Đã dùng Kotlin', 0)
                """, UUID.randomUUID(), cvSkillId);
        db.update("""
                INSERT INTO profile_skills(id, application_profile_id, skill_code, skill_name, matched_cv_skill_id,
                    semantic_alignment, required_proficiency, importance_weight, sort_order)
                VALUES (?, ?, 'java', 'Java', ?, 'PARTIAL', 3, 0.8, 0)
                """, skillId, profile, cvSkillId);
        db.update("""
                INSERT INTO profile_skill_tasks(id, profile_skill_id, task_code, requirement_kind, level_basis, sort_order)
                VALUES (?, ?, '', 'REQUIRED', 'INFERRED', 0)
                """, taskId, skillId);
        db.update("""
                INSERT INTO profile_evidence_texts(id, skill_task_id, kind, content, sort_order)
                VALUES (?, ?, 'TASK_EVIDENCE', ?, 0)
                """, UUID.randomUUID(), taskId, jdText);
        db.update("""
                UPDATE interview_sessions SET application_profile_id=?, attempt_number=1,
                    standalone_user_id=NULL, resume_id=NULL, jd_id=NULL WHERE id=?
                """,
                profile, id);

        for (String endpoint : List.of("/document", "/document-file", "/matching")) {
            mvc.perform(get(PATH + endpoint).param("id", id.toString()).param("kind", "CV")
                    .header("Authorization", candidate)).andExpect(status().isForbidden());
        }
        mvc.perform(get(PATH + "/document").param("id", id.toString()).param("kind", "CV").header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.name").value("Bản CV.pdf")).andExpect(jsonPath("$.originalAvailable").value(true))
                .andExpect(jsonPath("$.text").value(cvText.substring(0, 1600) + "…"));
        mvc.perform(get(PATH + "/document").param("id", id.toString()).param("kind", "CV").param("preview", "false")
                .header("Authorization", admin)).andExpect(status().isOk()).andExpect(jsonPath("$.text").value(cvText));
        mvc.perform(get(PATH + "/document").param("id", id.toString()).param("kind", "JD").header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.text").value(jdText))
                .andExpect(jsonPath("$.originalAvailable").value(false));
        mvc.perform(get(PATH + "/matching").param("id", id.toString()).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.score").value(0.19))
                .andExpect(jsonPath("$.degraded").value(true))
                .andExpect(jsonPath("$.skills[0].alignment").value("PARTIAL"))
                .andExpect(jsonPath("$.skills[0].cvEvidence[0]").value("Đã dùng Kotlin"))
                .andExpect(jsonPath("$.skills[0].tasks[0].evidence[0]").value(jdText))
                .andExpect(content().string(not(containsString("CV đã lưu"))));

        byte[] file = {1, 2, 3};
        when(s3.getObject(any(GetObjectRequest.class))).thenReturn(new ResponseInputStream<>(
                GetObjectResponse.builder().build(), new ByteArrayInputStream(file)));
        mvc.perform(get(PATH + "/document-file").param("id", id.toString()).param("kind", "CV").header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(header().string("Content-Disposition", containsString("attachment")))
                .andExpect(content().bytes(file));
        var request = ArgumentCaptor.forClass(GetObjectRequest.class);
        verify(s3).getObject(request.capture());
        assertThat(request.getValue().key()).isEqualTo("resumes/archive/cv.pdf");
        mvc.perform(get("/api/v1/admin/audit-logs").param("action", "DOWNLOAD_INTERVIEW_DOCUMENT").header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(1));
    }

    @Test
    void downloadsNestedLocalFallbackDocumentAndBlocksPathTraversal() throws Exception {
        var mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        UUID owner = account("USER");
        String admin = authorization(account("ADMIN"));
        UUID sessionId = session(owner, "Local fallback test", "COMPLETED", true);
        UUID cvId = UUID.randomUUID();
        UUID folderId = UUID.randomUUID();
        Path dir = Path.of("uploads", "resumes", owner.toString(), folderId.toString());
        Path file = dir.resolve("my cv.pdf");
        byte[] content = "LOCAL PDF BYTES".getBytes();
        Files.createDirectories(dir);
        Files.write(file, content);
        try {
            String locator = "/uploads/resumes/" + owner + "/" + folderId + "/my%20cv.pdf";
            db.update("INSERT INTO resumes(id,user_id,file_name,raw_text,file_url) VALUES (?,?,?,?,?)",
                    cvId, owner, "my cv.pdf", "Local CV text", locator);
            db.update("UPDATE interview_sessions SET resume_id = ? WHERE id = ?", cvId, sessionId);

            mvc.perform(get(PATH + "/document").param("id", sessionId.toString()).param("kind", "CV")
                            .header("Authorization", admin))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.originalAvailable").value(true));
            mvc.perform(get(PATH + "/document-file").param("id", sessionId.toString()).param("kind", "CV")
                            .header("Authorization", admin))
                    .andExpect(status().isOk())
                    .andExpect(content().bytes(content));

            db.update("UPDATE resumes SET file_url = ? WHERE id = ?",
                    "/uploads/resumes/" + owner + "/../escape.pdf", cvId);
            mvc.perform(get(PATH + "/document").param("id", sessionId.toString()).param("kind", "CV")
                            .header("Authorization", admin))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.originalAvailable").value(false));
        } finally {
            Files.deleteIfExists(file);
            Files.deleteIfExists(dir);
            Files.deleteIfExists(dir.getParent());
        }
    }

    @Test
    void reviewsStoredSessionAsAdminWithoutReturningRawDocuments() throws Exception {
        var mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        UUID candidate = account("USER");
        UUID id = session(candidate, "Quality test", "COMPLETED", true);
        insertRun(id, true, "SENSITIVE ANSWER");
        UUID cv = UUID.randomUUID(), jd = UUID.randomUUID(), profile = UUID.randomUUID();
        db.update("INSERT INTO resumes(id, user_id, file_name, raw_text) VALUES (?,?,?,?)", cv, candidate, "cv.pdf", "SENSITIVE CV");
        db.update("INSERT INTO job_descriptions(id, user_id, title, raw_text) VALUES (?,?,?,?)", jd, candidate, "Job", "SENSITIVE JD");
        db.update("""
                INSERT INTO application_profiles(id, status, title, role_title, resume_id, jd_id, created_at)
                VALUES (?, 'ACTIVE', 'Quality Profile', 'Backend', ?, ?, now())
                """, profile, cv, jd);
        db.update("""
                UPDATE application_profiles SET analysis_matching_score=0.4, analysis_degraded=false,
                    analysis_analyzed_at=now(), analysis_runtime_revision=0 WHERE id=?
                """, profile);
        db.update("""
                UPDATE interview_sessions SET application_profile_id=?, attempt_number=1, standalone_user_id=NULL
                WHERE id=?
                """, profile, id);

        String endpoint = PATH + "/quality";
        mvc.perform(get(endpoint).param("id", id.toString())).andExpect(status().isUnauthorized());
        mvc.perform(get(endpoint).param("id", id.toString()).header("Authorization", authorization(candidate)))
                .andExpect(status().isForbidden());
        verifyNoInteractions(ai);

        when(ai.quality(any())).thenReturn(new QualityReview(new QualitySection(0, List.of()),
                new QualitySection(1, List.of(new QualityFinding("REVIEW", "MISSING_CODE", "Thiếu đoạn mã",
                        "Java", 1, "Question")))));
        mvc.perform(get(endpoint).param("id", id.toString()).header("Authorization", authorization(account("ADMIN"))))
                .andExpect(status().isOk()).andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.questions.findings[0].code").value("MISSING_CODE"))
                .andExpect(content().string(not(containsString("SENSITIVE"))))
                .andExpect(content().string(not(containsString("PRIVATE SNAPSHOT"))));

        var captured = ArgumentCaptor.forClass(QualityInput.class);
        verify(ai).quality(captured.capture());
        assertThat(captured.getValue()).isEqualTo(new QualityInput("SENSITIVE CV", "SENSITIVE JD",
                "[]", "{\"matching_score\":0.4,\"degraded\":false}", "VOICE", List.of(new QualityQuestion("Question", "Java"))));
    }

    @Test
    void filtersAndPaginatesAndOnlyReturnsPersistedFinalTranscript() throws Exception {
        var mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        String title = "Audit Interview " + UUID.randomUUID();
        UUID candidate = account("USER");
        String admin = authorization(account("ADMIN"));
        UUID completed = session(candidate, title, "COMPLETED", true);
        UUID active = session(candidate, title, "IN_PROGRESS", false);
        UUID draft = session(candidate, title, "NOT_STARTED", false);
        UUID stopped = session(candidate, title, "STOPPED_EARLY", true);
        UUID stale = session(candidate, title, "COMPLETED", true);
        insertRun(completed, true, "Recorded final answer");
        insertRun(active, false, "Private active answer");
        insertRun(stale, false, "Private stale answer");
        insertRun(stopped, true, "Stopped early answer");

        mvc.perform(get(PATH)).andExpect(status().isUnauthorized());
        mvc.perform(get(PATH).header("Authorization", authorization(candidate))).andExpect(status().isForbidden());
        mvc.perform(get(PATH + "/detail").param("id", completed.toString()).header("Authorization", authorization(candidate)))
                .andExpect(status().isForbidden());

        mvc.perform(get(PATH).header("Authorization", admin).param("search", title).param("size", "2").param("page", "2"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(5))
                .andExpect(jsonPath("$.page").value(2)).andExpect(jsonPath("$.sessions.length()").value(2))
                .andExpect(jsonPath("$.counts.COMPLETED").value(2))
                .andExpect(jsonPath("$.counts.IN_PROGRESS").value(1))
                .andExpect(jsonPath("$.counts.NOT_STARTED").value(1))
                .andExpect(jsonPath("$.counts.ANOMALY").value(1));
        mvc.perform(get(PATH).header("Authorization", admin)
                        .param("search", "#" + completed).param("status", "COMPLETED"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(1))
                .andExpect(jsonPath("$.sessions[0].id").value(completed.toString())).andExpect(jsonPath("$.sessions[0].mode").value("VOICE"));
        mvc.perform(get(PATH).header("Authorization", admin).param("search", title).param("status", "NOT_STARTED"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.sessions[0].id").value(draft.toString()));
        mvc.perform(get(PATH).header("Authorization", admin).param("status", "INVALID")).andExpect(status().isBadRequest());

        mvc.perform(get(PATH + "/detail").param("id", completed.toString()).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.finalized").value(true))
                .andExpect(jsonPath("$.session.createdAt").isString())
                .andExpect(jsonPath("$.blueprint.maxQuestions").value(8))
                .andExpect(jsonPath("$.blueprint.policy.fallbackDepth").value(2))
                .andExpect(jsonPath("$.transcript.turns[0].answer").value("Recorded final answer"))
                .andExpect(jsonPath("$.transcript.turns[0].evidence[0].excerpt").value("Recorded final answer"))
                .andExpect(jsonPath("$.report.terminationReason").value("PLAN_COMPLETE"))
                .andExpect(content().string(not(containsString("PRIVATE SNAPSHOT"))));
        for (UUID id : new UUID[]{active, stale}) {
            mvc.perform(get(PATH + "/detail").param("id", id.toString()).header("Authorization", admin))
                    .andExpect(status().isOk()).andExpect(jsonPath("$.finalized").value(false))
                    .andExpect(jsonPath("$.transcript.turns.length()").value(1))
                    .andExpect(jsonPath("$.report").doesNotExist())
                    .andExpect(content().string(not(containsString("PRIVATE SNAPSHOT"))));
        }
        mvc.perform(get(PATH + "/detail").param("id", stopped.toString()).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.transcript.turns[0].answer").value("Stopped early answer"));
        mvc.perform(get(PATH + "/detail").param("id", UUID.randomUUID().toString()).header("Authorization", admin))
                .andExpect(status().isNotFound());
    }

    @Test
    void onlyReportsAnInterviewModeWhenItWasStored() throws Exception {
        var mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        String admin = authorization(account("ADMIN"));
        UUID id = session(account("USER"), "Legacy channel", "NOT_STARTED", false);
        db.update("INSERT INTO interview_configurations(session_id, max_questions) VALUES (?, 8)", id);

        mvc.perform(get(PATH).param("search", id.toString()).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.sessions[0].mode").doesNotExist());
        mvc.perform(get(PATH + "/detail").param("id", id.toString()).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.session.mode").doesNotExist());
        mvc.perform(get(PATH + "/export-audit/preview").param("search", id.toString())
                        .param("rawStatus", "NOT_STARTED").param("mode", "TEXT").header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.sessionCount").value(0));

        db.update("UPDATE interview_configurations SET interaction_mode = 'VOICE' WHERE session_id = ?", id);
        mvc.perform(get(PATH + "/detail").param("id", id.toString()).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.session.mode").value("VOICE"));
        mvc.perform(get(PATH + "/export-audit/preview").param("search", id.toString())
                        .param("rawStatus", "NOT_STARTED").param("mode", "VOICE").header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.sessionCount").value(1));
    }

    @Test
    void adminForceStopsStuckActiveSessionAndUnlocksProfile() throws Exception {
        var mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        UUID owner = account("USER");
        String admin = authorization(account("ADMIN"));
        UUID active = session(owner, "Stuck session", "IN_PROGRESS", false);
        insertRun(active, false, "Answer before hang");

        mvc.perform(post(PATH + "/force-stop").param("id", active.toString())
                        .header("Authorization", authorization(owner)))
                .andExpect(status().isForbidden());

        mvc.perform(post(PATH + "/force-stop").param("id", active.toString())
                        .header("Authorization", admin)
                        .contentType("application/json")
                        .content("{\"reason\":\"Phiên bị treo\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.finalized").value(true))
                .andExpect(jsonPath("$.session.status").value("ANOMALY"))
                .andExpect(jsonPath("$.report.terminationReason").value("ADMIN_STOP"));

        assertThat(db.queryForObject("SELECT status FROM interview_sessions WHERE id = ?", String.class, active))
                .isEqualTo("STOPPED_EARLY");
        assertThat(db.queryForObject("SELECT termination_reason FROM interview_sessions WHERE id = ?", String.class, active))
                .isEqualTo("ADMIN_STOP");
        mvc.perform(post(PATH + "/force-stop").param("id", active.toString()).header("Authorization", admin))
                .andExpect(status().isConflict());
        mvc.perform(get("/api/v1/admin/audit-logs").param("action", "FORCE_STOP_INTERVIEW").header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(1));
    }

    private UUID session(UUID candidate, String role, String status, boolean ended) {
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO interview_sessions(id,standalone_user_id,role_title,status,ended_at) VALUES (?,?,?,?, CASE WHEN ? THEN now() END)",
                id, candidate, role, status, ended);
        return id;
    }

    private void insertRun(UUID id, boolean finished, String answer) {
        String state = """
                {"is_finished":%s,"turns":[{"turn_id":"t1","objective_id":"o1","question":"Question","answer":"%s"}],
                  "report":{"termination_reason":"PLAN_COMPLETE","objectives":[{"objective_id":"o1","skill_id":"Java",
                    "assessment":"DEMONSTRATED_AT_TARGET","evidence":[{"turn_id":"t1","response_excerpt":"%s"}]}]}}
                """.formatted(finished, answer, answer);
        db.update("""
                UPDATE interview_sessions
                SET state_version = 1, interaction_mode = 'VOICE'
                WHERE id = ?
                """, id);
        db.query("SELECT store_interview_payloads(?, CAST(? AS jsonb), CAST(? AS jsonb))", rs -> {},
                id, "{\"policy\":{\"fallback_depth\":2},\"private\":\"PRIVATE SNAPSHOT\"}", state);
        db.query("SELECT store_interview_configuration(CAST(? AS jsonb), ?)", rs -> {},
                "{\"interaction_mode\":\"VOICE\",\"max_questions\":8}", id);
    }

    private UUID account(String role) {
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO users(id,username,email,password_hash,role) VALUES (?,?,?,?,?)",
                id, "Interview fixture", id + "@example.test", "unused", role);
        return id;
    }

    private String authorization(UUID id) {
        return "Bearer " + tokens.generateToken(users.findById(id).orElseThrow());
    }
}
