package fit.iuh.modules.study.controller;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.application.ApplicationProfile;
import fit.iuh.modules.application.ApplicationProfileRepository;
import fit.iuh.modules.application.ApplicationProfileService;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.auth.security.JwtService;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.JobDescriptionRepository;
import fit.iuh.modules.session.repository.ResumeRepository;
import fit.iuh.modules.session.repository.SessionRepository;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.simple.JdbcClient;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class StudyPlanHttpTest {
    private static final String OBJECTIVE = """
            {"objective_id":"sql-task","skill_id":"sql","claim":"Inspect SQL queries",
             "rubric_fingerprint":"sql-v1","target_depth":3,
             "criteria":[{"criterion_id":"sql-c1","description":"Inspect execution plan","at_target":"Explain the plan and the chosen index","essential":true}]}
            """;

    @LocalServerPort int port;
    @Autowired UserRepository users;
    @Autowired ResumeRepository resumes;
    @Autowired JobDescriptionRepository descriptions;
    @Autowired SessionRepository sessions;
    @Autowired ApplicationProfileService applicationService;
    @Autowired ApplicationProfileRepository profiles;
    @Autowired ProfileRubricSyncService rubricSync;
    @Autowired JwtService jwt;
    @Autowired EvidenceJson json;
    @Autowired JdbcClient jdbc;
    private final HttpClient http = HttpClient.newHttpClient();
    private User owner;
    private User stranger;
    private Resume resume;
    private JobDescription jd;
    private UUID profileId;
    private UUID sessionId;

    @BeforeEach void seedProfile() {
        owner = user();
        stranger = user();
        resume = resumes.save(Resume.builder().id(UUID.randomUUID()).userId(owner.getId()).fileName("cv.pdf")
                .rawText("CV baseline").createdAt(Instant.now()).build());
        jd = descriptions.save(JobDescription.builder().id(UUID.randomUUID()).userId(owner.getId()).title("Backend")
                .rawText("JD baseline").createdAt(Instant.now()).build());
        UUID draftId = UUID.randomUUID();
        var draft = new ApplicationProfile();
        draft.setId(draftId);
        draft.setUserId(owner.getId());
        draft.setStatus(ApplicationProfile.STATUS_DRAFT);
        draft.setTitle("Backend");
        draft.setRoleTitle("Backend");
        draft.setResume(resume);
        draft.setJobDescription(jd);
        draft.setInputKey("fixture");
        draft.setGapReportJson("{}");
        draft.setAnalyzedAt(Instant.now());
        profiles.saveAndFlush(draft);
        rubricSync.syncSkills(draftId, json.read("""
                [{"jd_skill_id":"sql","semantic_alignment":"MISSING","job_tasks":[],"jd_evidence_spans":[],"importance_weight":1},
                 {"jd_skill_id":"java","semantic_alignment":"MISSING","job_tasks":[],"jd_evidence_spans":[],"importance_weight":1}]
                """));
        var activated = applicationService.activate(owner, draftId, new ApplicationProfileService.Activate("Backend", null));
        profileId = activated.id();
        sessionId = activated.attempts().getFirst().id();
        var profile = profiles.findById(profileId).orElseThrow();
        String blueprint = "{\"objectives\":[" + OBJECTIVE + "]}";
        profile.setBlueprintJson(blueprint);
        profiles.save(profile);
        rubricSync.syncBlueprint(profileId, json.read(blueprint));
    }

    @AfterEach void cleanFixture() {
        sessions.deleteAll(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profileId));
        profiles.deleteById(profileId);
        resumes.deleteById(resume.getId());
        descriptions.deleteById(jd.getId());
        users.deleteAll(java.util.List.of(owner, stranger));
    }

    @Test void ownerCanManageTasksChecklistLinksAndFilesWithPersistentProgress() throws Exception {
        assertThat(send("GET", "", null, null).statusCode()).isEqualTo(401);
        assertThat(send("GET", "", stranger, null).statusCode()).isEqualTo(403);
        var empty = body(send("GET", "", owner, null), 200);
        assertThat(empty.at("/plan/id").isNull()).isTrue();
        assertThat(empty.at("/plan/targetCompletionPercent").asInt()).isEqualTo(80);
        assertThat(empty.at("/progress/percent").isNull()).isTrue();

        body(send("POST", "/tasks", owner, task("unknown-skill", "TODO")), 400);
        body(send("POST", "/tasks", owner, task("sql", "InProg")), 400);
        assertThat(body(send("GET", "", owner, null), 200).at("/plan/id").isNull()).isTrue();
        long taskId = body(send("POST", "/tasks", owner, task("sql", "TODO")), 201).path("id").asLong();
        long otherId = body(send("POST", "/tasks", owner, task(null, "TODO")), 201).path("id").asLong();
        String task = "/tasks/" + taskId;
        assertThat(send("PUT", task, stranger, task("sql", "DONE")).statusCode()).isEqualTo(403);
        var checklist = body(send("POST", task + "/checklist", owner, Map.of("content", "Read EXPLAIN")), 201);
        long itemId = checklist.path("id").asLong();
        String item = task + "/checklist/" + itemId;
        assertThat(body(send("PUT", item, owner, Map.of("content", "Read EXPLAIN", "isCompleted", true)), 200)
                .path("completedAt").isTextual()).isTrue();
        assertThat(body(send("GET", "", owner, null), 200).at("/progress/percent").asInt()).isZero();
        assertThat(send("DELETE", "/tasks/" + otherId + "/checklist/" + itemId, owner, null).statusCode()).isEqualTo(404);

        body(send("POST", task + "/resources", owner, Map.of("title", "Invalid", "url", "javascript:alert(1)")), 400);
        var link = body(send("POST", task + "/resources", owner, Map.of("title", "Docs", "url", "https://example.org/docs")), 201);
        String linkPath = task + "/resources/" + link.path("id").asLong();
        assertThat(body(send("PUT", linkPath, owner, Map.of("title", "Updated docs", "url", "https://example.org/sql")), 200)
                .path("url").asText()).endsWith("/sql");
        assertThat(send("DELETE", linkPath, owner, null).statusCode()).isEqualTo(204);

        String multipart = "--fixture\r\nContent-Disposition: form-data; name=\"file\"; filename=\"notes.txt\"\r\n"
                + "Content-Type: text/plain\r\n\r\nSQL notes\r\n--fixture--\r\n";
        var resource = body(http.send(request(task + "/resources/upload", owner)
                        .header("Content-Type", "multipart/form-data; boundary=fixture")
                        .POST(HttpRequest.BodyPublishers.ofString(multipart)).build(), HttpResponse.BodyHandlers.ofString()), 201);
        String filePath = task + "/resources/" + resource.path("id").asLong() + "/file";
        assertThat(send("GET", filePath, stranger, null).statusCode()).isEqualTo(403);
        var file = send("GET", filePath, owner, null);
        assertThat(file.statusCode()).isEqualTo(200);
        assertThat(file.body()).isEqualTo("SQL notes");
        assertThat(file.headers().firstValue("Content-Disposition")).hasValueSatisfying(value -> assertThat(value).startsWith("attachment"));

        assertThat(body(send("PUT", task, owner, task("sql", "IN_PROGRESS")), 200).path("completedAt").isNull()).isTrue();
        var finished = body(send("PUT", task, owner, task("sql", "DONE")), 200);
        assertThat(finished.path("completedAt").isTextual()).isTrue();
        var plan = body(send("GET", "", owner, null), 200);
        assertThat(plan.at("/tasks/0/task/notes").asText()).isEqualTo("Review the execution plan");
        assertThat(plan.at("/tasks/0/checklist/0/isCompleted").asBoolean()).isTrue();
        assertThat(plan.at("/tasks/0/resources/0/fileName").asText()).isEqualTo("notes.txt");
        assertThat(plan.at("/progress/percent").asInt()).isEqualTo(50);
        assertThat(plan.at("/progress/meetsTarget").asBoolean()).isFalse();
        assertThat(body(send("PUT", "", owner, Map.of("title", "SQL plan", "targetCompletionPercent", 50,
                "targetDate", "2027-01-01")), 200).at("/progress/meetsTarget").asBoolean()).isTrue();
        assertThat(body(send("PUT", task, owner, task("sql", "TODO")), 200).path("completedAt").isNull()).isTrue();
        assertThat(send("DELETE", task, owner, null).statusCode()).isEqualTo(204);
        assertThat(send("GET", filePath, owner, null).statusCode()).isEqualTo(404);
        assertThat(jdbc.sql("SELECT count(*) FROM study_task_checklist_items WHERE task_id = :id")
                .param("id", taskId).query(Long.class).single()).isZero();
    }

    @Test void knowledgeGapsOnlyUseFinalizedInterviewEvidence() throws Exception {
        String path = "/knowledge-gaps";
        assertThat(send("GET", path, stranger, null).statusCode()).isEqualTo(403);
        var baseline = body(send("GET", path, owner, null), 200);
        assertThat(baseline.path("weak")).isEmpty();
        assertThat(baseline.has("reportWeaknesses")).isFalse();
        assertThat(baseline.path("notAssessedSkillIds").toString()).isEqualTo("[\"sql\",\"java\"]");
        var plan = Map.of("title", "Interview practice", "targetCompletionPercent", 80, "sourceSessionId", sessionId.toString());
        body(send("PUT", "", owner, plan), 400);

        saveInterview(false);
        var running = body(send("GET", path, owner, null), 200);
        assertThat(running.path("weak")).isEmpty();
        assertThat(running.path("objectiveSuggestions")).isEmpty();
        saveInterview(true);
        var result = body(send("GET", path, owner, null), 200);
        assertThat(result.path("completedAttempts").asInt()).isEqualTo(1);
        assertThat(result.path("weak").size()).isEqualTo(1);
        assertThat(result.at("/weak/0/skillId").asText()).isEqualTo("sql");
        var evidence = result.at("/weak/0/objectives/0/criteria/0/evidence/0");
        assertThat(evidence.at("/source/sessionId").asText()).isEqualTo(sessionId.toString());
        assertThat(evidence.path("rationale").asText()).isEqualTo("Cannot explain the execution plan");
        assertThat(result.at("/objectiveSuggestions/0/criteria/0/kind").asText()).isEqualTo("REVIEW");
        assertThat(result.path("notAssessedSkillIds").toString()).isEqualTo("[\"java\"]");
        assertThat(body(send("PUT", "", owner, plan), 200).at("/plan/sourceSessionId").asText()).isEqualTo(sessionId.toString());
        body(send("PUT", "", owner, Map.of("title", "SQL plan", "targetCompletionPercent", 80,
                "sourceSessionId", UUID.randomUUID().toString())), 400);
    }

    @ParameterizedTest
    @ValueSource(strings = {"ready", "checklist item remaining", "child task remaining"})
    void confirmsCriterionAndClosesOnlyReadyStudyTask(String scenario) throws Exception {
        saveInterview(true);
        var gaps = body(send("GET", "/knowledge-gaps", owner, null), 200);
        assertThat(gaps.at("/objectiveSuggestions/0/objectiveId").asText()).isEqualTo("sql-task");
        assertThat(gaps.at("/objectiveSuggestions/0/criteria/0/kind").asText()).isEqualTo("REVIEW");
        assertThat(gaps.at("/objectiveSuggestions/0/criteria/0").has("selectedByDefault")).isFalse();
        assertThat(gaps.at("/objectiveSuggestions/0/criteria/0").has("reason")).isFalse();
        assertThat(gaps.at("/objectiveSuggestions/0/criteria/0").has("essential")).isFalse();
        assertThat(gaps.at("/objectiveSuggestions/0").has("assessment")).isFalse();
        var input = new java.util.HashMap<String, Object>();
        input.put("title", "Luyện đọc execution plan"); input.put("skillId", "sql"); input.put("status", "TODO");
        input.put("gapOrigin", Map.of("skillId", "sql", "objectiveId", "sql-task", "sessionId", sessionId.toString(), "attemptNumber", 1));
        input.put("checklist", java.util.List.of(Map.of("content", "Giải thích execution plan", "sourceCriterionId", "sql-c1",
                "sourceSessionId", sessionId.toString(), "sourceAttemptNumber", 1)));
        var task = body(send("POST", "/tasks", owner, input), 201);
        assertThat(task.path("gapSourceObjectiveId").asText()).isEqualTo("sql-task");
        var item = body(send("GET", "", owner, null), 200).at("/tasks/0/checklist/0");
        assertThat(item.path("sourceCriterionId").asText()).isEqualTo("sql-c1");
        assertThat(item.path("sourceSessionId").asText()).isEqualTo(sessionId.toString());
        var path = "/tasks/" + task.path("id").asLong() + "/checklist/" + item.path("id").asLong();
        var confirmPath = path + "/recheck/confirm";
        var taskPath = "/tasks/" + task.path("id").asLong();
        if ("checklist item remaining".equals(scenario)) {
            body(send("POST", taskPath + "/checklist", owner, Map.of("content", "Ôn lại ví dụ", "sortOrder", 1)), 201);
        } else if ("child task remaining".equals(scenario)) {
            body(send("POST", "/tasks", owner, Map.of("title", "Đầu việc con", "status", "TODO",
                    "parentTaskId", task.path("id").asLong(), "sortOrder", 1)), 201);
        }
        body(send("PUT", taskPath, owner, Map.of("title", "SQL", "skillId", "sql", "status", "DONE")), 422);
        body(send("POST", confirmPath, owner, Map.of("sessionId", sessionId.toString())), 409);
        var preview = body(send("GET", path + "/recheck", owner, null), 200);
        assertThat(preview.path("description").asText()).isEqualTo("Inspect execution plan");
        assertThat(preview.path("goal").asText()).isEqualTo("Explain the plan and the chosen index");
        assertThat(preview.at("/before/turns/0/answer").asText()).isEqualTo("I do not know");
        assertThat(send("GET", path + "/recheck", stranger, null).statusCode()).isEqualTo(403);
        body(send("PUT", "", owner, Map.of("title", "Plan", "targetCompletionPercent", 80, "sourceSessionId", sessionId.toString())), 200);
        var later = applicationService.newAttempt(profileId, owner);
        var recheck = sessions.findById(later.id()).orElseThrow();
        recheck.setStateVersion(2L);
        recheck.setStatus(SessionStatus.COMPLETED);
        recheck.setEndedAt(Instant.now());
        recheck.setConfigJson(json.tree(Map.of("recheck", Map.of("taskId", task.get("id"), "checklistItemId", item.get("id")))).toString());
        var sourceSession = sessions.findById(sessionId).orElseThrow();
        var snapshot = (com.fasterxml.jackson.databind.node.ObjectNode) json.read(sourceSession.getSnapshotJson());
        snapshot.putObject("recheck_target").put("source_session_id", sessionId.toString()).put("objective_id", "sql-task").put("criterion_id", "sql-c1");
        ((com.fasterxml.jackson.databind.node.ObjectNode) snapshot.at("/turns/0")).put("answer", "EXPLAIN ANALYZE");
        recheck.setSnapshotJson(snapshot.toString());
        recheck.setPublicJson(json.tree(Map.of("is_finished", true, "report", Map.of("objectives", java.util.List.of(
                Map.of("objective_id", "sql-task", "criteria", java.util.List.of(Map.of("criterion_id", "sql-c1",
                        "assessment", "DEMONSTRATED_AT_TARGET"))))))).toString());
        sessions.save(recheck);
        String resultsPath = "/tasks/" + task.path("id").asLong() + "/rechecks";
        var comparison = body(send("GET", resultsPath, owner, null), 200);
        assertThat(comparison.at("/0/before/turns/0/answer").asText()).isEqualTo("I do not know");
        assertThat(comparison.at("/0/after/turns/0/answer").asText()).isEqualTo("EXPLAIN ANALYZE");
        assertThat(comparison.at("/0/after/assessment").asText()).isEqualTo("DEMONSTRATED_AT_TARGET");
        assertThat(send("GET", resultsPath, stranger, null).statusCode()).isEqualTo(403);
        assertThat(body(send("GET", "", owner, null), 200).at("/tasks/0/checklist/0/isCompleted").asBoolean()).isFalse();
        assertThat(send("POST", confirmPath, stranger, Map.of("sessionId", later.id().toString())).statusCode()).isEqualTo(403);
        String passingReport = recheck.getPublicJson();
        recheck.setPublicJson(passingReport.replace("DEMONSTRATED_AT_TARGET", "DEMONSTRATED_BELOW_TARGET"));
        sessions.save(recheck);
        body(send("POST", confirmPath, owner, Map.of("sessionId", later.id().toString())), 422);
        recheck.setPublicJson(passingReport);
        sessions.save(recheck);
        body(send("PUT", path, owner, Map.of("content", "Nội dung đã sửa", "isCompleted", false)), 200);
        var confirmed = body(send("POST", confirmPath, owner, Map.of("sessionId", later.id().toString())), 200);
        assertThat(confirmed.path("content").asText()).isEqualTo("Nội dung đã sửa");
        assertThat(confirmed.path("isCompleted").asBoolean()).isTrue();
        var confirmedPlan = body(send("GET", "", owner, null), 200);
        boolean ready = "ready".equals(scenario);
        assertThat(confirmedPlan.at("/tasks/0/task/status").asText()).isEqualTo(ready ? "DONE" : "TODO");
        assertThat(confirmedPlan.at("/tasks/0/task/completedAt").isTextual()).isEqualTo(ready);
        assertThat(confirmedPlan.at("/progress/done").asInt()).isEqualTo(ready ? 1 : 0);
        if (ready) {
            body(send("PUT", taskPath, owner, Map.of("title", "SQL", "skillId", "sql", "status", "IN_PROGRESS")), 200);
        }
        assertThat(body(send("POST", confirmPath, owner, Map.of("sessionId", later.id().toString())), 200)
                .path("completedAt").asText()).isEqualTo(confirmed.path("completedAt").asText());
        var reloaded = body(send("GET", "", owner, null), 200);
        assertThat(reloaded.at("/tasks/0/task/status").asText()).isEqualTo(ready ? "IN_PROGRESS" : "TODO");
        assertThat(reloaded.at("/tasks/0/checklist/0/sourceCriterionId").asText()).isEqualTo("sql-c1");
        input.put("checklist", java.util.List.of(Map.of("content", "Invalid criterion", "sourceCriterionId", "foreign")));
        body(send("POST", "/tasks", owner, input), 400);
        input.put("checklist", java.util.List.of(Map.of("content", "Invalid source", "sourceCriterionId", "sql-c1", "sourceSessionId", UUID.randomUUID().toString())));
        body(send("POST", "/tasks", owner, input), 400);
        input.put("gapOrigin", Map.of("skillId", "sql", "objectiveId", "foreign"));
        body(send("POST", "/tasks", owner, input), 400);
        var profile = profiles.findById(profileId).orElseThrow();
        String updatedBlueprint = profile.getBlueprintJson().replace("sql-v1", "sql-v2");
        profile.setBlueprintJson(updatedBlueprint);
        profiles.save(profile);
        rubricSync.syncBlueprint(profileId, json.read(updatedBlueprint));
        assertThat(send("GET", path + "/recheck", owner, null).statusCode()).isEqualTo(409);
    }

    @Test void simultaneousFirstTasksShareOneActivePlan() throws Exception {
        var request = request("/tasks", owner).header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(json.tree(task(null, "TODO")).toString())).build();
        var first = http.sendAsync(request, HttpResponse.BodyHandlers.ofString());
        var second = http.sendAsync(request, HttpResponse.BodyHandlers.ofString());
        CompletableFuture.allOf(first, second).join();
        var firstTask = body(first.join(), 201);
        var secondTask = body(second.join(), 201);
        assertThat(firstTask.path("planId").asLong()).isEqualTo(secondTask.path("planId").asLong());
        assertThat(firstTask.path("id").asLong()).isNotEqualTo(secondTask.path("id").asLong());
        assertThat(body(send("GET", "", owner, null), 200).at("/progress/total").asInt()).isEqualTo(2);
    }

    @Test void taskCreationPersistsInitialDetailsAndListProgressIsScopedToOwner() throws Exception {
        var input = new java.util.HashMap<String, Object>(task("sql", "DONE"));
        input.put("checklist", java.util.List.of(Map.of("content", "Read the query plan", "sortOrder", 0)));
        input.put("resource", Map.of("title", "SQL guide", "url", "javascript:alert(1)"));
        body(send("POST", "/tasks", owner, input), 400);
        assertThat(body(send("GET", "", owner, null), 200).at("/plan/id").isNull()).isTrue();

        input.put("resource", Map.of("title", "SQL guide", "url", "https://example.org/sql"));
        body(send("POST", "/tasks", owner, input), 201);
        var plan = body(send("GET", "", owner, null), 200);
        assertThat(plan.at("/tasks/0/checklist/0/content").asText()).isEqualTo("Read the query plan");
        assertThat(plan.at("/tasks/0/resources/0/title").asText()).isEqualTo("SQL guide");
        var summary = body(sendProgress(owner), 200);
        assertThat(summary.at("/0/applicationProfileId").asText()).isEqualTo(profileId.toString());
        assertThat(summary.at("/0/progress/percent").asInt()).isEqualTo(100);
        assertThat(body(sendProgress(stranger), 200)).isEmpty();
    }

    @Test void movingTasksPersistsOrderAndStatus() throws Exception {
        long first = body(send("POST", "/tasks", owner, task("sql", "TODO")), 201).path("id").asLong();
        long second = body(send("POST", "/tasks", owner, task("sql", "TODO")), 201).path("id").asLong();
        String position = "/tasks/" + second + "/position";
        assertThat(send("PUT", position, owner, Map.of("status", "TODO", "beforeTaskId", first)).statusCode()).isEqualTo(204);
        var ordered = body(send("GET", "", owner, null), 200);
        assertThat(ordered.at("/tasks/0/task/id").asLong()).isEqualTo(second);
        assertThat(ordered.at("/tasks/1/task/id").asLong()).isEqualTo(first);

        body(send("PUT", position, owner, Map.of("status", "DONE", "beforeTaskId", first)), 404);
        assertThat(send("PUT", position, owner, Map.of("status", "DONE")).statusCode()).isEqualTo(204);
        var finished = body(send("GET", "", owner, null), 200);
        assertThat(finished.at("/progress/done").asInt()).isEqualTo(1);
        assertThat(finished.at("/tasks/0/task/completedAt").isTextual()).isTrue();
    }

    @Test void childTasksKeepTheirParentAndSurviveParentDeletion() throws Exception {
        long parentId = body(send("POST", "/tasks", owner, task("sql", "TODO")), 201).path("id").asLong();
        var input = new java.util.HashMap<String, Object>(task("sql", "TODO"));
        input.put("parentTaskId", Long.MAX_VALUE);
        body(send("POST", "/tasks", owner, input), 404);
        input.put("parentTaskId", parentId);
        var child = body(send("POST", "/tasks", owner, input), 201);
        assertThat(child.path("parentTaskId").asLong()).isEqualTo(parentId);
        String childPath = "/tasks/" + child.path("id").asLong();
        assertThat(body(send("PUT", childPath, owner, task("sql", "DONE")), 200)
                .path("parentTaskId").asLong()).isEqualTo(parentId);
        assertThat(body(send("GET", "", owner, null), 200).at("/tasks/1/task/parentTaskId").asLong()).isEqualTo(parentId);

        assertThat(send("DELETE", "/tasks/" + parentId, owner, null).statusCode()).isEqualTo(204);
        var remaining = body(send("GET", "", owner, null), 200);
        assertThat(remaining.at("/tasks/0/task/id").asLong()).isEqualTo(child.path("id").asLong());
        assertThat(remaining.at("/tasks/0/task/parentTaskId").isNull()).isTrue();
    }

    private void saveInterview(boolean finished) {
        String snapshot = """
                {"is_finished":%s,
                 "turns":[{"turn_id":"sql-turn","objective_id":"sql-task","answer":"I do not know",
                   "question":{"text":"How do you inspect a slow SQL query?","criterion_ids":["sql-c1"],"evidence_scope":"query-A"}}],
                 "objectives":{"sql-task":{
                   "objective":%s,"assessment":"DEMONSTRATED_BELOW_TARGET","lifecycle":"CLOSED","turns_spent":1,
                   "contradictions":[],
                   "evidence_history":[{"turn_id":"sql-turn","criterion_id":"sql-c1","independent":true,
                     "question_depth":3,"evidence_scope":"slow-query-a","observation":"CONTRADICTS",
                     "performance":"BELOW","response_excerpt":"I do not know","rationale":"Cannot explain the execution plan"}]
                 }}}
                """.formatted(finished, OBJECTIVE);
        var publicState = (com.fasterxml.jackson.databind.node.ObjectNode) json.read(snapshot);
        publicState.set("report", json.read("""
                {"objectives":[{"skill_id":"sql","assessment":"DEMONSTRATED_BELOW_TARGET",
                    "weaknesses":["Needs practice interpreting an execution plan","Needs practice interpreting an execution plan"]}]}
                """));
        var session = sessions.findById(sessionId).orElseThrow();
        session.setStateVersion(finished ? 2L : 1L);
        session.setConfigJson("{}");
        session.setSnapshotJson(snapshot);
        session.setPublicJson(publicState.toString());
        session.setStatus(finished ? SessionStatus.COMPLETED : SessionStatus.IN_PROGRESS);
        session.setEndedAt(finished ? Instant.now() : null);
        sessions.save(session);
    }

    private User user() {
        return users.save(User.builder().username("Study test").email(UUID.randomUUID() + "@test.local")
                .password("test").role(Role.USER).build());
    }

    private HttpRequest.Builder request(String suffix, User user) {
        var request = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port
                + "/api/v1/application-profiles/" + profileId + "/study-plan" + suffix)).timeout(Duration.ofSeconds(15));
        return user == null ? request : request.header("Authorization", "Bearer " + jwt.generateToken(user));
    }

    private HttpResponse<String> sendProgress(User user) throws Exception {
        var url = URI.create("http://127.0.0.1:" + port + "/api/v1/application-profiles/study-plan-progress");
        var request = HttpRequest.newBuilder(url).timeout(Duration.ofSeconds(15))
                .header("Authorization", "Bearer " + jwt.generateToken(user)).GET().build();
        return http.send(request, HttpResponse.BodyHandlers.ofString());
    }

    private HttpResponse<String> send(String method, String suffix, User user, Object payload) throws Exception {
        var request = request(suffix, user);
        if (payload != null) request.header("Content-Type", "application/json");
        return http.send(request.method(method, payload == null ? HttpRequest.BodyPublishers.noBody()
                : HttpRequest.BodyPublishers.ofString(json.tree(payload).toString())).build(), HttpResponse.BodyHandlers.ofString());
    }

    private JsonNode body(HttpResponse<String> response, int status) {
        assertThat(response.statusCode()).as("response: %s", response.body()).isEqualTo(status);
        return json.read(response.body());
    }

    private Map<String, String> task(String skill, String status) {
        var task = new java.util.HashMap<>(Map.of("title", "Explain SQL", "notes", "Review the execution plan", "status", status));
        if (skill != null) task.put("skillId", skill);
        return task;
    }
}
