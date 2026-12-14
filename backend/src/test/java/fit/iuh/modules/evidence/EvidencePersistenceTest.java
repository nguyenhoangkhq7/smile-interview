package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.auth.entity.Role;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.auth.repository.UserRepository;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.SessionRepository;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicReference;
import static org.assertj.core.api.Assertions.*;

/** Requires a disposable PostgreSQL database; see scripts/verify-evidence-backend.ps1. */
@SpringBootTest
class EvidencePersistenceTest {
    @Autowired private EvidenceStore store;
    @Autowired private EvidenceJson json;
    @Autowired private UserRepository users;
    @Autowired private SessionRepository sessions;
    @Autowired private InterviewCommandRepository commands;
    @Autowired private InterviewTurnRepository turns;
    @Autowired private InterviewEvidenceRepository evidence;
    @Autowired private InterviewObjectiveAssessmentRepository assessments;
    @Autowired private fit.iuh.config.AppProperties properties;
    @Autowired private org.springframework.web.servlet.mvc.method.annotation.RequestMappingHandlerAdapter mvc;
    @Autowired private PlatformTransactionManager transactions;
    private User owner;
    private UUID sessionId;

    @BeforeEach void createSession() {
        owner = users.save(User.builder().username("Evidence test").email(UUID.randomUUID() + "@test.local")
                .password("test").role(Role.USER).build());
        sessionId = UUID.randomUUID();
        sessions.save(Session.builder().id(sessionId).userId(owner.getId())
                .status(SessionStatus.NOT_STARTED).createdAt(Instant.now()).build());
        store.commit(input(0, null));
    }

    @AfterEach void removeSession() {
        if (sessions.existsById(sessionId)) sessions.deleteById(sessionId);
        if (owner != null && users.existsById(owner.getId())) users.deleteById(owner.getId());
    }

    private EvidenceStore.Commit input(long version, UUID requestId) {
        return input(version, requestId, "hash");
    }

    private EvidenceStore.Commit input(long version, UUID requestId, String requestHash) {
        var visible = json.tree(Map.of("schema_version", 2, "session_id", sessionId.toString(),
                "state_version", version + 1, "is_finished", false, "turns", java.util.List.of(),
                "pending_turn", Map.of("turn_id", "turn-1", "objective_id", "obj-1", "question", "Explain the query"),
                "report", Map.of("objectives", java.util.List.of(Map.of("objective_id", "obj-1", "skill_id", "sql")))));
        return new EvidenceStore.Commit(sessionId, version, requestId, requestHash, json.read("{}"),
                json.tree(Map.of("snapshot", visible, "public", visible)));
    }

    @Test void persistsObservedDifficultyAndRoleIndependentlyOfBlueprintTarget() throws Exception {
        var bp = json.read(java.nio.file.Files.readString(java.nio.file.Path.of(
                "..", "tests", "fixtures", "interview", "calibrated_v1.json")));
        var id = UUID.randomUUID();
        sessions.save(Session.builder().id(id).userId(owner.getId())
                .status(SessionStatus.NOT_STARTED).createdAt(Instant.now()).build());
        try {
            var snapshot = json.read("""
                    {"schema_version":2,"state_version":1,"calibration_version":"v1","is_finished":false,
                     "objectives":{"java-task":{"assessment":"INSUFFICIENT_EVIDENCE","evidence_history":[{
                       "turn_id":"diagnosis","criterion_id":"java-c1","question_depth":3,"question_difficulty":4,
                       "variant_id":"given","evidence_role":"DIAGNOSTIC","observation":"SUPPORTS","performance":"AT_TARGET",
                       "independent":true,"evidence_scope":"counter","response_excerpt":"Two writes"}]}},
                     "turns":[{"turn_id":"diagnosis","objective_id":"java-task","skill_id":"java","action":"SIMPLIFY",
                       "mode":"DEBUGGING","question_depth":3,"question_difficulty":4,"variant_id":"given",
                       "evidence_role":"DIAGNOSTIC","answer":"Two writes","question":{"text":"Which write replaced the update?",
                         "criterion_ids":["java-c1"],"evidence_scope":"counter"}}]}
                    """);
            var root = (com.fasterxml.jackson.databind.node.ObjectNode) snapshot;
            root.put("session_id", id.toString());
            root.set("seniority", bp.get("seniority"));
            root.set("blueprint_seniority", bp.get("seniority"));
            root.withObject("/objectives/java-task").set("objective", bp.at("/objectives/0"));
            var visible = json.tree(Map.of("session_id", id.toString(), "state_version", 1, "schema_version", 2));
            store.commit(new EvidenceStore.Commit(id, 0, null, null, json.read("{}"),
                    json.tree(Map.of("snapshot", root, "public", visible))));
            var turn = turns.findBySessionIdOrderByTurnIndexAscCreatedAtAsc(id).getFirst();
            var row = evidence.findByTurnIdIn(java.util.List.of(turn.getId())).getFirst();
            assertThat(turn.getQuestionDifficulty()).isEqualTo((short) 4);
            assertThat(row.getQuestionDifficulty()).isEqualTo(turn.getQuestionDifficulty());
            assertThat(row.getQuestionDepth()).isEqualTo(turn.getQuestionDepth());
            assertThat(row.getVariantId()).isEqualTo("given");
            assertThat(row.getEvidenceRole()).isEqualTo("DIAGNOSTIC");
            assertThat(json.read(sessions.findById(id).orElseThrow().getSnapshotJson())).isEqualTo(root);
        } finally {
            sessions.deleteById(id);
        }
    }

