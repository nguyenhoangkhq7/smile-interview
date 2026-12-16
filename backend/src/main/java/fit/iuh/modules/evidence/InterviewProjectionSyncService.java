package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.application.*;
import fit.iuh.modules.session.entity.Session;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.*;

/**
 * Synchronizes normalized 3NF tables (interview_turns, interview_objective_assessments, interview_evidences)
 * and derived summary columns on interview_sessions within the same transaction as snapshot commits.
 */
@Service
@RequiredArgsConstructor
public class InterviewProjectionSyncService {
    private static final Set<String> MODES = Set.of(
            "CODING", "DEBUGGING", "DESIGN", "TECHNICAL_EXPLANATION", "BEHAVIORAL"
    );
    private static final Set<String> ASSESSMENTS = Set.of(
            "NOT_ASSESSED", "INSUFFICIENT_EVIDENCE", "NOT_DEMONSTRATED",
            "DEMONSTRATED_BELOW_TARGET", "DEMONSTRATED_AT_TARGET", "DEMONSTRATED_ABOVE_TARGET"
    );
    private static final Set<String> OBSERVATIONS = Set.of("SUPPORTS", "CONTRADICTS", "UNCLEAR", "NO_EVIDENCE");
    private static final Set<String> PERFORMANCES = Set.of("ABOVE", "AT_TARGET", "BELOW", "UNDETERMINED");

    private final InterviewTurnRepository turnRepository;
    private final InterviewObjectiveAssessmentRepository assessmentRepository;
    private final InterviewEvidenceRepository evidenceRepository;
    private final ProfileObjectiveRepository objectiveRepository;
    private final ProfileCriterionRepository criterionRepository;

