package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.SessionRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class EvidenceStoreTest {
    private final SessionRepository sessions = mock(SessionRepository.class);
    private final InterviewCommandRepository commands = mock(InterviewCommandRepository.class);
    private final InterviewProjectionSyncService projectionSync = mock(InterviewProjectionSyncService.class);
    private final ProfileRubricSyncService rubricSync = mock(ProfileRubricSyncService.class);
    private final EvidenceJson json = new EvidenceJson(new ObjectMapper());
    private final EvidenceStore store = new EvidenceStore(sessions, commands, json,
            mock(EvidenceAdmission.class), projectionSync, rubricSync);
    private final UUID sessionId = UUID.randomUUID();

    @BeforeEach
    void setup() {
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(existing(0)));
    }

    private Session existing(long version) {
        return Session.builder()
                .id(sessionId)
                .userId(UUID.randomUUID())
                .status(version > 0 ? SessionStatus.IN_PROGRESS : SessionStatus.NOT_STARTED)
                .stateVersion(version)
                .configJson(version > 0 ? "{}" : null)
                .snapshotJson(version > 0 ? "{\"state_version\":" + version + "}" : null)
                .publicJson(version > 0 ? "{\"state_version\":" + version + "}" : null)
                .build();
    }

    private EvidenceStore.Commit commit(long expected, long actual) {
        var visible = json.read("{\"schema_version\":2,\"session_id\":\"" + sessionId + "\",\"state_version\":" + actual
                + ",\"is_finished\":true,\"turns\":[],\"pending_turn\":null}");
        var result = json.tree(Map.of("snapshot", visible, "public", visible));
        return new EvidenceStore.Commit(sessionId, expected, UUID.randomUUID(), "hash", json.read("{}"), result);
    }

    @Test void failedBackgroundChecksKeepTheSessionClosedAndOnlyPublishTheLastResultOnce() {
        var events = mock(org.springframework.context.ApplicationEventPublisher.class);
        var queue = new EvidenceStore(sessions, commands, json, mock(EvidenceAdmission.class), projectionSync, rubricSync, events);
        var session = existing(1);
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(session));
        when(sessions.lockNextSubmission()).thenReturn(Optional.of(session));
        var initial = commit(1, 2);
        var snapshot = (com.fasterxml.jackson.databind.node.ObjectNode) initial.result().path("snapshot");
        snapshot.withArray("turns").addObject().put("turn_id", "a").put("answer", "saved").put("evaluation_pending", true);
        ((com.fasterxml.jackson.databind.node.ObjectNode) initial.result().path("public")).put("pending_evaluations", 1);
        queue.commit(initial);
        var ended = session.getEndedAt();
        for (int i = 0; i < 4; i++) {
            var job = queue.claimAnswer(java.time.Duration.ZERO);
            assertThat(job.recovery()).isTrue();
            queue.gradingFailed(job);
            assertThat(session.getGradingDueAt()).isAfter(java.time.Instant.now());
            assertThat(session.getStatus()).isEqualTo(SessionStatus.COMPLETED);
            assertThat(session.getPublicJson()).doesNotContain("FAILED");
        }
        verifyNoInteractions(events);
        var stale = queue.claimAnswer(java.time.Duration.ZERO);
        var current = queue.claimAnswer(java.time.Duration.ofMinutes(1));
        var result = commit(2, 3).result();
        var recovered = ((com.fasterxml.jackson.databind.node.ObjectNode) result.path("snapshot")).withArray("turns")
                .addObject().put("turn_id", "a").put("answer", "saved");
        recovered.putObject("judgment").put("feedback", "OK");
        queue.completeGrading(stale, result);
        assertThat(session.getStateVersion()).isEqualTo(2);
        queue.completeGrading(current, result);
        queue.completeGrading(current, result);
        assertThat(session.getGradingDueAt()).isNull();
        assertThat(session.getEndedAt()).isEqualTo(ended);
        assertThat(session.getStateVersion()).isEqualTo(3);
        verify(events, times(1)).publishEvent(any(EvidenceStore.AssessmentFinished.class));
    }

    @Test void recoveryCanOnlyAddAJudgmentToAnUnchangedPendingAnswer() {
        var before = json.read("""
                {"calibration_version":"v1","is_finished":true,"turns":[{"turn_id":"a","question":"SQL?",
                 "answer":"Original answer","evaluation_pending":true,"judgment":null}]}
                """);
        var after = before.deepCopy();
        var turn = (com.fasterxml.jackson.databind.node.ObjectNode) after.at("/turns/0");
        turn.remove("evaluation_pending");
        turn.putObject("judgment").put("feedback","OK");
        assertThat(CalibrationPolicy.unchanged(before, after)).isTrue();
        turn.put("answer", "Changed");
        assertThat(CalibrationPolicy.unchanged(before, after)).isFalse();
        turn.put("answer", "Original answer").put("question", "Changed");
        assertThat(CalibrationPolicy.unchanged(before, after)).isFalse();
    }

    @Test
    void deferredQuestionCannotChangeItsFrozenPairOrRecheckTarget() throws Exception {
        var before = new ObjectMapper().readTree("""
                {"calibration_version":"v1","queue":["java"],"recheck_target":{"criterion_id":"c"},
                 "next_question_plan":{"criterion_id":"c","depth":3,"difficulty":4,"variant_id":"given",
                  "mode":"DEBUGGING","action":"SIMPLIFY","evidence_role":"DIAGNOSTIC"}}
                """);
        var next = (com.fasterxml.jackson.databind.node.ObjectNode) before.deepCopy();
        next.remove("next_question_plan");
        var turn = next.putObject("pending_turn").put("objective_id", "java").put("question_depth", 3)
                .put("question_difficulty", 4).put("variant_id", "given").put("mode", "DEBUGGING")
                .put("action", "SIMPLIFY").put("evidence_role", "DIAGNOSTIC");
        turn.putObject("question").putArray("criterion_ids").add("c");
        assertThat(CalibrationPolicy.unchanged(before, next)).isTrue();
        turn.put("question_difficulty", 5);
        assertThat(CalibrationPolicy.unchanged(before, next)).isFalse();
        turn.put("question_difficulty", 4);
        next.remove("recheck_target");
        assertThat(CalibrationPolicy.unchanged(before, next)).isFalse();
    }

    @Test
    void rejectsIncompleteCalibratedTransitionBeforePersisting() {
        var input = commit(0, 1);
        var data = (com.fasterxml.jackson.databind.node.ObjectNode) input.result().get("snapshot");
        data.put("calibration_version", "v1");
        data.putObject("seniority").put("target_seniority", "SENIOR");
        data.set("blueprint_seniority", data.get("seniority"));
        data.withArray("turns").addObject().put("turn_id", "t1").put("question_depth", 3);
        assertThatThrownBy(() -> store.commit(input)).isInstanceOfSatisfying(ResponseStatusException.class,
                error -> assertThat(error.getStatusCode().value()).isEqualTo(502));
        verifyNoInteractions(projectionSync);
        verify(sessions, never()).save(any());
    }

    @Test
    void rejectsDowngradeOfCalibratedSession() {
        var session = existing(1);
        session.setSnapshotJson("{\"calibration_version\":\"v1\",\"state_version\":1}");
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(session));
        assertThatThrownBy(() -> store.commit(commit(1, 2))).isInstanceOfSatisfying(ResponseStatusException.class,
                error -> assertThat(error.getStatusCode().value()).isEqualTo(502));
        verifyNoInteractions(projectionSync);
    }

    @Test
    void duplicateRequestReturnsPersistedResponseWithoutSaving() {
        var input = commit(1, 2);
        InterviewCommand command = new InterviewCommand();
        command.setRequestHash("hash"); command.setResponseJson("{\"state_version\":2}");
        when(commands.findBySessionIdAndRequestId(sessionId, input.requestId())).thenReturn(Optional.of(command));
        assertThat(store.commit(input).path("state_version").asInt()).isEqualTo(2);
        verify(sessions, never()).save(any());
    }

    @Test
    void reusingRequestIdForDifferentAnswerIsConflict() {
        UUID id = UUID.randomUUID();
        InterviewCommand command = new InterviewCommand(); command.setRequestHash("original");
        when(commands.findBySessionIdAndRequestId(sessionId, id)).thenReturn(Optional.of(command));
        assertThatThrownBy(() -> store.replay(sessionId, id, "different")).isInstanceOf(ResponseStatusException.class);
    }

    @Test
    void staleCommitCannotOverwriteNewerSnapshot() {
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(existing(2)));
        assertThatThrownBy(() -> store.commit(commit(1, 2))).isInstanceOf(ResponseStatusException.class);
        verify(sessions, never()).save(any());
    }

    @Test
    void invalidAiVersionIsRejected() {
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(existing(1)));
        assertThatThrownBy(() -> store.commit(commit(1, 99))).isInstanceOf(ResponseStatusException.class);
        verify(commands, never()).save(any());
    }

    @Test
    void commitStoresSnapshotReceiptAndProjectsNormalizedTables() {
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(existing(1)));
        assertThat(store.commit(commit(1, 2)).path("state_version").asInt()).isEqualTo(2);
        verify(sessions).save(any());
        verify(commands).save(any());
        verify(projectionSync).syncFromCommit(any(), any(), any());
    }

    @Test
    void startLocksConfiguration() {
        var run = existing(1);
        run.setConfigJson("""
                {"mode":"FOCUSED","focused_question_mode":"DEBUGGING","max_questions":10,
                 "duration_seconds":900,"max_questions_per_objective":3}
                """);
        var matching = json.tree(new EvidenceDtos.Config(null, "DEBUGGING", 10, 900, 3));
        assertThat(store.sameStart(run, matching).path("state_version").asInt()).isEqualTo(1);
        var otherFocus = json.tree(new EvidenceDtos.Config(null, "DESIGN", 10, 900, 3));
        var otherCap = json.tree(new EvidenceDtos.Config(null, "DEBUGGING", 10, 900, 8));
        for (var changed : java.util.List.of(otherFocus, otherCap)) {
            assertThatThrownBy(() -> store.sameStart(run, changed))
                    .isInstanceOfSatisfying(ResponseStatusException.class,
                            ex -> assertThat(ex.getStatusCode().value()).isEqualTo(409));
        }
    }

    @Test void legacyConfigDefaultsToTextButCannotSwitchToVoice() {
        assertThat(store.sameStart(existing(1), json.read("{\"interaction_mode\":\"TEXT\"}"))
                .path("state_version").asInt()).isEqualTo(1);
        assertThatThrownBy(() -> store.sameStart(existing(1), json.read("{\"interaction_mode\":\"VOICE\"}")))
                .isInstanceOf(ResponseStatusException.class);
    }

    @Test void checklistReferencesSurviveJsonRoundTripAndRemainLocked() {
        var config = json.tree(Map.of("recheck", new EvidenceDtos.ChecklistRef(1L, 2L)));
        var run = existing(1);
        run.setConfigJson(config.toString());
        assertThat(store.sameStart(run, config).path("state_version").asInt()).isEqualTo(1);

        var base = commit(1, 2);
        var result = (com.fasterxml.jackson.databind.node.ObjectNode) base.result();
        var snapshot = (com.fasterxml.jackson.databind.node.ObjectNode) result.path("snapshot");
        var visible = (com.fasterxml.jackson.databind.node.ObjectNode) result.path("public");
        snapshot.set("config", json.read(config.toString()));
        visible.set("config", json.read(config.toString()));
        snapshot.putObject("recheck_target").put("criterion_id", "criterion");
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(run));
        var input = new EvidenceStore.Commit(sessionId, 1, null, null, config, result);
        assertThat(store.commit(input).path("state_version").intValue()).isEqualTo(2);
        run.setStateVersion(1L);
        visible.set("config", json.tree(Map.of("recheck", new EvidenceDtos.ChecklistRef(1L, 3L))));
        assertThatThrownBy(() -> store.commit(input)).isInstanceOfSatisfying(ResponseStatusException.class,
                ex -> assertThat(ex.getStatusCode().value()).isEqualTo(502));
    }

    @Test void aiCannotChangeTheFrozenInteractionMode() {
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(existing(1)));
        var original = commit(1, 2);
        var voiceCommit = new EvidenceStore.Commit(original.sessionId(), original.expectedVersion(), original.requestId(),
                original.requestHash(), json.read("{\"interaction_mode\":\"VOICE\"}"), original.result());
        assertThatThrownBy(() -> store.commit(voiceCommit)).isInstanceOf(ResponseStatusException.class);
        verify(sessions, never()).save(any());
    }

    @Test void commitDelegatesNormalizedProjectionOncePerCommit() {
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(existing(1)));
        var visible = json.read("""
            {"schema_version":2,"session_id":"%s","state_version":2,"is_finished":false,
             "report":{"objectives":[{"objective_id":"obj-1","skill_id":"sql"}]},
             "turns":[{"turn_id":"t-1","objective_id":"obj-1","question":"Q1","answer":"A1"}],
             "pending_turn":{"turn_id":"t-2","objective_id":"obj-1","question":"Q2"}}
            """.formatted(sessionId));
        var result = json.tree(Map.of("snapshot", visible, "public", visible));
        store.commit(new EvidenceStore.Commit(sessionId, 1, UUID.randomUUID(), "hash", json.read("{}"), result));
        verify(projectionSync, times(1)).syncFromCommit(any(Session.class), eq(visible), eq(visible));
    }

    @Test void acceptAnswerPublishesGradingQueuedEventForImmediateWorkerWakeup() {
        var published = new java.util.ArrayList<Object>();
        var publishingStore = new EvidenceStore(sessions, commands, json,
                mock(EvidenceAdmission.class), projectionSync, rubricSync, published::add);
        var run = existing(1);
        run.setPublicJson("""
            {"schema_version":2,"session_id":"%s","state_version":1,"is_finished":false,
             "pending_turn":{"turn_id":"t-1","mode":"TECHNICAL_EXPLANATION","question":"Q1"}}
            """.formatted(sessionId));
        run.setSnapshotJson("""
            {"schema_version":2,"session_id":"%s","state_version":1,"is_finished":false,
             "deadline_at":"2099-01-01T00:00:00Z","config":{"interaction_mode":"VOICE"},
             "pending_turn":{"turn_id":"t-1","mode":"TECHNICAL_EXPLANATION","question":{"text":"Q1"}}}
            """.formatted(sessionId));
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(run));
        var answer = new EvidenceDtos.Answer(UUID.randomUUID(), "t-1", 1, "Em dùng index.");
        publishingStore.acceptAnswer(sessionId, answer, java.time.Instant.parse("2026-12-01T00:00:00Z"));
        assertThat(published).containsExactly(new GradingQueuedEvent(sessionId));
    }

    @Test void finishingNormalAssessmentPublishesAssessmentFinishedEventOnceAndSkipsPractice() {
        var published = new java.util.ArrayList<Object>();
        var publishingStore = new EvidenceStore(sessions, commands, json,
                mock(EvidenceAdmission.class), projectionSync, rubricSync, published::add);

        var run = existing(1);
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(run));
        publishingStore.commit(commit(1, 2));
        assertThat(published).hasSize(1);
        assertThat(published.getFirst()).isInstanceOf(EvidenceStore.AssessmentFinished.class);

        // Subsequent commit after already ended (e.g. CLOSING -> FINISHED) must not re-fire.
        publishingStore.commit(commit(2, 3));
        assertThat(published).hasSize(1);

        // Practice session must not publish AssessmentFinished.
        published.clear();
        var practiceRun = existing(1);
        when(sessions.lockById(sessionId)).thenReturn(Optional.of(practiceRun));
        var base = commit(1, 2);
        var practiceConfig = json.read("{\"session_purpose\":\"PRACTICE\"}");
        publishingStore.commit(new EvidenceStore.Commit(base.sessionId(), 1, base.requestId(), base.requestHash(),
                practiceConfig, base.result()));
        assertThat(published).isEmpty();
    }
}