    @Test void snapshotAndReceiptSurviveSeparateTransactions() {
        var command = input(1, UUID.randomUUID());
        JsonNode response = store.commit(command);
        assertThat(store.commit(command)).isEqualTo(response);
        assertThat(sessions.findById(sessionId).orElseThrow().getStateVersion()).isEqualTo(2);
        assertThat(commands.findBySessionIdAndRequestId(sessionId, command.requestId())).isPresent();
        assertThat(turns.findBySessionIdOrderByTurnIndexAscCreatedAtAsc(sessionId)).hasSize(1);
        assertThat(assessments.findBySessionId(sessionId)).hasSize(1);
        JsonNode newer = store.commit(input(2, UUID.randomUUID()));
        assertThat(newer.path("state_version").asLong()).isEqualTo(3);
        assertThat(store.commit(command)).isEqualTo(response);
        assertThat(json.read(sessions.findById(sessionId).orElseThrow().getPublicJson())).isEqualTo(newer);
    }

    @Test void acceptedAnswerSurvivesReloadRetryAndAnExpiredWorkerLease() {
        var received = Instant.now();
        deadline(received.plusSeconds(5));
        var answer = new EvidenceDtos.Answer(UUID.randomUUID(), "turn-1", 1, "saved answer");
        var ack = store.acceptAnswer(sessionId, answer, received);
        assertThat(ack.path("submission").path("status").asText()).isEqualTo("QUEUED");
        assertThat(ack.path("submission").path("turn").path("turn_id").asText()).isEqualTo("turn-1");
        assertThat(ack.path("paused_remaining_seconds").asDouble()).isEqualTo(5.0);
        assertThat(json.read(sessions.findById(sessionId).orElseThrow().getPublicJson())).isEqualTo(ack);
        assertThat(store.acceptAnswer(sessionId, answer, received.plusSeconds(20))).isEqualTo(ack);
        assertThatThrownBy(() -> store.acceptAnswer(sessionId,
                new EvidenceDtos.Answer(UUID.randomUUID(), "turn-1", 1, "different"), received))
                .isInstanceOf(ResponseStatusException.class);
        var first = store.claimAnswer(java.time.Duration.ZERO);
        var second = store.claimAnswer(java.time.Duration.ofMinutes(1));
        assertThat(second.payload().path("candidate_response").asText()).isEqualTo("saved answer");
        assertThat(second.payload().path("received_at").asText()).isEqualTo(received.toString());
        assertThat(second.payload().has("turn")).isFalse();
        assertThat(second.attempt()).isEqualTo(2);
        assertThat(store.claimAnswer(java.time.Duration.ofMinutes(1))).isNull();
        var transition = input(2, null).result();
        store.completeGrading(first, transition);
        assertThat(sessions.findById(sessionId).orElseThrow().getStateVersion()).isEqualTo(2);
        store.completeGrading(second, transition);
        assertThat(sessions.findById(sessionId).orElseThrow().getStateVersion()).isEqualTo(3);
        assertThat(store.acceptAnswer(sessionId, answer, received).hasNonNull("submission")).isFalse();
    }

