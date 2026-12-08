package fit.iuh.modules.application;

import fit.iuh.modules.auth.entity.*;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.evidence.*;
import fit.iuh.modules.session.entity.*;
import fit.iuh.modules.session.repository.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.*;
import static org.assertj.core.api.Assertions.*;

/** Runs against disposable PostgreSQL via scripts/verify-evidence-backend.ps1. */
@SpringBootTest
class ApplicationProfilePersistenceTest {
    private static final String DEFAULT_SKILL_JSON =
            "[{\"jd_skill_id\":\"sql\",\"job_tasks\":[],\"jd_evidence_spans\":[],\"importance_weight\":1}]";

    @Autowired ApplicationProfileService service;
    @Autowired ApplicationProfileRepository profiles;
    @Autowired ProfileSkillRepository profileSkills;
    @Autowired ProfileRubricSyncService rubricSync;
    @Autowired SessionRepository sessions;
    @Autowired UserRepository users;
    @Autowired ResumeRepository resumes;
    @Autowired JobDescriptionRepository jds;
    @Autowired EvidenceStore store;
    @MockitoBean EvidenceAiClient ai;
    @Autowired EvidenceJson json;
    @Autowired JdbcTemplate db;
    @Autowired ApplicationCompetencyService competency;
    @Autowired fit.iuh.modules.session.service.SessionService sessionService;
    @Autowired fit.iuh.modules.auth.security.JwtService jwt;
    @Autowired org.springframework.web.context.WebApplicationContext webContext;
    private User user;
    private Resume resume;
    private JobDescription jd;
    private UUID draftId;

    @BeforeEach void setup() {
        user = users.save(User.builder().username("Profile test").email(UUID.randomUUID() + "@test.local")
                .password("test").role(Role.USER).build());
        resume = resumes.save(Resume.builder().id(UUID.randomUUID()).userId(user.getId()).fileName("cv.pdf")
                .rawText("CV baseline").createdAt(Instant.now()).build());
        jd = jds.save(JobDescription.builder().id(UUID.randomUUID()).userId(user.getId()).title("Backend")
                .rawText("JD baseline").createdAt(Instant.now()).build());
        draftId = UUID.randomUUID();
        var draft = new ApplicationProfile();
        draft.setId(draftId);
        draft.setUserId(user.getId());
        draft.setStatus(ApplicationProfile.STATUS_DRAFT);
        draft.setTitle("Backend");
        draft.setRoleTitle("Backend");
        draft.setResume(resume);
        draft.setJobDescription(jd);
        profiles.saveAndFlush(draft);
        rubricSync.syncAnalysis(draftId, "fixture", 0L, json.read(DEFAULT_SKILL_JSON), json.read("{}"));
    }

