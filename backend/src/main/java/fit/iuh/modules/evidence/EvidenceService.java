package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.application.ApplicationProfile;
import fit.iuh.modules.application.InterviewSeniority;
import fit.iuh.modules.application.CompetencyProjection;
import fit.iuh.modules.application.ProfileSkillRepository;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.repository.SessionRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.*;

@Service
@RequiredArgsConstructor
@Slf4j
public class EvidenceService {
    private static final int MAX_COMPANY_LENGTH = 200;
    private static final int MAX_ROLE_TITLE_LENGTH = 200;
    private static final int MAX_CANDIDATE_NAME_LENGTH = 150;
    private static final int MAX_JD_SUMMARY_LENGTH = 1500;
    private static final int MAX_CV_SUMMARY_LENGTH = 1200;
    private static final int MAX_PRIOR_QUESTION_STEM_LENGTH = 200;
    private static final int MAX_PRIOR_QUESTION_STEMS = 20;
    private static final String DEFAULT_ROLE_TITLE = "vị trí ứng tuyển";
    private static final Set<String> MASTERED_ASSESSMENTS =
            Set.of("DEMONSTRATED_AT_TARGET", "DEMONSTRATED_ABOVE_TARGET");

    public record VoiceContext(JsonNode state, List<String> terms) {}

    private final SessionRepository sessions;
    private final ProfileSkillRepository profileSkills;
    private final EvidenceStore store;
    private final EvidenceAiClient ai;
    private final EvidenceInputs inputs;
    private final EvidenceJson json;
    private final EvidenceAdmission admission;
    private final fit.iuh.modules.study.service.StudyPlanService study;

    public JsonNode read(UUID sessionId, User user) {
        Session session = owned(sessionId, user);
        return json.read(startedSession(session).getPublicJson());
    }

    public VoiceContext voiceContext(UUID sessionId, User user) {
        Session session = startedSession(owned(sessionId, user));
        return new VoiceContext(
                json.read(session.getPublicJson()),
                extractVoiceTerms(json.read(session.getSnapshotJson()))
        );
    }

    public List<String> voiceTerms(UUID sessionId, User user) {
        Session session = startedSession(owned(sessionId, user));
        return extractVoiceTerms(json.read(session.getSnapshotJson()));
    }

    private List<String> extractVoiceTerms(JsonNode snapshot) {
        var terms = new LinkedHashSet<String>();
        for (var skill : snapshot.path("skills")) {
            var jdName = skill.path("jd_skill_name").asText("").strip();
            var rawName = skill.path("jd_skill_id").asText("").replace('_', ' ').strip();
            var primary = !jdName.isEmpty() ? jdName : rawName;
            if (!primary.isEmpty() && primary.length() <= 100) {
                terms.add(primary);
            }
            var cvName = skill.path("matched_cv_skill_name").asText("").strip();
            if (!cvName.isEmpty() && cvName.length() <= 100) {
                terms.add(cvName);
            }
        }
        return terms.stream().limit(60).toList();
    }

    public JsonNode start(UUID sessionId, User user, EvidenceDtos.Config config) {
        try {
            return prepareStart(sessionId, user, config);
        } catch (EvidenceStore.BlueprintChanged ex) {
            // A concurrently prewarmed rubric won publication. Read it before retrying.
            return prepareStart(sessionId, user, config);
        }
    }