    @Test void gradingLeaseIsCommittedWhenClaimedAfterAnswerCommit() {
        var received = Instant.now();
        deadline(received.plusSeconds(60));
        var lease = Duration.ofMinutes(1);
        var job = new AtomicReference<EvidenceStore.GradingJob>();
        new TransactionTemplate(transactions).executeWithoutResult(status -> {
            store.acceptAnswer(sessionId, new EvidenceDtos.Answer(UUID.randomUUID(), "turn-1", 1, "saved answer"), received);
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override public void afterCommit() { job.set(store.claimAnswer(lease)); }
            });
        });

        assertThat(job.get()).isNotNull();
        assertThat(job.get().attempt()).isEqualTo(1);
        var session = sessions.findById(sessionId).orElseThrow();
        assertThat(session.getGradingAttempt()).isEqualTo(1);
        assertThat(session.getGradingDueAt()).isAfter(received);
        assertThat(store.claimAnswer(lease)).isNull();
    }

    @Test void threeExpiredWorkerLeasesLeaveTheOriginalAnswerAvailableForManualRetry() {
        var received = Instant.now();
        deadline(received.plusSeconds(10));
        store.acceptAnswer(sessionId, new EvidenceDtos.Answer(UUID.randomUUID(), "turn-1", 1, "saved answer"), received);
        var lease = java.time.Duration.ZERO;
        assertThat(store.claimAnswer(lease).attempt()).isEqualTo(1);
        assertThat(store.claimAnswer(lease).attempt()).isEqualTo(2);
        var last = store.claimAnswer(lease);
        assertThat(last.attempt()).isEqualTo(3);
        assertThat(store.claimAnswer(lease)).isNull();

        store.completeGrading(last, input(2, null).result());
        var session = sessions.findById(sessionId).orElseThrow();
        assertThat(session.getGradingDueAt()).isNull();
        assertThat(session.getGradingAttempt()).isEqualTo(3);
        var submission = json.read(session.getPublicJson()).path("submission");
        assertThat(submission.path("status").asText()).isEqualTo("FAILED");
        assertThat(submission.path("candidate_response").asText()).isEqualTo("saved answer");
        assertThat(submission.path("received_at").asText()).isEqualTo(received.toString());
    }

    private void deadline(Instant at) {
        var session = sessions.findById(sessionId).orElseThrow();
        var snapshot = (com.fasterxml.jackson.databind.node.ObjectNode) json.read(session.getSnapshotJson());
        snapshot.put("deadline_at", at.toString());
        sessions.storePayloads(sessionId, snapshot.toString(), null);
    }

    @Test
    @org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable(named = "OUTAGE_TEST_PYTHON", matches = ".+")
    @org.junit.jupiter.api.Timeout(90)
    void providerOutageAcrossFastApiWorkerAndPostgres() throws Exception {
        var builder = new ProcessBuilder(System.getenv("OUTAGE_TEST_PYTHON"), "-B", "-u", "-X", "utf8",
                "tests_adaptive_questioning/test_provider_outage.py");
        builder.directory(new java.io.File("../ai-service"));
        builder.environment().put("PYTHONPATH", ".");
        builder.redirectError(ProcessBuilder.Redirect.INHERIT);
        var process = builder.start();
        var id = UUID.randomUUID();
        sessions.save(Session.builder().id(id).userId(owner.getId())
                .status(SessionStatus.NOT_STARTED).createdAt(Instant.now()).build());
        var ai = org.mockito.Mockito.mock(EvidenceAiClient.class);
        var worker = new InterviewGradingWorker(store, ai, properties);
        try (var writer = process.outputWriter(java.nio.charset.StandardCharsets.UTF_8);
             var reader = process.inputReader(java.nio.charset.StandardCharsets.UTF_8)) {
            org.mockito.Mockito.when(ai.compute(org.mockito.ArgumentMatchers.anyString(), org.mockito.ArgumentMatchers.any()))
                    .thenAnswer(call -> {
                        writer.write(json.tree(call.getArguments()).toString());
                        writer.newLine();
                        writer.flush();
                        return json.read(reader.readLine());
                    });
            var config = json.tree(Map.of("max_questions", 2));
            var start = ai.compute("start", Map.of("session_id", id.toString(), "config", config));
            var view = store.commit(new EvidenceStore.Commit(id, 0, null, null, config, start));
            for (int i = 0; i < 2; i++) {
                long version = view.path("state_version").asLong();
                var command = new EvidenceDtos.Answer(UUID.randomUUID(), view.at("/pending_turn/turn_id").asText(),
                        version, "Câu trả lời " + i);
                store.acceptAnswer(id, command, Instant.now());
                worker.poll();
                org.awaitility.Awaitility.await().atMost(Duration.ofSeconds(10)).untilAsserted(() ->
                        assertThat(sessions.findById(id).orElseThrow().getStateVersion()).isEqualTo(version + 2));
                view = store.acceptAnswer(id, command, Instant.now());
                assertThat(view.path("pending_evaluations").asInt()).isEqualTo(i + 1);
                if (i == 0) {
                    var saved = sessions.findById(id).orElseThrow();
                    var next = ai.compute("next-question", Map.of("snapshot", json.read(saved.getSnapshotJson()),
                            "expected_state_version", saved.getStateVersion()));
                    view = store.commit(new EvidenceStore.Commit(id, saved.getStateVersion(), null, null, config, next));
                }
            }
            var finished = sessions.findById(id).orElseThrow();
            assertThat(finished.getStatus()).isEqualTo(SessionStatus.COMPLETED);
            assertThat(finished.getWeightedReadinessPercent()).isNull();
            assertThat(turns.findBySessionIdOrderByTurnIndexAscCreatedAtAsc(id))
                    .extracting(InterviewTurn::getAnswerText).containsExactly("Câu trả lời 0", "Câu trả lời 1");
            org.awaitility.Awaitility.await().atMost(Duration.ofSeconds(15)).untilAsserted(() -> {
                worker.poll();
                var saved = sessions.findById(id).orElseThrow();
                assertThat(saved.getGradingDueAt()).isNull();
                assertThat(saved.getEndedAt()).isEqualTo(finished.getEndedAt());
                assertThat(saved.getStateVersion()).isEqualTo(finished.getStateVersion() + 2);
                assertThat(json.read(saved.getPublicJson()).path("pending_evaluations").asInt()).isZero();
            });
            var ids = turns.findBySessionIdOrderByTurnIndexAscCreatedAtAsc(id).stream().map(InterviewTurn::getId).toList();
            assertThat(evidence.findByTurnIdIn(ids)).hasSize(2);
        } finally {
            worker.shutdown();
            process.destroy();
            sessions.deleteById(id);
        }
    }

    @Test void workerGradesTheSavedAnswerWithoutAnotherBrowserRequest() {
        var received = Instant.now();
        deadline(received.plusSeconds(60));
        store.acceptAnswer(sessionId, new EvidenceDtos.Answer(UUID.randomUUID(), "turn-1", 1, "my answer"), received);
        var ai = org.mockito.Mockito.mock(EvidenceAiClient.class);
        org.mockito.Mockito.when(ai.compute(org.mockito.ArgumentMatchers.eq("respond"), org.mockito.ArgumentMatchers.any()))
                .thenAnswer(call -> {
                    JsonNode payload = call.getArgument(1);
                    assertThat(payload.path("candidate_response").asText()).isEqualTo("my answer");
                    JsonNode result = input(2, null).result();
                    for (String view : java.util.List.of("snapshot", "public")) {
                        var state = (com.fasterxml.jackson.databind.node.ObjectNode) result.path(view);
                        state.putNull("pending_turn");
                        var turn = state.putArray("turns").addObject();
                        turn.put("turn_id", "turn-1").put("answer", "my answer");
                        if ("snapshot".equals(view)) {
                            state.put("next_question_action", "FOLLOW_UP");
                            turn.putObject("judgment");
                        } else state.put("awaiting_question", true);
                    }
                    return result;
                });
        var worker = new InterviewGradingWorker(store, ai, properties);
        try {
            worker.poll();
            org.awaitility.Awaitility.await().atMost(java.time.Duration.ofSeconds(10)).untilAsserted(() -> {
                var visible = json.read(sessions.findById(sessionId).orElseThrow().getPublicJson());
                assertThat(visible.path("awaiting_question").asBoolean()).isTrue();
                assertThat(visible.hasNonNull("submission")).isFalse();
                assertThat(visible.path("turns").size()).isEqualTo(1);
            });
        } finally { worker.shutdown(); }
    }

    @Test void failedGradingCanRetryOnlyTheSavedAnswerAtTheOriginalTime() {
        var received = Instant.now().minusSeconds(10);
        deadline(received.plusSeconds(5));
        store.acceptAnswer(sessionId, new EvidenceDtos.Answer(UUID.randomUUID(), "turn-1", 1, "original"), received);
        for (int n = 1; n <= 3; n++) {
            var job = store.claimAnswer(java.time.Duration.ofMinutes(1));
            assertThat(job.attempt()).isEqualTo(n);
            store.gradingFailed(job);
            if (n < 3) {
                var session = sessions.findById(sessionId).orElseThrow();
                session.setGradingDueAt(received);
                sessions.saveAndFlush(session);
            }
        }
        var failed = json.read(sessions.findById(sessionId).orElseThrow().getPublicJson());
        assertThat(failed.path("submission").path("status").asText()).isEqualTo("FAILED");
        assertThatThrownBy(() -> store.acceptAnswer(sessionId,
                new EvidenceDtos.Answer(UUID.randomUUID(), "turn-1", 2, "changed"), Instant.now()))
                .isInstanceOf(ResponseStatusException.class);
        var retried = store.acceptAnswer(sessionId,
                new EvidenceDtos.Answer(UUID.randomUUID(), "turn-1", 2, "original"), Instant.now());
        assertThat(retried.path("paused_remaining_seconds").asDouble()).isEqualTo(5.0);
        assertThat(retried.path("state_version").asInt()).isEqualTo(3);
        assertThat(store.claimAnswer(java.time.Duration.ofMinutes(1)).payload().path("received_at").asText())
                .isEqualTo(received.toString());
    }

    @Test @SuppressWarnings("unchecked")
    void publicJsonUsesTheConfiguredMvcConverter() throws Exception {
        UUID sid = UUID.randomUUID();
        JsonNode value = json.read("{\"schema_version\":2,\"session_id\":\"" + sid + "\"}");
        var service = org.mockito.Mockito.mock(EvidenceService.class);
        org.mockito.Mockito.when(service.read(sid, null)).thenReturn(value);
        String body = new EvidenceController(service).read(sid, null);
        var converter = (org.springframework.http.converter.HttpMessageConverter<String>) mvc.getMessageConverters().stream()
                .filter(c -> c.canWrite(String.class, org.springframework.http.MediaType.APPLICATION_JSON)).findFirst().orElseThrow();
        var output = new org.springframework.mock.http.MockHttpOutputMessage();
        converter.write(body, org.springframework.http.MediaType.APPLICATION_JSON, output);
        assertThat(json.read(output.getBodyAsString())).isEqualTo(value);
    }

    @Test void concurrentAnswersCommitExactlyOnce() throws Exception {
        CountDownLatch gate = new CountDownLatch(1);
        try (ExecutorService executor = Executors.newFixedThreadPool(2)) {
            Callable<Integer> call = () -> {
                gate.await();
                try { store.commit(input(1, UUID.randomUUID())); return 200; }
                catch (ResponseStatusException ex) { return ex.getStatusCode().value(); }
            };
            Future<Integer> first = executor.submit(call), second = executor.submit(call);
            gate.countDown();
            assertThat(java.util.List.of(first.get(15, TimeUnit.SECONDS), second.get(15, TimeUnit.SECONDS)))
                    .containsExactlyInAnyOrder(200, 409);
        }
        assertThat(sessions.findById(sessionId).orElseThrow().getStateVersion()).isEqualTo(2);
    }

    @Test void failedReceiptRollsBackSnapshotAndProjection() {
        var command = input(1, UUID.randomUUID(), "x".repeat(65));
        assertThatThrownBy(() -> store.commit(command)).isInstanceOf(RuntimeException.class);
        assertThat(sessions.findById(sessionId).orElseThrow().getStateVersion()).isEqualTo(1);
        assertThat(commands.findBySessionIdAndRequestId(sessionId, command.requestId())).isEmpty();
    }
}