    @Transactional
    public void syncFromCommit(Session session, JsonNode snapshot, JsonNode visible) {
        if (session == null || session.getId() == null) return;
        UUID sessionId = session.getId();
        UUID profileId = session.getApplicationProfile() == null ? null : session.getApplicationProfile().getId();

        Map<String, UUID> objectiveIdByCode = new HashMap<>();
        Map<String, UUID> criterionIdByObjAndCode = new HashMap<>();
        if (profileId != null) {
            int revision = session.getBlueprintRevision() == null ? 0 : session.getBlueprintRevision();
            List<ProfileObjective> profileObjectives = objectiveRepository
                    .findByApplicationProfileIdAndBlueprintRevisionOrderBySortOrderAscIdAsc(profileId, revision);
            Map<UUID, String> objCodeById = new HashMap<>();
            for (ProfileObjective obj : profileObjectives) {
                objectiveIdByCode.put(obj.getObjectiveCode(), obj.getId());
                objCodeById.put(obj.getId(), obj.getObjectiveCode());
            }
            if (!profileObjectives.isEmpty()) {
                List<ProfileCriterion> criteria = criterionRepository.findByProfileObjectiveIdInOrderBySortOrderAscIdAsc(
                        profileObjectives.stream().map(ProfileObjective::getId).toList());
                for (ProfileCriterion crit : criteria) {
                    String objCode = objCodeById.get(crit.getProfileObjectiveId());
                    if (objCode != null) {
                        criterionIdByObjAndCode.put(objCode + ":" + crit.getCriterionCode(), crit.getId());
                    }
                }
            }
        }

        // 1. Sync interview_turns (completed turns + pending_turn).
        Map<String, InterviewTurn> existingTurns = new HashMap<>();
        for (InterviewTurn existing : turnRepository.findBySessionIdOrderByTurnIndexAscCreatedAtAsc(sessionId)) {
            existingTurns.put(existing.getExternalTurnId(), existing);
        }
        Map<String, InterviewTurn> activeTurnsByExternalId = new LinkedHashMap<>();
        int turnIndex = 1;

        JsonNode sourceTurns = snapshot != null && snapshot.path("turns").isArray() && !snapshot.path("turns").isEmpty()
                ? snapshot.path("turns")
                : visible != null ? visible.path("turns") : null;
        if (sourceTurns != null && sourceTurns.isArray()) {
            for (JsonNode turnNode : sourceTurns) {
                InterviewTurn saved = upsertTurn(sessionId, turnNode, turnIndex, false, objectiveIdByCode, existingTurns);
                if (saved != null) {
                    activeTurnsByExternalId.put(saved.getExternalTurnId(), saved);
                    turnIndex++;
                }
            }
        }

        JsonNode pendingNode = snapshot != null && snapshot.path("pending_turn").isObject()
                ? snapshot.path("pending_turn")
                : visible != null && visible.path("pending_turn").isObject() ? visible.path("pending_turn") : null;
        if (pendingNode != null) {
            String pendingExtId = pendingNode.path("turn_id").asText("");
            if (!pendingExtId.isEmpty() && !activeTurnsByExternalId.containsKey(pendingExtId)) {
                InterviewTurn saved = upsertTurn(sessionId, pendingNode, turnIndex, true, objectiveIdByCode, existingTurns);
                if (saved != null) {
                    activeTurnsByExternalId.put(saved.getExternalTurnId(), saved);
                }
            }
        }

        // 2. Sync interview_objective_assessments.
        Map<String, InterviewObjectiveAssessment> existingAssessments = new HashMap<>();
        for (InterviewObjectiveAssessment existing : assessmentRepository.findBySessionId(sessionId)) {
            existingAssessments.put(existing.getObjectiveCode(), existing);
        }
        Set<String> syncedObjectives = new HashSet<>();
        if (snapshot != null && snapshot.path("objectives").isObject() && !snapshot.path("objectives").isEmpty()) {
            snapshot.path("objectives").fields().forEachRemaining(entry -> {
                String objCode = clip(entry.getKey(), 128);
                JsonNode state = entry.getValue();
                if (objCode.isEmpty() || !state.isObject()) return;
                String skillCode = clip(firstNonBlank(state.path("objective").path("skill_id").asText(""), "unknown"), 128);
                String assessment = normalizeAssessment(state.path("assessment").asText("NOT_ASSESSED"));
                String lifecycle = blankToNull(clip(state.path("lifecycle").asText(""), 32));
                upsertAssessment(sessionId, objCode, skillCode, assessment, lifecycle, objectiveIdByCode.get(objCode), existingAssessments);
                syncedObjectives.add(objCode);
            });
        }
        if (visible != null && visible.path("report").path("objectives").isArray()) {
            for (JsonNode objNode : visible.path("report").path("objectives")) {
                String objCode = clip(objNode.path("objective_id").asText(""), 128);
                if (objCode.isEmpty() || syncedObjectives.contains(objCode)) continue;
                String skillCode = clip(firstNonBlank(objNode.path("skill_id").asText(""), "unknown"), 128);
                String assessment = normalizeAssessment(objNode.path("assessment").asText("NOT_ASSESSED"));
                String lifecycle = blankToNull(clip(objNode.path("lifecycle").asText(""), 32));
                upsertAssessment(sessionId, objCode, skillCode, assessment, lifecycle, objectiveIdByCode.get(objCode), existingAssessments);
                syncedObjectives.add(objCode);
            }
        }

        // 3. Sync interview_evidences for turns in this session.
        if (!activeTurnsByExternalId.isEmpty() && snapshot != null && snapshot.path("objectives").isObject()) {
            List<UUID> turnIds = activeTurnsByExternalId.values().stream().map(InterviewTurn::getId).toList();
            evidenceRepository.deleteByTurnIdIn(turnIds);
            evidenceRepository.flush();

            List<InterviewEvidence> toSave = new ArrayList<>();
            snapshot.path("objectives").fields().forEachRemaining(entry -> {
                String objCode = entry.getKey();
                JsonNode history = entry.getValue().path("evidence_history");
                if (!history.isArray()) return;
                for (JsonNode ev : history) {
                    if (!ev.isObject()) continue;
                    String extTurnId = ev.path("turn_id").asText("");
                    InterviewTurn turn = activeTurnsByExternalId.get(extTurnId);
                    if (turn == null) continue;
                    String critCode = clip(ev.path("criterion_id").asText("").strip(), 128);
                    if (critCode.isEmpty()) continue;
                    String observation = normalizeObservation(ev.path("observation").asText("NO_EVIDENCE"));
                    String performance = normalizePerformance(ev.path("performance").asText("UNDETERMINED"));
                    String excerpt = Objects.requireNonNullElse(ev.path("response_excerpt").asText(""), "");
                    String rationale = blankToNull(ev.path("rationale").asText(null));
                    Short depth = validDepth(ev.path("question_depth"));
                    boolean independent = ev.path("independent").asBoolean(true);
                    boolean isExtension = ev.path("is_extension").asBoolean(false);
                    boolean explicitInability = ev.path("explicit_inability").asBoolean(false);
                    String scope = blankToNull(clip(ev.path("evidence_scope").asText(""), 255));

                    toSave.add(InterviewEvidence.builder()
                            .id(UUID.randomUUID())
                            .turnId(turn.getId())
                            .profileCriterionId(criterionIdByObjAndCode.get(objCode + ":" + critCode))
                            .criterionCode(critCode)
                            .observation(observation)
                            .performance(performance)
                            .responseExcerpt(excerpt)
                            .rationale(rationale)
                            .questionDepth(depth)
                            .questionDifficulty(difficulty(ev))
                            .evidenceRole(ev.path("evidence_role").asText(null))
                            .variantId(ev.path("variant_id").asText(null))
                            .isIndependent(independent)
                            .isExtension(isExtension)
                            .explicitInability(explicitInability)
                            .evidenceScope(scope)
                            .build());
                }
            });
            if (!toSave.isEmpty()) {
                evidenceRepository.saveAll(toSave);
            }
        }

        // 4. Derive weighted_readiness_percent when session finishes.
        if (visible != null && visible.path("is_finished").asBoolean() && visible.path("pending_evaluations").asInt() == 0) {
            session.setWeightedReadinessPercent(computeWeightedReadiness(visible));
        } else {
            session.setWeightedReadinessPercent(null);
        }
    }

