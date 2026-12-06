package fit.iuh.modules.admin.overview;

import fit.iuh.modules.admin.overview.dto.AdminOverviewResponse.Distribution;
import fit.iuh.modules.admin.overview.dto.AdminOverviewResponse.KnowledgeGap;
import fit.iuh.modules.admin.overview.dto.AdminOverviewResponse.TelemetryPoint;
import fit.iuh.modules.admin.overview.service.AdminOverviewService;
import fit.iuh.modules.admin.overview.model.OverviewRange;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.JwtService;
import jakarta.servlet.Filter;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.context.WebApplicationContext;

import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@Transactional
class AdminOverviewTest {
    private static final String PATH = "/api/v1/admin/overview";

    @Autowired AdminOverviewService overview;
    @Autowired JdbcTemplate db;
    @Autowired WebApplicationContext context;
    @Autowired UserRepository users;
    @Autowired JwtService jwt;

    private static final ZoneId REPORT_ZONE = ZoneId.of("Asia/Ho_Chi_Minh");
    private final OffsetDateTime today = LocalDate.now(REPORT_ZONE).atTime(12, 0).atZone(REPORT_ZONE).toOffsetDateTime();

    @Test
    void aggregatesRangeDataAcrossJobsAndEvidenceWithoutCountingCandidatesTwice() {
        var baseline = overview.load(OverviewRange.WEEK);
        UUID candidate = account("USER");
        UUID another = account("USER");
        UUID current = session(candidate, today, "COMPLETED", "Platform Engineer");
        UUID stopped = session(candidate, today, "STOPPED_EARLY", "platform engineer");
        UUID otherCompleted = session(another, today, "COMPLETED", "Other Engineer");
        session(another, today.minusDays(7), "COMPLETED", "Platform Engineer");
        session(another, today, "NOT_STARTED", "Unstarted Engineer");

        UUID p1 = profile(candidate, today);
        UUID p2 = profile(another, today);
        db.update("""
                INSERT INTO profile_skills(id, application_profile_id, skill_code, skill_name, semantic_alignment, sort_order)
                VALUES (?, ?, 'sql', 'SQL', 'MISSING', 0),
                       (?, ?, 'git', 'Git', 'MATCH', 1)
                """, UUID.randomUUID(), p1, UUID.randomUUID(), p1);

        run(current, "VOICE", "QUESTION_BUDGET", new String[][]{
                {"obj-sql", "sql", "DEMONSTRATED_BELOW_TARGET"},
                {"obj-git", "git", "DEMONSTRATED_AT_TARGET"}
        });
        run(stopped, "TEXT", "USER_STOP", new String[][]{
                {"obj-sql", "sql", "NOT_DEMONSTRATED"}
        });

        job(candidate, p1, "SUCCEEDED");
        job(another, p2, "FAILED");
        var result = overview.load(OverviewRange.WEEK);
        assertThat(result.kpis().interviews()).isEqualTo(baseline.kpis().interviews() + 3);
        assertThat(result.kpis().completedInterviews()).isEqualTo(baseline.kpis().completedInterviews() + 2);
        assertThat(result.kpis().textInterviews()).isEqualTo(baseline.kpis().textInterviews() + 1);
        assertThat(result.kpis().voiceInterviews()).isEqualTo(baseline.kpis().voiceInterviews() + 1);
        assertThat(result.kpis().skillGapJobs()).isEqualTo(baseline.kpis().skillGapJobs() + 2);
        assertThat(result.telemetry().stream().mapToLong(TelemetryPoint::analyses).sum())
                .isEqualTo(baseline.telemetry().stream().mapToLong(TelemetryPoint::analyses).sum() + 2);
        assertThat(result.termination()).extracting(Distribution::code).contains("QUESTION_BUDGET", "USER_STOP", "OTHER");
        assertThat(result.termination()).filteredOn(item -> item.code().equals("QUESTION_BUDGET"))
                .extracting(Distribution::count).containsExactly(1L);
        assertThat(result.assessments()).filteredOn(item -> item.code().equals("DEMONSTRATED_BELOW_TARGET"))
                .extracting(Distribution::count).containsExactly(1L);
        assertThat(result.knowledgeGaps()).contains(new KnowledgeGap("SQL", 1, 100));
        assertThat(result.popularRoles()).filteredOn(role -> role.title().equalsIgnoreCase("Platform Engineer"))
                .singleElement().satisfies(role -> {
                    assertThat(role.interviews()).isEqualTo(2);
                    assertThat(role.growth()).isEqualTo(100.0);
                });
        assertThat(result.popularRoles()).noneMatch(role -> role.title().equals("Unstarted Engineer"));
        assertThat(overview.load(OverviewRange.ALL).kpis().interviewsGrowth()).isNull();
    }

    @Test
    void countsOldDraftsInThePeriodTheyAreActivated() {
        var before = overview.load(OverviewRange.WEEK).kpis();
        UUID draft = profile(account("USER"), today.minusDays(8), "DRAFT");
        assertThat(overview.load(OverviewRange.WEEK).kpis().applicationProfiles()).isEqualTo(before.applicationProfiles());

        db.update("UPDATE application_profiles SET status = 'ACTIVE' WHERE id = ?", draft);
        var activatedAt = db.queryForObject("SELECT activated_at FROM application_profiles WHERE id = ?", OffsetDateTime.class, draft);
        assertThat(activatedAt).isAfter(today.minusDays(1));
        assertThat(overview.load(OverviewRange.WEEK).kpis().applicationProfiles()).isEqualTo(before.applicationProfiles() + 1);

        db.update("UPDATE application_profiles SET status = 'ACTIVE', title = 'Updated' WHERE id = ?", draft);
        assertThat(db.queryForObject("SELECT activated_at FROM application_profiles WHERE id = ?", OffsetDateTime.class, draft))
                .isEqualTo(activatedAt);
    }

