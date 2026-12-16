package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.SessionRepository;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Locale;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;

@Service
public class EvidenceStore {
    private static final int MAX_GRADING_ATTEMPTS = 3;
    private static final Duration PAUSED_EXPIRY = Duration.ofMinutes(10);
    private static final Set<String> FOCUSED_MODES = Set.of(
            "CODING", "DEBUGGING", "DESIGN", "TECHNICAL_EXPLANATION", "BEHAVIORAL"
    );

    private final SessionRepository sessions;
    private final InterviewCommandRepository commands;
    private final EvidenceJson json;
    private final EvidenceAdmission admission;
    private final InterviewProjectionSyncService projectionSync;
    private final ProfileRubricSyncService rubricSync;
    private final ApplicationEventPublisher events;

    public record RecheckFinished(Session session, EvidenceDtos.ChecklistRef ref) {}
    public record AssessmentFinished(Session session) {}

    @Autowired
    public EvidenceStore(SessionRepository sessions,
                         InterviewCommandRepository commands,
                         EvidenceJson json,
                         EvidenceAdmission admission,
                         InterviewProjectionSyncService projectionSync,
                         ProfileRubricSyncService rubricSync,
                         ApplicationEventPublisher events) {
        this.sessions = sessions;
        this.commands = commands;
        this.json = json;
        this.admission = admission;
        this.projectionSync = projectionSync;
        this.rubricSync = rubricSync;
        this.events = events;
    }

    EvidenceStore(SessionRepository sessions,
                  InterviewCommandRepository commands,
                  EvidenceJson json,
                  EvidenceAdmission admission,
                  InterviewProjectionSyncService projectionSync,
                  ProfileRubricSyncService rubricSync) {
        this(sessions, commands, json, admission, projectionSync, rubricSync, event -> {});
    }

    public record Commit(UUID sessionId, long expectedVersion, UUID requestId,
                         String requestHash, JsonNode config, JsonNode result) {}

    static boolean isExpired(Session session, Instant now) {
        return session.getStatus() == SessionStatus.IN_PROGRESS && session.hasStartedInterview()
                && session.getGradingDueAt() == null && session.getExpiresAt() != null
                && !session.getExpiresAt().isAfter(now);
    }