    private static Short difficulty(JsonNode row) {
        if (!row.hasNonNull("question_difficulty")) return null;
        JsonNode value = row.get("question_difficulty");
        if (!value.isInt() || value.intValue() < 1 || value.intValue() > 5)
            throw new IllegalArgumentException("Invalid question difficulty");
        return value.shortValue();
    }

    private InterviewTurn upsertTurn(
            UUID sessionId,
            JsonNode turnNode,
            int turnIndex,
            boolean isPending,
            Map<String, UUID> objectiveIdByCode,
            Map<String, InterviewTurn> existingTurns) {
        String extTurnId = clip(turnNode.path("turn_id").asText("").strip(), 128);
        if (extTurnId.isEmpty()) return null;

        String objectiveCode = blankToNull(clip(turnNode.path("objective_id").asText(""), 128));
        String mode = normalizeMode(turnNode.path("mode").asText(null));
        Short depth = validDepth(turnNode.path("question_depth"));
        if (depth == null) depth = validDepth(turnNode.path("question").path("depth"));
        String action = blankToNull(clip(turnNode.path("action").asText(""), 32));
        String questionText = turnNode.path("question").isObject()
                ? turnNode.path("question").path("text").asText("")
                : turnNode.path("question").asText("");
        if (questionText == null) questionText = "";
        String answerText = turnNode.hasNonNull("answer") ? turnNode.path("answer").asText() : null;
        String submittedCode = turnNode.hasNonNull("submitted_code") ? turnNode.path("submitted_code").asText() : null;
        String feedbackText = blankToNull(firstNonBlank(turnNode.path("judgment").path("feedback").asText(""),
                turnNode.path("feedback").asText(null)));

        InterviewTurn entity = existingTurns.getOrDefault(extTurnId, InterviewTurn.builder()
                .id(UUID.randomUUID())
                .sessionId(sessionId)
                .externalTurnId(extTurnId)
                .createdAt(Instant.now())
                .build());
        entity.setTurnIndex(turnIndex);
        entity.setProfileObjectiveId(objectiveCode == null ? null : objectiveIdByCode.get(objectiveCode));
        entity.setObjectiveCode(objectiveCode);
        entity.setQuestionMode(mode);
        entity.setQuestionDepth(depth);
        entity.setQuestionDifficulty(difficulty(turnNode));
        entity.setEvidenceRole(turnNode.path("evidence_role").asText(null));
        entity.setVariantId(turnNode.path("variant_id").asText(null));
        entity.setAction(action);
        entity.setQuestionText(questionText);
        entity.setAnswerText(answerText);
        entity.setSubmittedCode(submittedCode);
        entity.setFeedbackText(feedbackText);
        entity.setPending(isPending);
        InterviewTurn saved = turnRepository.save(entity);
        existingTurns.put(extTurnId, saved);
        return saved;
    }