    private JsonNode prepareStart(UUID sessionId, User user, EvidenceDtos.Config config) {
        Session session = owned(sessionId, user);
        log.info("Interview start requested session_id={} interaction_mode={}", sessionId, config.interactionMode());
        JsonNode configNode = json.tree(config);
        if (session.hasStartedInterview()) {
            log.info("Interview start reused session_id={} state_version={}", sessionId, session.getStateVersion());
            return store.sameStart(session, configNode);
        }
        admission.check(config);
        admission.checkQuota(user.getId(), false);
        var start = new HashMap<String, Object>();
        start.put("session_id", sessionId.toString());
        start.put("config", config);
        JsonNode skills = inputs.skills(session);
        start.put("skills", skills);
        start.put("verification_sources", EvidenceInputs.verificationSources(session, skills));
        var profile = session.getApplicationProfile();
        if (config.recheck() == null) {
            start.put("opening", openingContext(session, user));
        } else {
            if (profile == null || config.focusedMode() != null || config.maxQuestions() > 3 || config.durationSeconds() > 300)
                throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "Cấu hình kiểm chứng không hợp lệ");
            start.put("recheck_target", study.recheckTarget(profile.getId(), user, config.recheck()));
        }
        if (profile != null && profile.getTargetSeniority() != null
                && start.get("recheck_target") instanceof JsonNode target && target.hasNonNull("source_session_id")) {
            var source = sessions.findById(UUID.fromString(target.get("source_session_id").asText()))
                    .filter(s -> s.getApplicationProfile() != null && profile.getId().equals(s.getApplicationProfile().getId()))
                    .filter(s -> s.getBlueprintRevision() != null)
                    .orElseThrow(() -> new ResponseStatusException(HttpStatus.CONFLICT, "Không xác định được phiên bản nguồn."));
            start.put("blueprint_revision", source.getBlueprintRevision());
            start.put("blueprint", inputs.revision(profile.getId(), source.getBlueprintRevision()));
        } else if (profile != null && profile.getBlueprintJson() != null) {
            start.put("blueprint", EvidenceInputs.leanBlueprint(json.read(profile.getBlueprintJson())));
            if (profile.getBlueprintRevision() > 0 || config.recheck() != null || "PRACTICE".equals(config.sessionPurpose())) {
                start.put("blueprint_revision", profile.getBlueprintRevision());
            }
        }
        if (start.get("blueprint") instanceof JsonNode published && published.hasNonNull("seniority")) {
            InterviewSeniority.resolved(published.get("seniority")).applyTo(start);
        } else if (!start.containsKey("blueprint") && InterviewSeniority.from(profile) != null) {
            InterviewSeniority.from(profile).applyTo(start);
        }
        var priorAttempts = config.recheck() == null ? priorAttemptContext(session, profile) : null;
        if (priorAttempts != null) {
            start.put("prior_attempts", priorAttempts);
        }
        JsonNode payload = json.tree(start);
        log.info("Interview preparation started session_id={} skills={} reuse_blueprint={} has_prior_attempts={}",
                sessionId, payload.path("skills").size(), start.containsKey("blueprint"), start.containsKey("prior_attempts"));
        JsonNode result = ai.compute("start", payload);
        JsonNode committed = store.commit(new EvidenceStore.Commit(sessionId, 0, null, null, configNode, result));
        log.info("Interview preparation committed session_id={} state_version={} phase={} has_question={}",
                sessionId, committed.path("state_version").asLong(),
                committed.path("conversation").path("phase").asText("INTERVIEW"), committed.hasNonNull("pending_turn"));
        return committed;
    }

    public JsonNode respond(UUID sessionId, User user, EvidenceDtos.Answer answer) {
        var receivedAt = java.time.Instant.now();
        owned(sessionId, user);
        return store.acceptAnswer(sessionId, answer, receivedAt);
    }

    public JsonNode candidateIntent(UUID sessionId, User user, EvidenceDtos.CandidateIntent command) {
        Session session = current(owned(sessionId, user), command.expectedVersion(), false);
        var visible = json.read(session.getPublicJson());
        var pending = visible.path("pending_turn");
        if (visible.path("is_finished").asBoolean() || !command.turnId().equals(pending.path("turn_id").asText())
                || !"INTERVIEW".equals(visible.path("conversation").path("phase").asText("INTERVIEW"))
                || !Instant.parse(visible.path("deadline_at").asText()).isAfter(Instant.now())) {
            throw EvidenceStore.conflict("Câu hỏi này không còn mở.");
        }
        var clarifications = pending.path("clarifications");
        if (visible.path("pending_evaluations").asInt() > 0) return json.tree(Map.of("intent", "ANSWER"));
        try {
            return ai.candidateIntent(Map.of("session_id", sessionId.toString(), "question", pending.path("question").asText(),
                    "clarifications", clarifications.isArray() ? clarifications : List.of(),
                    "candidate_response", command.response(), "has_submitted_code", command.hasSubmittedCode()));
        } catch (ResponseStatusException error) {
            if (error.getStatusCode().value() != 503) throw error;
            log.warn("Intent classifier unavailable session_id={} turn_id={}", sessionId, command.turnId());
            return json.tree(Map.of("intent", "ANSWER"));
        }
    }

    public JsonNode nextQuestion(UUID sessionId, User user, EvidenceDtos.NextQuestion command) {
        Session session = owned(sessionId, user);
        String hash = json.hash(Map.of("next-question", command));
        JsonNode cached = store.replay(sessionId, command.requestId(), hash);
        if (cached != null) return cached;
        Session current = current(session, command.expectedVersion(), false);
        if (!json.read(current.getPublicJson()).path("awaiting_question").asBoolean()) {
            throw EvidenceStore.conflict("Interview is not waiting for a question");
        }
        var payload = new HashMap<String, Object>();
        payload.put("snapshot", json.read(current.getSnapshotJson()));
        payload.put("expected_state_version", command.expectedVersion());
        if (command.codingLanguage() != null) payload.put("coding_language", command.codingLanguage());
        JsonNode result = ai.compute("next-question", payload);
        return store.commit(new EvidenceStore.Commit(sessionId, current.getStateVersion(), command.requestId(),
                hash, json.read(current.getConfigJson()), result));
    }

    public JsonNode clarify(UUID sessionId, User user, EvidenceDtos.Clarify command) {
        Session session = owned(sessionId, user);
        String hash = json.hash(command);
        JsonNode cached = store.replay(sessionId, command.requestId(), hash);
        if (cached != null) return cached;
        Session current = current(session, command.expectedVersion(), false);
        var payload = Map.of(
                "snapshot", json.read(current.getSnapshotJson()),
                "turn_id", command.turnId(),
                "expected_state_version", command.expectedVersion(),
                "kind", command.kind(),
                "candidate_question", command.candidateQuestion()
        );
        JsonNode result = ai.compute("clarify", payload);
        return store.commit(new EvidenceStore.Commit(
                sessionId, current.getStateVersion(), command.requestId(), hash, json.read(current.getConfigJson()), result));
    }

    public JsonNode runCode(UUID sessionId, User user, EvidenceDtos.RunCode request) {
        return ai.runCode(runCodePayload(sessionId, user, request));
    }

    public JsonNode enqueueCodePreview(UUID sessionId, User user, EvidenceDtos.RunCodePreview request) {
        var payload = runCodePayload(sessionId, user, request.execution());
        payload.put("request_id", request.requestId().toString());
        return ai.codePreview("run-code/jobs", payload);
    }

    public JsonNode codePreviewStatus(UUID sessionId, User user, UUID jobId, String turnId) {
        owned(sessionId, user);
        return ai.codePreview("run-code/jobs/status", Map.of("session_id", sessionId.toString(),
                "turn_id", turnId, "job_id", jobId.toString()));
    }

    private Map<String, Object> runCodePayload(UUID sessionId, User user, EvidenceDtos.RunCode request) {
        Session session = startedSession(owned(sessionId, user));
        JsonNode visible = json.read(session.getPublicJson());
        if (visible.path("is_finished").asBoolean() || !visible.path("pending_turn").isObject()) {
            throw EvidenceStore.conflict("Phiên phỏng vấn không có câu hỏi đang chờ");
        }
        String pendingTurnId = visible.path("pending_turn").path("turn_id").asText("");
        if (!pendingTurnId.equals(request.turnId())) {
            throw EvidenceStore.conflict("Mã lượt không khớp với câu hỏi hiện tại");
        }
        var payload = new HashMap<String, Object>();
        payload.put("snapshot", json.read(session.getSnapshotJson()));
        payload.put("turn_id", request.turnId());
        payload.put("code", request.code());
        if (request.language() != null && !request.language().isBlank()) {
            payload.put("language", request.language());
        }
        return payload;
    }

    public JsonNode stop(UUID sessionId, User user, EvidenceDtos.Stop stop) {
        Session session = owned(sessionId, user);
        String hash = json.hash(stop);
        JsonNode cached = store.replay(sessionId, stop.requestId(), hash);
        if (cached != null) return cached;
        Session current = current(session, stop.expectedVersion(), true);
        JsonNode visible = json.read(current.getPublicJson());
        if (visible.path("is_finished").asBoolean()) return visible;
        JsonNode result = ai.compute("stop", json.read(current.getSnapshotJson()));
        return store.commit(new EvidenceStore.Commit(sessionId, current.getStateVersion(), stop.requestId(),
                hash, json.read(current.getConfigJson()), result));
    }

    public JsonNode converse(UUID sessionId, User user, EvidenceDtos.Conversation command) {
        Session session = owned(sessionId, user);
        String hash = json.hash(command);
        JsonNode cached = store.replay(sessionId, command.requestId(), hash);
        if (cached != null) return cached;
        Session current = current(session, command.expectedVersion(), false);
        var payload = Map.of("snapshot", json.read(current.getSnapshotJson()), "message_id", command.messageId(),
                "expected_state_version", command.expectedVersion(), "action", command.action(),
                "introduction", Objects.requireNonNullElse(command.introduction(), ""), "defer_question", true);
        JsonNode result = ai.compute("conversation", payload);
        return store.commit(new EvidenceStore.Commit(sessionId, current.getStateVersion(), command.requestId(),
                hash, json.read(current.getConfigJson()), result));
    }

    private Map<String, Object> priorAttemptContext(Session currentSession, ApplicationProfile profile) {
        if (profile == null || profile.getId() == null
                || currentSession.getAttemptNumber() == null || currentSession.getAttemptNumber() < 2) {
            return null;
        }
        List<Session> allAttempts = sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId());
        if (allAttempts == null || allAttempts.isEmpty()) {
            return null;
        }
        List<Session> priorAttempts = allAttempts.stream()
                .filter(s -> !Objects.equals(s.getId(), currentSession.getId()) && s.hasStartedInterview())
                .toList();
        if (priorAttempts.isEmpty()) {
            return null;
        }
        Map<String, String> objectiveAssessments = new LinkedHashMap<>();
        Map<String, String> criterionAssessments = new LinkedHashMap<>();
        var masteredSkillIds = new LinkedHashSet<String>();
        try {
            var skills = profileSkills.findByApplicationProfileIdOrderBySortOrderAscIdAsc(profile.getId());
            var projection = new CompetencyProjection(json).project(profile, skills, priorAttempts);
            for (var skill : projection.skills()) {
                if (MASTERED_ASSESSMENTS.contains(skill.assessment())) masteredSkillIds.add(skill.skillId());
                for (var objective : skill.objectives()) {
                    if (objective.id() != null && !objective.id().isBlank()
                            && objective.assessment() != null && !"NOT_ASSESSED".equals(objective.assessment())) {
                        objectiveAssessments.put(objective.id(), objective.assessment());
                    }
                    for (var criterion : objective.criteria()) {
                        if (criterion.id() != null && !criterion.id().isBlank()
                                && criterion.assessment() != null && !"NOT_ASSESSED".equals(criterion.assessment())) {
                            criterionAssessments.put(criterion.id(), criterion.assessment());
                        }
                    }
                }
            }
        } catch (Exception ex) {
            log.warn("Failed to project prior competency for profile_id={} ({})", profile.getId(), ex.getClass().getSimpleName());
        }

        var priorQuestionStems = new LinkedHashSet<String>();
        for (Session attempt : priorAttempts.stream()
                .sorted(Comparator.comparingInt((Session s) -> s.getAttemptNumber() == null ? 0 : s.getAttemptNumber()).reversed())
                .toList()) {
            if (attempt.getSnapshotJson() == null) continue;
            JsonNode snapshot = json.read(attempt.getSnapshotJson());
            boolean isPractice = "PRACTICE".equals(snapshot.path("config").path("session_purpose").asText("ASSESSMENT"));
            // Only the validated projection may contribute calibrated outcomes.
            if (!isPractice && profile.getTargetSeniority() == null && !snapshot.has("calibration_version")
                    && (profile.getBlueprintRevision() == 0
                    || Objects.equals(attempt.getBlueprintRevision(), profile.getBlueprintRevision()))) {
                snapshot.path("objectives").fields().forEachRemaining(entry -> {
                    String objId = entry.getKey();
                    String status = entry.getValue().path("assessment").asText("");
                    if (!objId.isBlank() && !status.isBlank() && !"NOT_ASSESSED".equals(status)) {
                        objectiveAssessments.putIfAbsent(objId, status);
                    }
                });
            }
            for (JsonNode turn : snapshot.path("turns")) {
                if (priorQuestionStems.size() >= MAX_PRIOR_QUESTION_STEMS) break;
                String stem = clip(turn.path("question").path("text").asText(""), MAX_PRIOR_QUESTION_STEM_LENGTH);
                if (!stem.isBlank()) {
                    priorQuestionStems.add(stem);
                }
            }
        }
        if (objectiveAssessments.isEmpty() && criterionAssessments.isEmpty()
                && priorQuestionStems.isEmpty() && masteredSkillIds.isEmpty()) {
            return null;
        }
        return Map.of(
                "objective_assessments", objectiveAssessments,
                "criterion_assessments", criterionAssessments,
                "mastered_skill_ids", List.copyOf(masteredSkillIds),
                "prior_question_stems", List.copyOf(priorQuestionStems)
        );
    }

    private Map<String, Object> openingContext(Session session, User user) {
        var profile = session.getApplicationProfile();
        var jd = session.getEffectiveJobDescription();
        var resume = session.getEffectiveResume();
        var opening = new HashMap<String, Object>();
        opening.put("company", clip(profile == null ? "" : profile.getCompany(), MAX_COMPANY_LENGTH));
        opening.put("role_title", clip(firstNonBlank(session.getRoleTitle(),
                profile == null ? null : profile.getRoleTitle(),
                jd == null ? null : jd.getTitle(),
                DEFAULT_ROLE_TITLE), MAX_ROLE_TITLE_LENGTH));
        opening.put("candidate_name", clip(user == null ? "" : user.getDisplayUsername(), MAX_CANDIDATE_NAME_LENGTH));
        opening.put("jd_summary", clip(jd == null ? null : jd.getRawText(), MAX_JD_SUMMARY_LENGTH));
        opening.put("cv_summary", clip(resume == null ? null : resume.getRawText(), MAX_CV_SUMMARY_LENGTH));
        if (session.getAttemptNumber() != null && session.getAttemptNumber() >= 1) {
            opening.put("attempt_number", session.getAttemptNumber());
        }
        return opening;
    }

    private static String firstNonBlank(String... values) {
        for (String value : values) {
            if (value != null && !value.isBlank()) return value;
        }
        return "";
    }

    private static String clip(String value, int maxLength) {
        if (value == null) return "";
        String normalized = value.trim().replaceAll("\\s+", " ");
        return normalized.length() <= maxLength ? normalized : normalized.substring(0, maxLength);
    }

    private Session owned(UUID id, User user) {
        Session session = sessions.findById(id).orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        if (user == null || !Objects.equals(user.getId(), session.getUserId())) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "This interview belongs to another user");
        }
        return session;
    }

    private Session startedSession(Session session) {
        if (!session.hasStartedInterview()) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "V2 interview not started");
        }
        return session;
    }

    private Session current(Session session, long version, boolean allowFailedSubmission) {
        Session started = startedSession(session);
        if (started.getStateVersion() != version) throw EvidenceStore.conflict("State changed; refresh the interview");
        if (started.getEndedAt() == null && (started.getGradingDueAt() != null || (!allowFailedSubmission && started.getGradingAttempt() > 0)))
            throw EvidenceStore.conflict("Bài đã nộp đang chờ kết quả chấm.");
        return started;
    }
}