    @Transactional
    public void expire(Commit input) {
        Session session = sessions.lockById(input.sessionId()).orElse(null);
        if (session == null || session.getStateVersion() != input.expectedVersion() || !isExpired(session, Instant.now())) return;
        JsonNode visible = input.result().path("public");
        if (!visible.path("is_finished").asBoolean() || !input.result().path("snapshot").path("is_finished").asBoolean()
                || !"TIME_BUDGET".equals(visible.path("report").path("termination_reason").asText())) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "AI did not close the expired interview");
        }
        commit(input);
    }

    static final class BlueprintChanged extends ResponseStatusException {
        BlueprintChanged() {
            super(HttpStatus.CONFLICT, "Bộ tiêu chí của hồ sơ đã thay đổi trong lúc chuẩn bị phiên.");
        }
    }

    public JsonNode replay(UUID sessionId, UUID requestId, String hash) {
        return commands.findBySessionIdAndRequestId(sessionId, requestId).map(command -> {
            if (!command.getRequestHash().equals(hash)) throw conflict("Request ID reused with a different payload");
            return json.read(command.getResponseJson());
        }).orElse(null);
    }

    @Transactional
    public JsonNode acceptAnswer(UUID id, EvidenceDtos.Answer answer, Instant receivedAt) {
        Session session = sessions.lockById(id).orElseThrow(() -> conflict("Session removed"));
        if (!session.hasStartedInterview()) throw conflict("Interview not started");
        String hash = json.hash(answer);
        var cached = replay(id, answer.requestId(), hash);
        if (cached != null) return cached.hasNonNull("submission") ? json.read(session.getPublicJson()) : cached;
        if (session.getStateVersion() != answer.expectedVersion() || session.getGradingDueAt() != null)
            throw conflict("Trạng thái phiên đã thay đổi. Hãy tải lại phiên.");
        ObjectNode visible = (ObjectNode) json.read(session.getPublicJson());
        ObjectNode snapshot = (ObjectNode) json.read(session.getSnapshotJson());
        JsonNode turn = snapshot.path("pending_turn");
        if (visible.path("is_finished").asBoolean() || !answer.turnId().equals(turn.path("turn_id").asText()))
            throw conflict("Câu hỏi này đã kết thúc.");
        JsonNode previous = visible.path("submission");
        JsonNode visiblePending = visible.path("pending_turn");
        if ("FAILED".equals(previous.path("status").asText())) {
            if (!answer.response().equals(previous.path("candidate_response").asText())
                    || !Objects.equals(answer.code(), previous.path("submitted_code").asText(null)))
                throw conflict("Chỉ có thể chấm lại bài đã nộp.");
            receivedAt = Instant.parse(previous.path("received_at").asText());
        }
        Instant deadline = Instant.parse(snapshot.path("deadline_at").asText());
        if (!receivedAt.isBefore(deadline)) throw conflict("Đã hết thời gian nộp bài.");
        validateAnswer(snapshot, turn, answer);
        long version = session.getStateVersion() + 1;
        JsonNode turnPreview = visiblePending.isObject() ? visiblePending.deepCopy() : previous.path("turn").deepCopy();
        ObjectNode submission = visible.putObject("submission");
        submission.put("turn_id", answer.turnId()).put("candidate_response", answer.response())
                .put("received_at", receivedAt.toString()).put("status", "QUEUED");
        if (answer.code() != null) submission.put("submitted_code", answer.code());
        if (turnPreview.isObject()) {
            ObjectNode preservedTurn = submission.putObject("turn");
            for (String field : List.of("turn_id", "objective_id", "mode", "question", "introduction", "clarifications")) {
                if (turnPreview.hasNonNull(field)) preservedTurn.set(field, turnPreview.get(field).deepCopy());
            }
        }
        visible.putNull("pending_turn").put("state_version", version);
        visible.put("paused_remaining_seconds", Duration.between(receivedAt, deadline).toNanos() / 1e9);
        snapshot.put("state_version", version).set("paused_remaining_seconds", visible.path("paused_remaining_seconds"));
        session.setStateVersion(version);
        session.setSnapshotJson(snapshot.toString());
        session.setPublicJson(visible.toString());
        session.setGradingDueAt(Instant.now());
        session.setGradingAttempt(0);
        Long responsePayloadId = sessions.storePayloads(id, session.getSnapshotJson(), session.getPublicJson());
        sessions.save(session);
        saveReceipt(new Commit(id, answer.expectedVersion(), answer.requestId(), hash, null, null), responsePayloadId);
        events.publishEvent(new GradingQueuedEvent(id));
        return json.read(session.getPublicJson());
    }

    private void validateAnswer(JsonNode snapshot, JsonNode turn, EvidenceDtos.Answer answer) {
        var question = turn.path("question");
        boolean requiresCode = question.path("requires_code").asBoolean();
        boolean acceptsCode = requiresCode || question.hasNonNull("coding_spec") || "CODING".equals(turn.path("mode").asText());
        if (answer.code() != null && (!acceptsCode || answer.code().isBlank()))
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Lượt này không nhận mã hoặc mã đang trống.");
        if (requiresCode && "VOICE".equals(snapshot.path("config").path("interaction_mode").asText())
                && answer.code() == null && !isInability(answer.response()))
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Hãy nộp mã hoặc chọn Chưa làm được.");
    }

    private static boolean isInability(String response) {
        String normalized = java.text.Normalizer.normalize(response, java.text.Normalizer.Form.NFC)
                .strip().toLowerCase(Locale.ROOT).replaceAll("\\s+", " ");
        return normalized.matches("(?:dạ[, ]+)?(?:(?:tôi|em|mình) )?(?:(?:không|chưa) (?:biết|làm được|trả lời được|nhớ)"
                + "(?: câu trả lời| trả lời| cách làm| câu này)?|bỏ qua(?: câu này| câu hỏi này)?|skip(?: this question)?)(?: ạ)?[.!…]*");
    }

    public record GradingJob(UUID sessionId, long version, int attempt, JsonNode payload, JsonNode config) {
        public boolean recovery() { return payload.path("is_finished").asBoolean(); }
    }

    // The grading event can arrive after the answer transaction has committed but before its cleanup.
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public GradingJob claimAnswer(Duration lease) {
        Session session;
        while ((session = sessions.lockNextSubmission().orElse(null)) != null) {
            if (session.getEndedAt() != null) {
                return lease(session, lease, json.read(session.getSnapshotJson()));
            }
            if (session.getGradingAttempt() < MAX_GRADING_ATTEMPTS) return leaseAnswer(session, lease);
            markGradingFailed(session);
        }
        return null;
    }

    private GradingJob leaseAnswer(Session session, Duration lease) {
        ObjectNode payload = json.read(session.getPublicJson()).path("submission").deepCopy();
        payload.remove(List.of("status", "turn"));
        payload.set("snapshot", json.read(session.getSnapshotJson()));
        payload.put("expected_state_version", session.getStateVersion()).put("defer_question", true);
        return lease(session, lease, payload);
    }

    private GradingJob lease(Session session, Duration lease, JsonNode payload) {
        session.setGradingAttempt(session.getGradingAttempt() + 1);
        session.setGradingDueAt(Instant.now().plus(lease));
        sessions.save(session);
        return new GradingJob(session.getId(), session.getStateVersion(), session.getGradingAttempt(),
                payload, json.read(session.getConfigJson()));
    }

    @Transactional
    public void gradingFailed(GradingJob job) {
        Session session = sessions.lockById(job.sessionId()).orElse(null);
        if (session == null || session.getStateVersion() != job.version() || session.getGradingAttempt() != job.attempt()
                || session.getGradingDueAt() == null) return;
        if (job.recovery()) {
            long delay = Math.min(900L, 15L << Math.min(job.attempt(), 6));
            session.setGradingDueAt(Instant.now().plusSeconds(delay));
            sessions.save(session);
            return;
        }
        if (job.attempt() < MAX_GRADING_ATTEMPTS) {
            session.setGradingDueAt(Instant.now().plusSeconds(job.attempt() * 5L));
            sessions.save(session);
            return;
        }
        markGradingFailed(session);
    }

    private void markGradingFailed(Session session) {
        ObjectNode visible = (ObjectNode) json.read(session.getPublicJson());
        ((ObjectNode) visible.path("submission")).put("status", "FAILED");
        session.setPublicJson(visible.toString());
        session.setGradingDueAt(null);
        session.setExpiresAt(Instant.now().plus(PAUSED_EXPIRY));
        sessions.storePayloads(session.getId(), null, session.getPublicJson());
        sessions.saveAndFlush(session);
    }

    @Transactional
    public void completeGrading(GradingJob job, JsonNode result) {
        Session session = sessions.lockById(job.sessionId()).orElse(null);
        if (session == null || session.getStateVersion() != job.version() || session.getGradingAttempt() != job.attempt()
                || session.getGradingDueAt() == null) return;
        if (job.recovery()) validateRecovery(job.payload(), result);
        commit(new Commit(job.sessionId(), job.version(), null, null, job.config(), result));
    }

    private static void validateRecovery(JsonNode before, JsonNode result) {
        var after = result.path("snapshot");
        var oldTurns = before.path("turns");
        var newTurns = after.path("turns");
        if (!after.path("is_finished").asBoolean() || !result.at("/public/is_finished").asBoolean()
                || !before.path("termination_reason").equals(after.path("termination_reason"))
                || oldTurns.size() != newTurns.size()) throw new IllegalStateException("Invalid recovery state");
        boolean graded = false;
        for (int index = 0; index < oldTurns.size(); index++) {
            JsonNode old = oldTurns.get(index), next = newTurns.get(index);
            if (!graded && old.path("evaluation_pending").asBoolean()) {
                if (!CalibrationPolicy.recoveredTurn(old, next)) throw new IllegalStateException("Invalid recovered turn");
                graded = true;
            } else if (!old.equals(next)) throw new IllegalStateException("Unrelated turn changed");
        }
        if (!graded) throw new IllegalStateException("No pending answer");
    }

    @Transactional
    public JsonNode commit(Commit input) {
        Session session = sessions.lockById(input.sessionId()).orElseThrow(() -> conflict("Session removed"));
        if (input.requestId() != null) {
            JsonNode cached = replay(input.sessionId(), input.requestId(), input.requestHash());
            if (cached != null) return cached;
        }
        boolean started = session.hasStartedInterview();
        boolean alreadyFinished = session.getEndedAt() != null;
        boolean wasPending = alreadyFinished && session.getGradingDueAt() != null;
        if (input.expectedVersion() == 0 && started) return sameStart(session, input.config());
        if (session.getStateVersion() != input.expectedVersion()) throw conflict("State changed; refresh the interview");
        validateTransition(input);
        JsonNode nextSnapshot = input.result().path("snapshot");
        if (!CalibrationPolicy.valid(nextSnapshot))
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Inconsistent interview calibration");
        if (started && session.getSnapshotJson() != null) {
            JsonNode previous = json.read(session.getSnapshotJson());
            if (!CalibrationPolicy.unchanged(previous, nextSnapshot))
                throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Interview calibration changed");
        }
        if (!started) admission.checkQuota(session.getUserId(), true);

        updateSessionState(session, input, !started);
        if (!started) {
            sessions.storeConfiguration(session.getId(), session.getConfigJson());
        }

        var profile = session.getApplicationProfile();
        if (!started && profile != null) {
            // The SQL revision binder still consumes the previous name of the frozen seniority.
            ObjectNode binding = nextSnapshot.deepCopy();
            if (binding.hasNonNull("seniority")) binding.set("blueprint_seniority", binding.get("seniority"));
            int revision = rubricSync.bindInterviewBlueprint(profile.getId(), binding);
            if (revision < 0) throw new BlueprintChanged();
            session.setBlueprintRevision(revision);
        }

        if (projectionSync != null) {
            projectionSync.syncFromCommit(session, input.result().path("snapshot"), input.result().path("public"));
        }
        Long responsePayloadId = sessions.storePayloads(session.getId(), session.getSnapshotJson(), session.getPublicJson());
        sessions.save(session);
        if (input.requestId() != null) saveReceipt(input, responsePayloadId);
        var normalized = normalizedConfig(input.config());
        var recheck = normalized.path("recheck");
        if ((!alreadyFinished || wasPending) && session.getEndedAt() != null && session.getGradingDueAt() == null) {
            if (recheck.isObject()) {
                events.publishEvent(new RecheckFinished(session,
                        new EvidenceDtos.ChecklistRef(recheck.path("taskId").asLong(), recheck.path("checklistItemId").asLong())));
            } else if (!"PRACTICE".equalsIgnoreCase(normalized.path("session_purpose").asText("ASSESSMENT"))) {
                events.publishEvent(new AssessmentFinished(session));
            }
        }
        return json.read(session.getPublicJson());
    }

    public JsonNode sameStart(Session session, JsonNode config) {
        if (!normalizedConfig(json.read(session.getConfigJson())).equals(normalizedConfig(config)))
            throw conflict("Configuration is locked after start");
        return json.read(session.getPublicJson());
    }

    private JsonNode normalizedConfig(JsonNode config) {
        if (!(config instanceof ObjectNode object)) return config;
        var normalized = object.deepCopy();
        if (!normalized.hasNonNull("interaction_mode")) normalized.put("interaction_mode", "TEXT");
        if (!normalized.has("focused_question_mode")) normalized.putNull("focused_question_mode");
        if (!normalized.has("mode")) {
            normalized.put("mode", EvidenceDtos.Config.modeFor(normalized.path("focused_question_mode").asText(null)));
        }
        if (!normalized.hasNonNull("max_questions_per_objective")) {
            normalized.put("max_questions_per_objective", EvidenceDtos.Config.DEFAULT_MAX_PER_OBJECTIVE);
        }
        if (!normalized.hasNonNull("session_purpose")) normalized.put("session_purpose", "ASSESSMENT");
        if (!normalized.hasNonNull("include_mastered_skills")) normalized.put("include_mastered_skills", false);
        if (!normalized.hasNonNull("include_unmet_criteria")) normalized.put("include_unmet_criteria", true);
        if (!normalized.hasNonNull("include_behavioral_in_mixed")) normalized.put("include_behavioral_in_mixed", false);
        JsonNode focusSkills = normalized.get("focus_skill_ids");
        if (focusSkills == null || focusSkills.isNull() || (focusSkills.isArray() && focusSkills.isEmpty())) {
            normalized.remove("focus_skill_ids");
        }
        if (normalized.get("recheck") instanceof ObjectNode ref) {
            for (String key : List.of("taskId", "checklistItemId")) {
                if (ref.path(key).isIntegralNumber() && ref.path(key).canConvertToLong()) ref.put(key, ref.path(key).longValue());
            }
        } else if (!normalized.hasNonNull("recheck")) {
            normalized.remove("recheck");
        }
        return normalized;
    }

    private void validateTransition(Commit input) {
        JsonNode snapshot = input.result().path("snapshot");
        JsonNode visible = input.result().path("public");
        int pending = 0;
        for (JsonNode turn : snapshot.path("turns")) {
            if (turn.path("evaluation_pending").asBoolean()) {
                if (!turn.hasNonNull("answer") || turn.hasNonNull("judgment"))
                    throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Invalid pending evaluation");
                pending++;
            }
        }
        if (pending != visible.path("pending_evaluations").asInt())
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Invalid pending evaluation count");
        long next = input.expectedVersion() + 1;
        String idText = input.sessionId().toString();
        if (!snapshot.path("session_id").asText().equals(idText)
                || snapshot.path("schema_version").asInt() != 2
                || visible.path("schema_version").asInt() != 2
                || snapshot.path("state_version").asLong() != next
                || visible.path("state_version").asLong() != next
                || !visible.path("session_id").asText().equals(idText)) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "AI transition identity/version mismatch");
        }
        String channel = input.config().path("interaction_mode").asText("TEXT");
        if (!channel.equals(snapshot.path("config").path("interaction_mode").asText("TEXT"))
                || !channel.equals(visible.path("config").path("interaction_mode").asText("TEXT"))) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "AI changed the interview interaction mode");
        }
        JsonNode target = normalizedConfig(input.config()).path("recheck");
        if (!target.equals(normalizedConfig(snapshot.path("config")).path("recheck"))
                || !target.equals(normalizedConfig(visible.path("config")).path("recheck"))
                || target.isObject() != snapshot.hasNonNull("recheck_target")) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "AI changed the checklist reference");
        }
        boolean awaiting = visible.path("awaiting_question").asBoolean();
        if (snapshot.hasNonNull("next_question_action") != awaiting || (awaiting
                && (visible.hasNonNull("pending_turn") || snapshot.hasNonNull("pending_turn")
                || visible.path("is_finished").asBoolean() || snapshot.path("is_finished").asBoolean()))) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "Invalid pending question transition");
        }
    }

    private void updateSessionState(Session session, Commit input, boolean isFirstStart) {
        JsonNode visibleNode = input.result().path("public");
        if (session.getPublicJson() != null && visibleNode.path("is_finished").asBoolean()) {
            var submission = json.read(session.getPublicJson()).path("submission");
            if ("FAILED".equals(submission.path("status").asText()) || "UNASSESSED".equals(submission.path("status").asText())) {
                ObjectNode ungraded = submission.deepCopy();
                ungraded.put("status", "UNASSESSED");
                ((ObjectNode) visibleNode).set("submission", ungraded);
            }
        }
        JsonNode normalized = normalizedConfig(input.config());
        String interactionMode = normalized.path("interaction_mode").asText("TEXT").toUpperCase(Locale.ROOT);
        if (!"TEXT".equals(interactionMode) && !"VOICE".equals(interactionMode)) {
            interactionMode = "TEXT";
        }
        String purpose = normalized.path("recheck").isObject()
                ? "RECHECK"
                : "PRACTICE".equalsIgnoreCase(normalized.path("session_purpose").asText("ASSESSMENT"))
                    ? "PRACTICE" : "ASSESSMENT";
        String focusedRaw = normalized.path("focused_question_mode").asText(null);
        String focused = focusedRaw != null && FOCUSED_MODES.contains(focusedRaw.toUpperCase(Locale.ROOT))
                ? focusedRaw.toUpperCase(Locale.ROOT) : null;

        boolean finished = visibleNode.path("is_finished").asBoolean();
        String reason = visibleNode.path("report").path("termination_reason").asText(null);
        if (reason != null && reason.isBlank()) reason = null;

        SessionStatus nextStatus = !finished ? SessionStatus.IN_PROGRESS
                : "USER_STOP".equals(reason)
                    ? (visibleNode.path("turns").isEmpty() && !visibleNode.hasNonNull("submission")
                        ? SessionStatus.CANCELLED : SessionStatus.STOPPED_EARLY)
                    : SessionStatus.COMPLETED;

        if (isFirstStart && session.getStartedAt() == null) {
            session.setStartedAt(Instant.now());
        }
        session.setStateVersion(input.expectedVersion() + 1);
        session.setInteractionMode(interactionMode);
        session.setSessionPurpose(purpose);
        session.setFocusedQuestionMode(focused);
        session.setStatus(nextStatus);
        session.setTerminationReason(finished ? reason : null);
        if (!finished || session.getEndedAt() == null) session.setEndedAt(finished ? Instant.now() : null);
        session.setConfigJson(input.config().toString());
        session.setSnapshotJson(input.result().path("snapshot").toString());
        session.setPublicJson(visibleNode.toString());
        boolean recover = finished && visibleNode.path("pending_evaluations").asInt() > 0;
        boolean closing = "CLOSING".equals(visibleNode.at("/conversation/phase").asText());
        session.setGradingDueAt(recover ? Instant.now().plusSeconds(closing ? 30 : 1) : null);
        session.setGradingAttempt(0);
        session.setExpiresAt(finished ? null : expiryAt(visibleNode));
    }

    private static Instant expiryAt(JsonNode visible) {
        if (visible.hasNonNull("paused_remaining_seconds")) return Instant.now().plus(PAUSED_EXPIRY);
        String deadline = visible.path("deadline_at").asText(null);
        return deadline == null ? null : Instant.parse(deadline);
    }

    private void saveReceipt(Commit input, Long responsePayloadId) {
        InterviewCommand command = new InterviewCommand();
        command.setId(UUID.randomUUID());
        command.setSessionId(input.sessionId());
        command.setRequestId(input.requestId());
        command.setRequestHash(input.requestHash());
        command.setResponsePayloadId(responsePayloadId);
        commands.save(command);
    }

    static ResponseStatusException conflict(String message) {
        return new ResponseStatusException(HttpStatus.CONFLICT, message);
    }
}