    @Test
    void countsSavedConfigurationModesAndDoesNotInferCancellationReasons() {
        var before = overview.load(OverviewRange.WEEK);
        UUID owner = account("USER");
        UUID legacy = session(owner, today, "COMPLETED", "Backend");
        db.update("INSERT INTO interview_configurations(session_id, interaction_mode) VALUES (?, 'VOICE')", legacy);
        session(owner, today, "CANCELLED", "Backend");

        var result = overview.load(OverviewRange.WEEK);
        assertThat(result.kpis().interviews()).isEqualTo(before.kpis().interviews() + 2);
        assertThat(result.kpis().voiceInterviews()).isEqualTo(before.kpis().voiceInterviews() + 1);
        assertThat(result.kpis().textInterviews()).isEqualTo(before.kpis().textInterviews());
        assertThat(terminationCount(result.termination(), "USER_STOP")).isEqualTo(terminationCount(before.termination(), "USER_STOP"));
        assertThat(terminationCount(result.termination(), "OTHER")).isEqualTo(terminationCount(before.termination(), "OTHER") + 2);
    }

    private long terminationCount(List<Distribution> reasons, String code) {
        return reasons.stream().filter(reason -> reason.code().equals(code)).mapToLong(Distribution::count).sum();
    }

    @Test
    void requiresAdminAndValidatesTheRequestedRange() throws Exception {
        var mvc = MockMvcBuilders.webAppContextSetup(context)
                .addFilters(context.getBean("springSecurityFilterChain", Filter.class)).build();
        String candidate = token(account("USER"));
        String admin = token(account("ADMIN"));

        mvc.perform(get(PATH)).andExpect(status().isUnauthorized());
        mvc.perform(get(PATH).header("Authorization", candidate)).andExpect(status().isForbidden());
        mvc.perform(get(PATH).param("range", "8d").header("Authorization", admin)).andExpect(status().isBadRequest());
        mvc.perform(get(PATH).param("range", "90d").header("Authorization", admin))
                .andExpect(status().isOk())
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.kpis.users").isNumber())
                .andExpect(jsonPath("$.telemetry[0].from").isString())
                .andExpect(jsonPath("$.assessments.length()").value(6));
    }

    private UUID account(String role) {
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO users(id, username, email, password_hash, role, created_at) VALUES (?,?,?,?,?,?)",
                id, "Admin metrics fixture", id + "@example.test", "unused", role, today);
        return id;
    }

    private String token(UUID id) {
        return "Bearer " + jwt.generateToken(users.findById(id).orElseThrow());
    }

    private UUID session(UUID owner, OffsetDateTime started, String status, String roleTitle) {
        UUID id = UUID.randomUUID();
        db.update("""
                INSERT INTO interview_sessions(id, standalone_user_id, status, role_title, created_at, started_at, ended_at)
                VALUES (?,?,?,?,?,?,?)
                """, id, owner, status, roleTitle, started,
                "NOT_STARTED".equals(status) ? null : started,
                "NOT_STARTED".equals(status) ? null : started.plusMinutes(5));
        return id;
    }

    private void run(UUID session, String mode, String reason, String[][] assessments) {
        db.update("""
                UPDATE interview_sessions
                SET state_version = 1, interaction_mode = ?, termination_reason = ?
                WHERE id = ?
                """, mode, reason, session);
        db.query("SELECT store_interview_payloads(?, '{}'::jsonb, '{}'::jsonb)", rs -> {}, session);
        for (String[] item : assessments) {
            db.update("""
                    INSERT INTO interview_objective_assessments(id, session_id, objective_code, skill_code, assessment, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """, UUID.randomUUID(), session, item[0], item[1], item[2], Instant.now().atOffset(ZoneOffset.UTC));
        }
    }

    private UUID profile(UUID owner, OffsetDateTime at) {
        return profile(owner, at, "ACTIVE");
    }

    private UUID profile(UUID owner, OffsetDateTime at, String status) {
        UUID resume = UUID.randomUUID(), jd = UUID.randomUUID(), id = UUID.randomUUID();
        db.update("INSERT INTO resumes(id,user_id,file_name,raw_text) VALUES (?,?,'cv','CV')", resume, owner);
        db.update("INSERT INTO job_descriptions(id,user_id,title,raw_text) VALUES (?,?,'JD','JD')", jd, owner);
        db.update("""
                INSERT INTO application_profiles(id,status,resume_id,jd_id,title,role_title,created_at)
                VALUES (?,?,?,?,'Profile','Platform Engineer',?)
                """, id, status, resume, jd, at);
        db.update("""
                UPDATE application_profiles SET analysis_degraded=false, analysis_analyzed_at=?,
                    analysis_runtime_revision=0 WHERE id=?
                """, at, id);
        return id;
    }

    private void job(UUID owner, UUID profile, String status) {
        db.update("INSERT INTO skill_gap_jobs(id,application_profile_id,input_key,status,created_at) VALUES (?,?,?,?,?)",
                UUID.randomUUID(), profile, "fixture", status, today);
    }
}