    private void upsertAssessment(
            UUID sessionId,
            String objCode,
            String skillCode,
            String assessment,
            String lifecycle,
            UUID profileObjectiveId,
            Map<String, InterviewObjectiveAssessment> existingAssessments) {
        InterviewObjectiveAssessment entity = existingAssessments.getOrDefault(objCode, InterviewObjectiveAssessment.builder()
                .id(UUID.randomUUID())
                .sessionId(sessionId)
                .objectiveCode(objCode)
                .build());
        entity.setProfileObjectiveId(profileObjectiveId);
        entity.setSkillCode(skillCode);
        entity.setAssessment(assessment);
        entity.setLifecycle(lifecycle);
        entity.setUpdatedAt(Instant.now());
        InterviewObjectiveAssessment saved = assessmentRepository.save(entity);
        existingAssessments.put(objCode, saved);
    }

    public static Short computeWeightedReadiness(JsonNode visible) {
        List<InterviewReadinessEvidence> items = InterviewReadinessEvidence.from(visible);
        if (items.isEmpty()) return null;
        int weightedMet = 0;
        int weightedTotal = 0;
        int concluded = 0;
        int riskWeight = 0;
        for (InterviewReadinessEvidence item : items) {
            boolean core = Boolean.TRUE.equals(item.isCore())
                    || (item.importanceWeight() != null && item.importanceWeight() >= 0.7);
            int weight = core ? 2 : 1;
            if ("INSUFFICIENT_EVIDENCE".equals(item.assessment()) && item.observedRisk()) {
                riskWeight += weight;
            }
            if (!Set.of("DEMONSTRATED_AT_TARGET", "DEMONSTRATED_ABOVE_TARGET",
                    "DEMONSTRATED_BELOW_TARGET", "NOT_DEMONSTRATED").contains(item.assessment())) continue;
            concluded++;
            weightedTotal += weight;
            if ("DEMONSTRATED_AT_TARGET".equals(item.assessment())
                    || "DEMONSTRATED_ABOVE_TARGET".equals(item.assessment())) {
                weightedMet += weight;
            }
        }
        // Same denominator and minimum coverage as summarizeReadiness in the candidate UI.
        if (weightedTotal == 0 || Math.round(100.0 * concluded / items.size()) < 50) return null;
        return (short) Math.round((weightedMet * 100.0) / (weightedTotal + riskWeight));
    }

    private static String normalizeMode(String raw) {
        if (raw == null || raw.isBlank()) return null;
        String upper = raw.strip().toUpperCase(Locale.ROOT);
        return MODES.contains(upper) ? upper : null;
    }

    private static String normalizeAssessment(String raw) {
        if (raw == null || raw.isBlank()) return "NOT_ASSESSED";
        String upper = raw.strip().toUpperCase(Locale.ROOT);
        return ASSESSMENTS.contains(upper) ? upper : "NOT_ASSESSED";
    }

    private static String normalizeObservation(String raw) {
        if (raw == null || raw.isBlank()) return "NO_EVIDENCE";
        String upper = raw.strip().toUpperCase(Locale.ROOT);
        return OBSERVATIONS.contains(upper) ? upper : "NO_EVIDENCE";
    }

    private static String normalizePerformance(String raw) {
        if (raw == null || raw.isBlank()) return "UNDETERMINED";
        String upper = raw.strip().toUpperCase(Locale.ROOT);
        return PERFORMANCES.contains(upper) ? upper : "UNDETERMINED";
    }

    private static Short validDepth(JsonNode node) {
        if (node == null || !node.isInt()) return null;
        int value = node.asInt();
        return value >= 1 && value <= 4 ? (short) value : null;
    }

    private static String firstNonBlank(String... values) {
        for (String v : values) {
            if (v != null && !v.isBlank()) return v.strip();
        }
        return "";
    }

    private static String blankToNull(String value) {
        return value == null || value.isBlank() ? null : value.strip();
    }

    private static String clip(String value, int max) {
        if (value == null) return "";
        return value.length() <= max ? value : value.substring(0, max);
    }
}
