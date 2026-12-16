package fit.iuh.modules.admin.interviews.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.evidence.PublicFeedback;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.MissingNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import fit.iuh.modules.admin.audit.dto.AdminAuditDtos.Change;
import fit.iuh.modules.admin.audit.model.AuditAction;
import fit.iuh.modules.admin.audit.service.AdminAuditService;
import fit.iuh.modules.admin.interviews.dto.AdminInterviewDtos.*;
import fit.iuh.modules.admin.interviews.model.InterviewStatus;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewRepository;
import fit.iuh.modules.admin.interviews.repository.AdminInterviewRepository.Row;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.evidence.InterviewProjectionSyncService;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.SessionRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.*;

@Service
@RequiredArgsConstructor
public class AdminInterviewService {
    private final AdminInterviewRepository interviews;
    private final ProfileRubricSyncService rubricSync;
    private final SessionRepository sessions;
    private final JdbcTemplate jdbc;
    private final AdminAuditService audit;
    private final ObjectMapper json;

    @Transactional
    public Detail forceStop(UUID id, UUID actor, String rawReason) {
        var session = sessions.lockById(id).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy phiên phỏng vấn."));
        SessionStatus previousStatus = session.getStatus();
        if (previousStatus != SessionStatus.NOT_STARTED && previousStatus != SessionStatus.IN_PROGRESS) {
            throw new ResponseStatusException(HttpStatus.CONFLICT,
                    "Chỉ có thể dừng cưỡng bức phiên chưa bắt đầu hoặc đang diễn ra.");
        }
        String reason = rawReason == null || rawReason.isBlank() ? null : rawReason.strip();
        SessionStatus nextStatus = SessionStatus.CANCELLED;

        if (session.hasStartedInterview()) {
            JsonNode visibleNode = read(session.getPublicJson());
            JsonNode snapshotNode = read(session.getSnapshotJson());
            boolean hasTurns = visibleNode.path("turns").isArray() && !visibleNode.path("turns").isEmpty();
            boolean hasSubmission = visibleNode.hasNonNull("submission");
            nextStatus = (hasTurns || hasSubmission) ? SessionStatus.STOPPED_EARLY : SessionStatus.CANCELLED;
            long nextVersion = session.getStateVersion() + 1;

            if (visibleNode instanceof ObjectNode visible) {
                visible.put("is_finished", true);
                visible.put("state_version", nextVersion);
                visible.putNull("pending_turn");
                visible.put("awaiting_question", false);
                if (visible.path("report") instanceof ObjectNode reportNode) {
                    reportNode.put("termination_reason", "ADMIN_STOP");
                }
                if (visible.path("conversation") instanceof ObjectNode convNode) {
                    convNode.put("phase", "FINISHED");
                }
                if (visible.path("submission") instanceof ObjectNode submissionNode) {
                    String subStatus = submissionNode.path("status").asText("");
                    if ("QUEUED".equals(subStatus) || "FAILED".equals(subStatus)) {
                        submissionNode.put("status", "UNASSESSED");
                    }
                }
                String updatedSnapshot = null;
                if (snapshotNode instanceof ObjectNode snapshot) {
                    snapshot.put("is_finished", true);
                    snapshot.put("state_version", nextVersion);
                    snapshot.putNull("pending_turn");
                    snapshot.put("termination_reason", "ADMIN_STOP");
                    updatedSnapshot = snapshot.toString();
                } else {
                    updatedSnapshot = session.getSnapshotJson();
                }
                sessions.storePayloads(id, updatedSnapshot, visible.toString());
                session.setWeightedReadinessPercent(InterviewProjectionSyncService.computeWeightedReadiness(visible));
            }
            session.setStateVersion(nextVersion);
            jdbc.update("UPDATE interview_turns SET is_pending = FALSE WHERE session_id = ? AND is_pending = TRUE", id);
        }

        session.setStatus(nextStatus);
        session.setTerminationReason("ADMIN_STOP");
        session.setEndedAt(Instant.now());
        session.setGradingDueAt(null);
        session.setGradingAttempt(0);
        sessions.saveAndFlush(session);

        if (actor != null) {
            var details = new LinkedHashMap<String, Object>();
            details.put("terminationReason", "ADMIN_STOP");
            if (reason != null) details.put("reason", reason);
            audit.record(actor, AuditAction.FORCE_STOP_INTERVIEW, id,
                    "Dừng cưỡng bức phiên phỏng vấn đang mở.",
                    List.of(new Change("status", previousStatus.name(), nextStatus.name())),
                    details);
        }
        return detail(id);
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public QualityInput qualityInput(UUID id) {
        var source = interviews.quality(id).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy phiên phỏng vấn."));
        var state = read(source.publicJson());
        var transcript = v2Transcript(state, state.path("report").path("objectives"));
        var reviews = new HashMap<String, JsonNode>();
        for (var review : state.at("/report/turn_reviews")) {
            reviews.put(review.path("turn_id").asText(), review);
        }
        var questions = transcript.turns().stream()
                .map(turn -> qualityQuestion(turn, reviews.get(turn.id()))).toList();
        String skillsJson = source.profileId() != null
                ? rubricSync.reconstructSkillsNode(source.profileId()).toString()
                : source.draftSkillsJson();
        String reportJson = source.profileId() != null
                ? rubricSync.reconstructReportJson(source.profileId())
                : null;
        return new QualityInput(source.cv(), source.jd(), skillsJson, reportJson,
                interactionMode(read(source.configJson()), source.interactionMode()), questions);
    }

    // Send only diagnostic flags, never the candidate's answer or the raw judge output.
    private static QualityQuestion qualityQuestion(Turn turn, JsonNode review) {
        boolean technical = PublicFeedback.invalid(turn.feedback())
                || turn.evidence().stream().anyMatch(item -> PublicFeedback.invalid(item.rationale()));
        boolean incomplete = false;
        if (review != null) {
            technical |= PublicFeedback.invalid(text(review, "reason"));
            for (var point : review.path("answer_points")) {
                String status = point.path("status").asText();
                incomplete |= "MISSING".equals(status) || "INCORRECT".equals(status);
            }
        }
        boolean passed = turn.evidence().size() == 1 && ("AT_TARGET".equals(turn.evidence().getFirst().performance())
                || "ABOVE_TARGET".equals(turn.evidence().getFirst().performance()));
        return new QualityQuestion(turn.question(), turn.skill(), technical, passed && incomplete);
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Page list(String search, InterviewStatus status, int page, int size) {
        String query = search.strip();
        if (query.startsWith("#")) query = query.substring(1).stripLeading();
        var counts = interviews.counts(query);
        long total = status == null ? counts.values().stream().mapToLong(Long::longValue).sum()
                : counts.getOrDefault(status, 0L);
        int current = (int) Math.min(page, Math.max(1, (total + size - 1) / size));
        var summaries = interviews.page(query, status, (current - 1L) * size, size).stream()
                .map(row -> summary(row, read(row.configJson()))).toList();
        return new Page(summaries, total, current, size, counts);
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Detail detail(UUID id) {
        var source = interviews.detail(id).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy phiên phỏng vấn."));
        var row = source.session();
        var config = read(row.configJson());
        var state = PublicFeedback.clean(read(source.publicJson()));
        boolean hasState = source.publicJson() != null;
        boolean finalized = (row.status() == InterviewStatus.COMPLETED || row.status() == InterviewStatus.ANOMALY)
                && (!hasState || state.path("is_finished").isBoolean() && state.path("is_finished").asBoolean());
        var inputs = new Inputs(source.cvName(), source.jdTitle(), source.company());
        var matching = new Matching(validScore(source.matchingScore()), source.hasGap());
        var report = state.path("report");
        var objectives = report.path("objectives");
        var blueprint = config.isObject() ? new Blueprint(integer(config, "max_questions"),
                integer(config, "duration_seconds"), integer(config, "max_questions_per_objective"),
                text(config, "focused_question_mode"), objectives.isArray() ? objectives.size() : null,
                policy(read(source.policyJson()))) : null;
        var session = summary(row, config);
        Transcript transcript = hasState ? v2Transcript(state, objectives) : new Transcript(null, null, null, List.of());
        if (!finalized) return new Detail(session, inputs, matching, blueprint, false, transcript, null);

        var findings = new ArrayList<Objective>();
        if (objectives.isArray()) {
            for (var entry : objectives) {
                String skill = text(entry, "skill_id");
                if (skill != null) {
                    findings.add(new Objective(skill, text(entry, "claim"), text(entry, "assessment"),
                            strings(entry.path("strengths")), strings(entry.path("weaknesses")),
                            integer(entry, "target_depth"), integer(entry, "target_difficulty")));
                }
            }
        }
        String feedback = text(report.path("coaching"), "overall_summary");
        var result = new Report(termination(row, report), findings, row.readinessPercent(), feedback);
        return new Detail(session, inputs, matching, blueprint, true, transcript, result);
    }

    @Transactional(readOnly = true)
    public MatchingDetail matching(UUID id) {
        var source = interviews.matching(id).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.NOT_FOUND, "Không tìm thấy phiên phỏng vấn."));
        var skills = new ArrayList<MatchingSkill>();
        JsonNode savedSkills = source.profileId() != null
                ? rubricSync.reconstructSkillsNode(source.profileId())
                : read(source.draftSkillsJson());
        if (savedSkills.isArray()) {
            for (var entry : savedSkills) {
                if (text(entry, "jd_skill_id") != null) skills.add(matchingSkill(entry));
            }
        }
        return new MatchingDetail(validScore(source.matchingScore()), source.degraded(),
                (savedSkills.isArray() && !savedSkills.isEmpty()) || source.hasReport(), skills);
    }

    private static MatchingSkill matchingSkill(JsonNode entry) {
        var tasks = new ArrayList<MatchingTask>();
        for (var task : entry.path("job_tasks")) {
            if (task.isObject()) tasks.add(new MatchingTask(text(task, "requirement_kind"),
                    decimal(task, "required_level"), strings(task.path("evidence_spans"))));
        }
        String cvSkill = text(entry, "matched_cv_skill_name");
        return new MatchingSkill(text(entry, "jd_skill_id"), text(entry, "jd_skill_name"),
                text(entry, "semantic_alignment"), cvSkill == null ? text(entry, "matched_cv_skill_id") : cvSkill,
                decimal(entry, "required_proficiency"), decimal(entry, "priority"), decimal(entry, "importance_weight"),
                text(entry, "context_job"), strings(entry.path("cv_evidence_spans")),
                strings(entry.path("jd_evidence_spans")), tasks);
    }

    private static Double validScore(Double score) {
        return score != null && score >= 0 && score <= 1 ? score : null;
    }

    private static Transcript v2Transcript(JsonNode state, JsonNode objectives) {
        var skills = new HashMap<String, String>();
        var evidence = new HashMap<String, List<Evidence>>();
        if (objectives.isArray()) {
            for (var objective : objectives) {
                String objId = text(objective, "objective_id");
                if (objId != null) {
                    skills.put(objId, text(objective, "skill_id"));
                }
                for (var entry : objective.path("evidence")) {
                    String turn = text(entry, "turn_id");
                    if (turn != null) {
                        evidence.computeIfAbsent(turn, ignored -> new ArrayList<>())
                                .add(new Evidence(text(entry, "criterion_id"), text(entry, "response_excerpt"),
                                        text(entry, "rationale"), text(entry, "performance"), integer(entry, "question_depth"),
                                        integer(entry, "question_difficulty"), text(entry, "evidence_role"),
                                        entry.hasNonNull("independent") ? entry.path("independent").asBoolean() : null));
                    }
                }
            }
        }
        var turns = new ArrayList<Turn>();
        for (var entry : state.path("turns")) {
            String id = text(entry, "turn_id");
            if (id != null) {
                turns.add(new Turn(id, skills.get(text(entry, "objective_id")), text(entry, "mode"),
                        text(entry, "question"), text(entry, "answer"), text(entry, "feedback"), null,
                        null, null, null, evidence.getOrDefault(id, List.of())));
            }
        }
        var pending = state.path("pending_turn");
        String pendingId = text(pending, "turn_id");
        if (pendingId != null && turns.stream().noneMatch(turn -> pendingId.equals(turn.id()))) {
            turns.add(new Turn(pendingId, skills.get(text(pending, "objective_id")), text(pending, "mode"),
                    text(pending, "question"), text(pending, "answer"), text(pending, "feedback"), null,
                    null, null, null, evidence.getOrDefault(pendingId, List.of())));
        }
        var conversation = state.path("conversation");
        String phase = text(conversation, "phase");
        String closing = "FINISHED".equals(phase) || "CLOSING".equals(phase)
                ? text(conversation.path("message"), "text") : null;
        return new Transcript(text(conversation, "opening_text"), text(conversation, "introduction"), closing, turns);
    }

    private static Summary summary(Row row, JsonNode config) {
        String mode = interactionMode(config, row.interactionMode());
        var started = row.startedAt();
        if (started == null && (row.status() == InterviewStatus.IN_PROGRESS || row.status() == InterviewStatus.COMPLETED)) {
            started = row.createdAt();
        }
        return new Summary(row.id(), row.candidateName(), row.roleTitle(), row.status(), mode, row.createdAt(),
                started, row.endedAt());
    }

    private static String interactionMode(JsonNode config, String fallback) {
        String mode = fallback != null && !fallback.isBlank()
                ? fallback
                : text(config, "interaction_mode");
        String normalized = mode == null ? "" : mode.trim().toUpperCase(Locale.ROOT);
        return "VOICE".equals(normalized) || "TEXT".equals(normalized) ? normalized : null;
    }

    private static Policy policy(JsonNode node) {
        if (!node.isObject()) return null;
        var extension = node.path("allow_extension_probes");
        return new Policy(decimal(node, "core_importance"), decimal(node, "reserve_followup_fraction"),
                integer(node, "fallback_depth"), integer(node, "min_failure_contexts"),
                extension.isBoolean() ? extension.booleanValue() : null);
    }

    private static Double decimal(JsonNode node, String field) {
        var value = node.path(field);
        return value.isNumber() ? value.doubleValue() : null;
    }

    private static String termination(Row row, JsonNode report) {
        String reason = row.terminationReason() != null ? row.terminationReason() : text(report, "termination_reason");
        return reason == null && row.status() == InterviewStatus.ANOMALY ? row.rawStatus() : reason;
    }

    private JsonNode read(String value) {
        if (value != null && !value.isBlank()) {
            try {
                var node = json.readTree(value);
                if (node != null) return node;
            } catch (JsonProcessingException ex) {
            }
        }
        return MissingNode.getInstance();
    }

    private static String text(JsonNode node, String field) {
        var value = node.path(field);
        return value.isTextual() && !value.asText().isBlank() ? value.asText() : null;
    }

    private static Integer integer(JsonNode node, String field) {
        var value = node.path(field);
        return value.isIntegralNumber() && value.canConvertToInt() ? value.intValue() : null;
    }

    private static List<String> strings(JsonNode array) {
        var result = new ArrayList<String>();
        if (array.isArray()) {
            for (var entry : array) {
                if (entry.isTextual() && !entry.asText().isBlank()) result.add(entry.asText());
            }
        }
        return result;
    }
}
