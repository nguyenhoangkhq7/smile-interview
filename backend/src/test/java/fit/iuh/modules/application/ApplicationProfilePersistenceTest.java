package fit.iuh.modules.application;

import fit.iuh.modules.auth.entity.*;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.evidence.*;
import fit.iuh.modules.session.entity.*;
import fit.iuh.modules.session.repository.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.*;
import static org.assertj.core.api.Assertions.*;

/** Runs against disposable PostgreSQL via scripts/verify-evidence-backend.ps1. */
@SpringBootTest
class ApplicationProfilePersistenceTest {
    @Autowired ApplicationProfileService service;
    @Autowired ApplicationProfileRepository profiles;
    @Autowired ProfileSkillRepository profileSkills;
    @Autowired SessionRepository sessions;
    @Autowired SessionAnalysisRepository analyses;
    @Autowired UserRepository users;
    @Autowired ResumeRepository resumes;
    @Autowired JobDescriptionRepository jds;
    @Autowired EvidenceStore store;
    @Autowired EvidenceJson json;
    @Autowired JdbcTemplate db;
    @Autowired ApplicationCompetencyService competency;
    @Autowired fit.iuh.modules.session.service.SessionService sessionService;
    @Autowired fit.iuh.modules.auth.security.JwtService jwt;
    @Autowired org.springframework.web.context.WebApplicationContext webContext;
    private User user;
    private Resume resume;
    private JobDescription jd;
    private UUID sourceId;

    @BeforeEach void setup() {
        user = users.save(User.builder().username("Profile test").email(UUID.randomUUID() + "@test.local")
                .password("test").role(Role.USER).build());
        resume = resumes.save(Resume.builder().id(UUID.randomUUID()).userId(user.getId()).fileName("cv.pdf")
                .rawText("CV baseline").createdAt(Instant.now()).build());
        jd = jds.save(JobDescription.builder().id(UUID.randomUUID()).userId(user.getId()).title("Backend")
                .rawText("JD baseline").createdAt(Instant.now()).build());
        sourceId = UUID.randomUUID();
        sessions.save(Session.builder().id(sourceId).userId(user.getId()).resume(resume).jobDescription(jd)
                .roleTitle("Backend").status(SessionStatus.NOT_STARTED).createdAt(Instant.now()).build());
        analyses.save(SessionAnalysis.builder().sessionId(sourceId).inputKey("fixture")
                .skillGapJson("[{\"jd_skill_id\":\"sql\",\"job_tasks\":[],\"jd_evidence_spans\":[],\"importance_weight\":1}]")
                .gapReportJson("{}").analyzedAt(Instant.now()).build());
    }

