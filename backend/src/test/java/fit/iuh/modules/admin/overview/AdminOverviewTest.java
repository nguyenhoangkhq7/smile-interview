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
import java.time.ZoneOffset;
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

    private final OffsetDateTime today = LocalDate.now(ZoneOffset.UTC).atTime(12, 0).atOffset(ZoneOffset.UTC);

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

        db.update("""
                INSERT INTO session_analyses(session_id, input_key, runtime_revision, skill_gap_json, gap_report_json, analyzed_at)
                VALUES (?, 'k1', 0, CAST(? AS jsonb), '{}'::jsonb, ?)
                """, current, """
                [{"jd_skill_id":"sql","jd_skill_name":"SQL","semantic_alignment":"MISSING"},
                 {"jd_skill_id":"git","jd_skill_name":"Git","semantic_alignment":"MATCH"}]
                """, today);
        db.update("""
                INSERT INTO session_analyses(session_id, input_key, runtime_revision, skill_gap_json, gap_report_json, analyzed_at)
                VALUES (?, 'k2', 0, '[]'::jsonb, '{}'::jsonb, ?)
                """, otherCompleted, today);

        run(current, "VOICE", "QUESTION_BUDGET", new String[][]{
                {"obj-sql", "sql", "DEMONSTRATED_BELOW_TARGET"},
                {"obj-git", "git", "DEMONSTRATED_AT_TARGET"}
        });
        run(stopped, "TEXT", "USER_STOP", new String[][]{
                {"obj-sql", "sql", "NOT_DEMONSTRATED"}
        });

        job(candidate, current, "SUCCEEDED");
        job(candidate, stopped, "FAILED");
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
                INSERT INTO interview_sessions(id, user_id, status, role_title, created_at, started_at, ended_at)
                VALUES (?,?,?,?,?,?,?)
                """, id, owner, status, roleTitle, started,
                "NOT_STARTED".equals(status) ? null : started,
                "NOT_STARTED".equals(status) ? null : started.plusMinutes(5));
        return id;
    }

    private void run(UUID session, String mode, String reason, String[][] assessments) {
        db.update("""
                UPDATE interview_sessions
                SET state_version = 1, interaction_mode = ?, termination_reason = ?,
                    config_json = CAST(? AS jsonb), snapshot_json = '{}'::jsonb, public_json = '{}'::jsonb
                WHERE id = ?
                """, mode, reason, "{\"interaction_mode\":\"" + mode + "\"}", session);
        for (String[] item : assessments) {
            db.update("""
                    INSERT INTO interview_objective_assessments(id, session_id, objective_code, skill_code, assessment, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """, UUID.randomUUID(), session, item[0], item[1], item[2], Instant.now().atOffset(ZoneOffset.UTC));
        }
    }

    private void job(UUID owner, UUID session, String status) {
        db.update("INSERT INTO skill_gap_jobs(id,session_id,owner_id,input_key,status,created_at) VALUES (?,?,?,?,?,?)",
                UUID.randomUUID(), session, owner, "fixture", status, today);
    }
}
