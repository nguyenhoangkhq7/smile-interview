package fit.iuh.modules.study.service;

import com.fasterxml.jackson.databind.JsonNode;
import fit.iuh.modules.application.ApplicationProfile;
import fit.iuh.modules.application.CompetencyProjection;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.evidence.PublicFeedback;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.study.dto.StudyPlanDtos.*;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.util.*;

/** Study actions supplement the competency conclusion; they never change observed ability. */
@Component
@RequiredArgsConstructor
public class StudySuggestionProjection {
    private final EvidenceJson json;
    private record Activity(JsonNode state, CompetencyProjection.Source source) {}

    public List<ObjectiveSuggestion> project(ApplicationProfile profile, CompetencyProjection.View competency,
                                              List<Session> attempts) {
        var definitions = new HashMap<String, JsonNode>();
        for (var objective : json.read(profile.getBlueprintJson() == null ? "{}" : profile.getBlueprintJson()).path("objectives"))
            definitions.put(objective.path("objective_id").asText(), objective);
        var activities = new HashMap<String, Activity>();
        var stepsBySession = new HashMap<String, Map<String, List<String>>>();
        for (var attempt : attempts.stream().sorted(Comparator.comparingInt(Session::getAttemptNumber).reversed()).toList()) {
            if (!attempt.hasStartedInterview()) continue;
            var snapshot = json.read(attempt.getSnapshotJson());
            var report = json.read(attempt.getPublicJson());
            if (!snapshot.path("is_finished").asBoolean() || !report.path("is_finished").asBoolean()
                    || report.path("pending_evaluations").asInt() > 0 || snapshot.path("turns").isEmpty()) continue;
            if ("PRACTICE".equals(snapshot.path("config").path("session_purpose").asText("ASSESSMENT"))) continue;
            var source = new CompetencyProjection.Source(attempt.getId().toString(), attempt.getAttemptNumber(),
                    attempt.getEndedAt() == null ? null : attempt.getEndedAt().toString());
            stepsBySession.put(source.sessionId(), studySteps(snapshot.path("turns"), report.at("/report/turn_reviews")));
            for (var definition : definitions.values()) {
                var state = snapshot.path("objectives").path(definition.path("objective_id").asText());
                if ("EXCLUDED".equals(state.path("lifecycle").asText())
                        || !CompetencyProjection.compatible(definition, state.path("objective"))) continue;
                for (var criterion : definition.path("criteria")) {
                    String id = criterion.path("criterion_id").asText();
                    boolean attempted = state.path("criterion_progress").path(id).path("turns_spent").asInt() > 0
                            || state.path("criterion_results").has(id);
                    for (var evidence : state.path("evidence_history"))
                        attempted |= id.equals(evidence.path("criterion_id").asText());
                    for (var turn : snapshot.path("turns"))
                        if (!turn.path("answer").asText("").isBlank()
                                && definition.path("objective_id").asText().equals(turn.path("objective_id").asText()))
                            attempted |= contains(turn.path("question").path("criterion_ids"), id);
                    if (attempted) activities.putIfAbsent(id, new Activity(state, source));
                }
            }
        }
        var suggestions = new ArrayList<ObjectiveSuggestion>();
        for (var skill : competency.skills()) for (var objective : skill.objectives()) {
            if (!definitions.containsKey(objective.id()) || objective.lastChecked() == null) continue;
            var criteria = new ArrayList<CriterionSuggestion>();
            for (var criterion : objective.criteria()) {
                var activity = activities.get(criterion.id());
                boolean struggled = false;
                if (activity != null) {
                    var state = activity.state();
                    struggled = state.path("criterion_progress").path(criterion.id()).path("easier_spent").asBoolean()
                            || contains(state.path("assisted_criteria"), criterion.id())
                            || contains(state.path("hinted_criteria"), criterion.id());
                    for (var evidence : state.path("evidence_history"))
                        if (criterion.id().equals(evidence.path("criterion_id").asText()))
                            struggled |= "BELOW".equals(evidence.path("performance").asText())
                                    || evidence.path("explicit_inability").asBoolean();
                }
                String kind = switch (criterion.assessment()) {
                    case "DEMONSTRATED_BELOW_TARGET", "NOT_DEMONSTRATED" -> "REVIEW";
                    case "NEEDS_VERIFICATION" -> "VERIFY";
                    case "DEMONSTRATED_AT_TARGET", "DEMONSTRATED_ABOVE_TARGET" -> struggled ? "REINFORCE" : "MET";
                    default -> activity == null ? "UNASSESSED" : "VERIFY";
                };
                var source = ("REVIEW".equals(kind) || "VERIFY".equals(kind)) && criterion.lastAssessment() != null
                        ? criterion.lastAssessment() : activity == null ? null : activity.source();
                List<String> steps = List.of();
                if (source != null && ("REVIEW".equals(kind) || "VERIFY".equals(kind))) {
                    steps = stepsBySession.getOrDefault(source.sessionId(), Map.of()).getOrDefault(criterion.id(), List.of());
                }
                criteria.add(new CriterionSuggestion(criterion.id(), criterion.atTarget(),
                        criterion.assessment(), kind, criterion.atTarget(), steps, source, criterion.lastAssessment()));
            }
            suggestions.add(new ObjectiveSuggestion(skill.skillId(), objective.id(), objective.claim(),
                    objective.lastChecked(), criteria, objective.targetDepth(), objective.targetDifficulty()));
        }
        return suggestions;
    }

    // Join by turn and criterion, never by position. Easier prompts cannot close a target-level gap.
    private static Map<String, List<String>> studySteps(JsonNode turns, JsonNode reviews) {
        var byTurn = new HashMap<String, JsonNode>();
        for (var review : reviews) {
            if (review.hasNonNull("turn_id")) byTurn.put(review.get("turn_id").asText(), review.path("answer_points"));
        }
        var gaps = new HashMap<String, LinkedHashMap<String, String>>();
        for (var turn : turns) {
            var points = byTurn.get(turn.path("turn_id").asText());
            var criteria = turn.at("/question/criterion_ids");
            if (points == null || criteria.size() != 1
                    || Set.of("EASIER", "DEEPER").contains(turn.path("action").asText())) continue;
            var open = gaps.computeIfAbsent(criteria.path(0).asText(), key -> new LinkedHashMap<>());
            for (var point : points) {
                String label = point.path("check").asText("").strip().replaceAll("\\s+", " ");
                if (label.isEmpty() || label.length() > 500 || PublicFeedback.invalid(label)) continue;
                String key = label.toLowerCase(Locale.ROOT).replaceFirst("[.!?]+$", "");
                switch (point.path("status").asText()) {
                    case "PRESENT" -> open.remove(key);
                    case "MISSING", "INCORRECT" -> open.put(key, label);
                }
            }
        }
        var result = new HashMap<String, List<String>>();
        gaps.forEach((id, open) -> result.put(id, open.values().stream().limit(5).toList()));
        return result;
    }

    private static boolean contains(JsonNode array, String value) {
        for (var item : array) if (value.equals(item.asText())) return true;
        return false;
    }
}