    @AfterEach void cleanup() {
        var owned = profiles.findByUserIdOrderByCreatedAtDesc(user.getId());
        for (var profile : owned) {
            sessions.deleteAll(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId()));
            profiles.deleteById(profile.getId());
        }
        if (sessions.existsById(sourceId)) sessions.deleteById(sourceId);
        resumes.deleteById(resume.getId()); jds.deleteById(jd.getId()); users.deleteById(user.getId());
    }

    @Test void profileAndFrozenRubricSurviveTransactionsAndConcurrentCreationReturnsOneAttempt() throws Exception {
        var profile = service.create(user, new ApplicationProfileService.Create(sourceId, "Backend · A", "A"));
        assertThat(profile.attempts()).hasSize(1);
        assertThat(service.create(user, new ApplicationProfileService.Create(sourceId, "Backend · A", "A")).id()).isEqualTo(profile.id());
        assertThat(profileSkills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profile.id())).hasSize(1);
        assertThat(analyses.findById(sourceId)).isEmpty();
        String payload = "{\"schema_version\":2,\"session_id\":\"" + sourceId
                + "\",\"state_version\":1,\"is_finished\":true,\"turns\":[],\"report\":{\"termination_reason\":\"USER_STOP\"},"
                + "\"objectives\":{\"sql\":{\"objective\":{\"objective_id\":\"sql\",\"skill_id\":\"sql\",\"claim\":\"SQL\",\"target_depth\":3,\"criteria\":[]}}},\"policy\":{}}";
        var visible = json.read(payload);
        store.commit(new EvidenceStore.Commit(sourceId, 0, null, null, json.read("{}"),
                json.tree(Map.of("snapshot", visible, "public", visible))));
        var stored = profiles.findById(profile.id()).orElseThrow();
        assertThat(json.read(stored.getBlueprintJson()).path("objectives")).hasSize(1);
        assertThat(db.queryForObject("SELECT count(*) FROM profile_objectives WHERE application_profile_id = ?",
                Integer.class, profile.id())).isEqualTo(1);
        assertThat(stored.getCvText()).isEqualTo("CV baseline");
        assertThat(sessions.findById(sourceId).orElseThrow().getStatus()).isEqualTo(SessionStatus.CANCELLED);
        assertThat(json.tree(service.get(profile.id(), user)).path("createdAt").isTextual()).isTrue();
        assertThat(service.get(profile.id(), user).cvFilename()).isEqualTo("cv.pdf");

        CountDownLatch gate = new CountDownLatch(1);
        try (ExecutorService executor = Executors.newFixedThreadPool(2)) {
            Callable<UUID> create = () -> { gate.await(); return service.newAttempt(profile.id(), user).id(); };
            var first = executor.submit(create); var second = executor.submit(create);
            gate.countDown();
            assertThat(first.get(15, TimeUnit.SECONDS)).isEqualTo(second.get(15, TimeUnit.SECONDS));
        }
        var result = service.get(profile.id(), user);
        assertThat(result.attempts()).hasSize(2);
        assertThat(result.attempts().getFirst().number()).isEqualTo(2);
        assertThat(result.attempts().getFirst().answeredCount()).isZero();
        assertThat(result.attempts().getLast().status()).isEqualTo("Cancelled");
    }

    @Test void competencyUpdatesFromCommittedInterviewAndIsAvailableThroughAuthenticatedHttp() throws Exception {
        var profile = service.create(user, new ApplicationProfileService.Create(sourceId, "SQL preparation", "A"));
        assertThat(competency.get(profile.id(), user).skills().getFirst().assessment()).isEqualTo("NOT_ASSESSED");
        var baselineSkills = profileSkills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profile.id());
        var snapshot = json.read("""
                {"schema_version":2,"session_id":"%s","state_version":1,"is_finished":true,
                 "report":{"termination_reason":"PLAN_COMPLETE"},"policy":{},
                 "turns":[{"turn_id":"sql-turn","objective_id":"sql-task","answer":"Use EXPLAIN ANALYZE",
                   "question":{"text":"How do you inspect a slow SQL query?"}}],
                 "objectives":{"sql-task":{
                   "objective":{"objective_id":"sql-task","skill_id":"sql","claim":"Inspect SQL queries",
                     "rubric_fingerprint":"sql-v1","target_depth":3,
                     "criteria":[{"criterion_id":"sql-c1","description":"Inspect execution plan","essential":true}]},
                   "assessment":"DEMONSTRATED_AT_TARGET","lifecycle":"CLOSED","turns_spent":1,"contradictions":[],
                   "evidence_history":[{"turn_id":"sql-turn","criterion_id":"sql-c1","independent":true,
                     "question_depth":3,"evidence_scope":"slow-query-a","observation":"SUPPORTS",
                     "performance":"AT_TARGET","response_excerpt":"EXPLAIN ANALYZE","rationale":"Uses a concrete verification tool"}]
                 }}}
                """.formatted(sourceId));
        store.commit(new EvidenceStore.Commit(sourceId, 0, null, null, json.read("{}"),
                json.tree(Map.of("snapshot", snapshot, "public", snapshot))));
        var updated = competency.get(profile.id(), user);
        assertThat(updated.skills().getFirst().assessment()).isEqualTo("DEMONSTRATED_AT_TARGET");
        assertThat(updated.skills().getFirst().objectives().getFirst().criteria().getFirst().evidence().getFirst()
                .source().sessionId()).isEqualTo(sourceId.toString());
        assertThat(profileSkills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profile.id()))
                .extracting(ProfileSkill::getSkillCode).containsExactlyElementsOf(
                        baselineSkills.stream().map(ProfileSkill::getSkillCode).toList());
        assertThat(db.queryForObject("SELECT count(*) FROM interview_turns WHERE session_id = ?", Integer.class, sourceId)).isEqualTo(1);
        assertThat(db.queryForObject("SELECT count(*) FROM interview_objective_assessments WHERE session_id = ?", Integer.class, sourceId)).isEqualTo(1);
        assertThat(db.queryForObject(
                "SELECT count(*) FROM interview_evidences e JOIN interview_turns t ON t.id = e.turn_id WHERE t.session_id = ?",
                Integer.class, sourceId)).isEqualTo(1);

        var mvc = org.springframework.test.web.servlet.setup.MockMvcBuilders.webAppContextSetup(webContext)
                .addFilters(webContext.getBean("springSecurityFilterChain", jakarta.servlet.Filter.class)).build();
        String endpoint = "/api/v1/application-profiles/" + profile.id() + "/competency";
        mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get(endpoint))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.status().isUnauthorized());
        mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get(endpoint)
                .header("Authorization", "Bearer " + jwt.generateToken(user)))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.status().isOk())
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath("$.skills[0].assessment").value("DEMONSTRATED_AT_TARGET"))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath("$.skills[0].objectives[0].lastAssessment.sessionId").value(sourceId.toString()));
    }

    @Test void trashedProfileSessionsAreExcludedFromUserSessionHistory() {
        var profile = service.create(user, new ApplicationProfileService.Create(sourceId, "Backend · Trash", "A"));
        assertThat(sessionService.getSessionsByUser(user.getId()))
                .extracting(fit.iuh.modules.session.dto.SessionResponse::getId)
                .contains(sourceId);

        service.moveToTrash(profile.id(), user);
        assertThat(sessionService.getSessionsByUser(user.getId()))
                .extracting(fit.iuh.modules.session.dto.SessionResponse::getId)
                .doesNotContain(sourceId);

        service.restore(profile.id(), user);
        assertThat(sessionService.getSessionsByUser(user.getId()))
                .extracting(fit.iuh.modules.session.dto.SessionResponse::getId)
                .contains(sourceId);
    }
}
