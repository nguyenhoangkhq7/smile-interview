package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.JsonNode;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.stream.StreamSupport;

public record InterviewReadinessEvidence(
        String skillId, String assessment, Boolean isCore, Double importanceWeight, boolean observedRisk) {

    public static List<InterviewReadinessEvidence> from(JsonNode interview) {
        JsonNode turns = interview.path("turns");
        JsonNode report = interview.path("report");
        if (!interview.path("is_finished").asBoolean() || turns.isEmpty() || report.hasNonNull("recheck_criterion")) {
            return List.of();
        }
        Set<String> turnIds = new HashSet<>();
        Set<String> asked = new HashSet<>();
        for (JsonNode turn : turns) {
            if (turn.path("turn_id").isTextual()) turnIds.add(turn.path("turn_id").asText());
            if (turn.path("objective_id").isTextual()) asked.add(turn.path("objective_id").asText());
        }
        List<InterviewReadinessEvidence> result = new ArrayList<>();
        for (JsonNode objective : report.path("objectives")) {
            if (asked.contains(objective.path("objective_id").asText())
                    || evidence(objective).anyMatch(item -> turnIds.contains(item.path("turn_id").asText()))) {
                result.add(fromObjective(objective));
            }
        }
        return result;
    }

    private static InterviewReadinessEvidence fromObjective(JsonNode objective) {
        JsonNode core = objective.path("is_core");
        JsonNode weight = objective.path("importance_weight");
        boolean risk = !objective.path("weaknesses").isEmpty() || evidence(objective).anyMatch(item ->
                "BELOW".equals(item.path("performance").asText()) || "CONTRADICTS".equals(item.path("observation").asText()));
        return new InterviewReadinessEvidence(objective.path("skill_id").asText(), objective.path("assessment").asText(),
                core.isBoolean() ? core.asBoolean() : null, weight.isNumber() ? weight.asDouble() : null, risk);
    }

    private static java.util.stream.Stream<JsonNode> evidence(JsonNode objective) {
        return StreamSupport.stream(objective.path("evidence").spliterator(), false);
    }
}