    @AfterEach void cleanup() {
        var owned = profiles.findByUserIdOrderByCreatedAtDesc(user.getId());
        for (var profile : owned) {
            sessions.deleteAll(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId()));
            profiles.deleteById(profile.getId());
        }
        resumes.deleteById(resume.getId()); jds.deleteById(jd.getId()); users.deleteById(user.getId());
    }

    @Test void profileAndFrozenRubricSurviveTransactionsAndConcurrentCreationReturnsOneAttempt() throws Exception {
        var request = activation("Backend · A", "A");
        var profile = service.activate(user, draftId, request);
        assertThat(profile.attempts()).hasSize(1);
        UUID attemptId = profile.attempts().getFirst().id();
        assertThat(service.activate(user, draftId, request).id())
                .isEqualTo(profile.id());
        assertThat(profileSkills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profile.id())).hasSize(1);
        String payload = "{\"schema_version\":2,\"session_id\":\"" + attemptId
                + "\",\"state_version\":1,\"is_finished\":true,\"turns\":[],\"report\":{\"termination_reason\":\"USER_STOP\"},"
                + "\"objectives\":{\"sql\":{\"objective\":{\"objective_id\":\"sql\",\"skill_id\":\"sql\",\"claim\":\"SQL\",\"target_depth\":3,\"criteria\":[]}}},\"policy\":{}}";
        var visible = json.read(payload);
        store.commit(new EvidenceStore.Commit(attemptId, 0, null, null, json.read("{}"),
                json.tree(Map.of("snapshot", visible, "public", visible))));
        var stored = profiles.findById(profile.id()).orElseThrow();
        assertThat(json.read(stored.getBlueprintJson()).path("objectives")).hasSize(1);
        assertThat(db.queryForObject("SELECT count(*) FROM profile_objectives WHERE application_profile_id = ?",
                Integer.class, profile.id())).isEqualTo(1);
        assertThat(stored.getCvText()).isEqualTo("CV baseline");
        assertThat(sessions.findById(attemptId).orElseThrow().getStatus()).isEqualTo(SessionStatus.CANCELLED);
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

    @Test void returningAfterClosingTheTabCanCreateANewAttemptAfterTheDeadline() throws Exception {
        org.mockito.Mockito.doAnswer(call -> {
            var original = call.<com.fasterxml.jackson.databind.node.ObjectNode>getArgument(1);
            var closed = original.deepCopy().put("state_version", 2).put("is_finished", true);
            closed.putArray("queue");
            closed.putObject("report").put("termination_reason", "TIME_BUDGET");
            return json.tree(Map.of("snapshot", closed, "public", closed));
        }).when(ai).compute(org.mockito.ArgumentMatchers.eq("expire"), org.mockito.ArgumentMatchers.any());
        var profile = service.activate(user, draftId, activation("SQL", null));
        UUID abandoned = profile.attempts().getFirst().id();
        var open = (com.fasterxml.jackson.databind.node.ObjectNode) json.read("""
                {"schema_version":2,"session_id":"%s","state_version":1,"is_finished":false,
                 "deadline_at":"%s","turns":[],"policy":{},"queue":["sql"],
                 "objectives":{"sql":{"objective":{"objective_id":"sql","skill_id":"sql","target_depth":3,"criteria":[]}}}}
                """.formatted(abandoned, Instant.now().minusSeconds(1)));
        store.commit(new EvidenceStore.Commit(abandoned, 0, null, null, json.read("{}"),
                json.tree(Map.of("snapshot", open, "public", open))));

        var mvc = org.springframework.test.web.servlet.setup.MockMvcBuilders.webAppContextSetup(webContext)
                .addFilters(webContext.getBean("springSecurityFilterChain", jakarta.servlet.Filter.class)).build();
        mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders
                .post("/api/v1/application-profiles/" + draftId + "/attempts")
                .header("Authorization", "Bearer " + jwt.generateToken(user)))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.status().isOk())
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath("$.number").value(2))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath("$.status").value("Not started"));

        var expired = sessions.findById(abandoned).orElseThrow();
        assertThat(expired.getStatus()).isEqualTo(SessionStatus.COMPLETED);
        assertThat(expired.getTerminationReason()).isEqualTo("TIME_BUDGET");
        assertThat(json.read(expired.getPublicJson()).path("is_finished").asBoolean()).isTrue();
        assertThat(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(draftId)).hasSize(2);
    }

    private ApplicationProfileService.Activate activation(String title, String company) {
        return new ApplicationProfileService.Activate(title, company, rubricSync.findReport(draftId).orElseThrow().getVersion());
    }

    @Test void prewarmRollsBackBlueprintWhenCriterionInsertFailsAndCanRetry() {
        var profile = new ApplicationProfile();
        UUID profileId = UUID.randomUUID();
        profile.setId(profileId);
        profile.setUserId(user.getId());
        profile.setTitle("Blueprint prewarm");
        profile.setRoleTitle("Backend");
        profile.setResume(resume);
        profile.setJobDescription(jd);
        profiles.saveAndFlush(profile);
        rubricSync.syncAnalysis(profileId, "fixture", 0L, json.read(DEFAULT_SKILL_JSON), json.read("{}"));
        var blueprint = json.read("""
                {"objectives":[{"objective_id":"prewarm-sql","skill_id":"sql","claim":"SQL","target_depth":3,
                  "criteria":[{"criterion_id":"prewarm-test-criterion","description":"Write a query",
                    "at_target":"Correct result","expected_evidence":"Correct result"}]}]}
                """);

        db.execute("""
                ALTER TABLE profile_criteria ADD CONSTRAINT reject_prewarm_test_criterion
                CHECK (criterion_code <> 'prewarm-test-criterion')
                """);
        try {
            assertThatThrownBy(() -> rubricSync.savePrewarmedBlueprintIfAbsent(profileId, blueprint))
                    .isInstanceOf(DataIntegrityViolationException.class)
                    .hasMessageContaining("reject_prewarm_test_criterion");
        } finally {
            db.execute("ALTER TABLE profile_criteria DROP CONSTRAINT reject_prewarm_test_criterion");
        }
        assertThat(profiles.findById(profileId).orElseThrow().getBlueprintJson()).isNull();
        assertThat(db.queryForObject("SELECT count(*) FROM profile_objectives WHERE application_profile_id = ?",
                Integer.class, profileId)).isZero();

        assertThat(rubricSync.savePrewarmedBlueprintIfAbsent(profileId, blueprint)).isTrue();
        assertThat(rubricSync.savePrewarmedBlueprintIfAbsent(profileId, blueprint)).isFalse();
        var persistedBlueprint = blueprint.deepCopy();
        ((com.fasterxml.jackson.databind.node.ObjectNode) persistedBlueprint.at("/objectives/0/criteria/0")).remove("description");
        assertThat(json.read(profiles.findById(profileId).orElseThrow().getBlueprintJson())).isEqualTo(persistedBlueprint);
        assertThat(db.queryForObject("""
                SELECT c.expected_evidence_override FROM profile_criteria c
                JOIN profile_objectives o ON o.id = c.profile_objective_id
                WHERE o.application_profile_id = ? AND o.sort_order = 0 AND c.sort_order = 0
                """, String.class, profileId)).isNull();
        assertThat(db.queryForObject("""
                SELECT c.at_target FROM profile_criteria c
                JOIN profile_objectives o ON o.id = c.profile_objective_id
                WHERE o.application_profile_id = ? AND o.sort_order = 0 AND c.sort_order = 0
                """, String.class, profileId)).isEqualTo("Correct result");
    }

    @Test void upgradedRubricIsPublishedOnceAndPreviousDefinitionRemainsReadable() {
        var blueprint = json.read("""
                {"objectives":[{"objective_id":"sql","requirement_id":"sql:inferred","skill_id":"sql",
                  "target_depth":2,"criteria":[{"criterion_id":"sql:c1","at_target":"Tune the query"}]}]}
                """);
        db.update("UPDATE application_profiles SET blueprint_has_objectives=true WHERE id=?", draftId);
        db.queryForObject("SELECT insert_profile_blueprint_revision(?,0,CAST(? AS jsonb))",
                Object.class, draftId, blueprint.toString());
        var snapshot = json.read("""
                {"objectives":{"sql":{"objective":{"objective_id":"sql","requirement_id":"sql:inferred",
                  "skill_id":"sql","target_depth":1,"criteria":[{"criterion_id":"sql:c1","at_target":"Explain the plan"}]}}}}
                """);
        assertThat(rubricSync.bindInterviewBlueprint(draftId, snapshot)).isEqualTo(1);
        assertThat(rubricSync.bindInterviewBlueprint(draftId, snapshot)).isEqualTo(1);
        assertThat(db.queryForList("SELECT target_depth FROM profile_objectives WHERE application_profile_id=? ORDER BY blueprint_revision",
                Integer.class, draftId)).containsExactly(2, 1);
        var active = json.read(profiles.findById(draftId).orElseThrow().getBlueprintJson());
        assertThat(active.at("/objectives/0/criteria/0/at_target").asText()).isEqualTo("Explain the plan");
        ((com.fasterxml.jackson.databind.node.ObjectNode) snapshot.at("/objectives/sql/objective")).put("target_depth", 2);
        assertThat(rubricSync.bindInterviewBlueprint(draftId, snapshot)).isNegative();
    }

    @Test void competencyUpdatesFromCommittedInterviewAndIsAvailableThroughAuthenticatedHttp() throws Exception {
        var objective = json.read("""
                {"objective_id":"sql-task","skill_id":"sql","claim":"Inspect SQL queries",
                 "rubric_fingerprint":"sql-v1","target_depth":3,
                 "depth_evidence_spans":["Inspect execution plan"],
                 "criteria":[{"criterion_id":"sql-c1","description":"Inspect execution plan","essential":true,
                   "at_target":"Identify the slow step","expected_evidence":"Identify the slow step"}]}
                """);
        assertThat(rubricSync.savePrewarmedBlueprintIfAbsent(draftId,
                json.tree(Map.of("objectives", List.of(objective))))).isTrue();
        var profile = service.activate(user, draftId, activation("SQL preparation", "A"));
        UUID attemptId = profile.attempts().getFirst().id();
        var initialCompetency = competency.get(profile.id(), user);
        assertThat(initialCompetency.skills().getFirst().assessment()).isEqualTo("NOT_ASSESSED");
        assertThat(initialCompetency.skills().getFirst().objectives()).singleElement().satisfies(item ->
                assertThat(item.criteria()).extracting(CompetencyProjection.Criterion::atTarget)
                        .containsExactly("Identify the slow step"));
        var baselineSkills = profileSkills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profile.id());
        var snapshot = json.read("""
                {"schema_version":2,"session_id":"%s","state_version":1,"is_finished":true,
                 "report":{"termination_reason":"PLAN_COMPLETE"},"policy":{},
                 "turns":[{"turn_id":"sql-turn","objective_id":"sql-task","answer":"Use EXPLAIN ANALYZE",
                   "question":{"text":"How do you inspect a slow SQL query?"}}],
                 "objectives":{"sql-task":{
                   "objective":%s,
                   "assessment":"DEMONSTRATED_AT_TARGET","lifecycle":"CLOSED","turns_spent":1,"contradictions":[],
                   "evidence_history":[{"turn_id":"sql-turn","criterion_id":"sql-c1","independent":true,
                     "question_depth":3,"evidence_scope":"slow-query-a","observation":"SUPPORTS",
                     "performance":"AT_TARGET","response_excerpt":"EXPLAIN ANALYZE","rationale":"Uses a concrete verification tool"}]
                 }}}
                """.formatted(attemptId, objective));
        store.commit(new EvidenceStore.Commit(attemptId, 0, null, null, json.read("{}"),
                json.tree(Map.of("snapshot", snapshot, "public", snapshot))));
        var updated = competency.get(profile.id(), user);
        assertThat(updated.skills().getFirst().assessment()).isEqualTo("DEMONSTRATED_AT_TARGET");
        assertThat(db.queryForObject("""
                SELECT c.expected_evidence_override FROM profile_criteria c
                JOIN profile_objectives o ON o.id = c.profile_objective_id
                WHERE o.application_profile_id = ? AND o.sort_order = 0 AND c.sort_order = 0
                """, String.class, profile.id())).isNull();
        assertThat(updated.skills().getFirst().objectives().getFirst().criteria().getFirst().evidence().getFirst()
                .source().sessionId()).isEqualTo(attemptId.toString());
        assertThat(profileSkills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profile.id()))
                .extracting(ProfileSkill::getSkillCode).containsExactlyElementsOf(
                        baselineSkills.stream().map(ProfileSkill::getSkillCode).toList());
        assertThat(db.queryForObject("SELECT count(*) FROM interview_turns WHERE session_id = ?", Integer.class, attemptId)).isEqualTo(1);
        assertThat(db.queryForObject("SELECT count(*) FROM interview_objective_assessments WHERE session_id = ?", Integer.class, attemptId)).isEqualTo(1);
        assertThat(db.queryForObject(
                "SELECT count(*) FROM interview_evidences e JOIN interview_turns t ON t.id = e.turn_id WHERE t.session_id = ?",
                Integer.class, attemptId)).isEqualTo(1);

        var mvc = org.springframework.test.web.servlet.setup.MockMvcBuilders.webAppContextSetup(webContext)
                .addFilters(webContext.getBean("springSecurityFilterChain", jakarta.servlet.Filter.class)).build();
        String endpoint = "/api/v1/application-profiles/" + profile.id() + "/competency";
        mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get(endpoint))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.status().isUnauthorized());
        mvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get(endpoint)
                .header("Authorization", "Bearer " + jwt.generateToken(user)))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.status().isOk())
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath("$.skills[0].assessment").value("DEMONSTRATED_AT_TARGET"))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath("$.skills[0].objectives[0].criteria[0].atTarget").value("Identify the slow step"))
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath("$.skills[0].objectives[0].criteria[0].description").doesNotHaveJsonPath())
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath("$.skills[0].objectives[0].lastAssessment.sessionId").value(attemptId.toString()));
    }

    @Test void trashedProfileSessionsAreExcludedFromUserSessionHistory() {
        var profile = service.activate(user, draftId, activation("Backend · Trash", "A"));
        UUID attemptId = profile.attempts().getFirst().id();
        assertThat(sessionService.getSessionsByUser(user.getId()))
                .extracting(fit.iuh.modules.session.dto.SessionResponse::getId)
                .contains(attemptId);

        service.moveToTrash(profile.id(), user);
        assertThat(sessionService.getSessionsByUser(user.getId()))
                .extracting(fit.iuh.modules.session.dto.SessionResponse::getId)
                .doesNotContain(attemptId);

        service.restore(profile.id(), user);
        assertThat(sessionService.getSessionsByUser(user.getId()))
                .extracting(fit.iuh.modules.session.dto.SessionResponse::getId)
                .contains(attemptId);
    }
}
