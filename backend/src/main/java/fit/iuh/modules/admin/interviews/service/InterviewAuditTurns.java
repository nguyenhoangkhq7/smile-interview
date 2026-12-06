package fit.iuh.modules.admin.interviews.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.MissingNode;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

record InterviewAuditTurns(List<JsonNode> turns, Map<String, JsonNode> blueprint, Map<String, JsonNode> assessments,
                           Map<String, List<JsonNode>> evidence, String terminationReason) {
    static InterviewAuditTurns from(JsonNode state, JsonNode blueprint) {
        var report = state.path("report");
        var assessments = byObjective(report.path("objectives"));
        var evidence = byTurn(report.path("objectives"));
        return new InterviewAuditTurns(turnsFrom(state), byObjective(blueprint.path("objectives")),
                assessments, evidence, field(report, "termination_reason"));
    }

    private static List<JsonNode> turnsFrom(JsonNode state) {
        var turns = new ArrayList<JsonNode>();
        var submitted = state.path("turns");
        if (submitted.isArray()) {
            for (var turn : submitted) {
                if (field(turn, "turn_id") != null) turns.add(turn);
            }
        }
        var pending = state.path("pending_turn");
        String pendingId = field(pending, "turn_id");
        if (pendingId != null && turns.stream().noneMatch(turn -> pendingId.equals(field(turn, "turn_id")))) {
            turns.add(pending);
        }
        return turns;
    }

    private static Map<String, JsonNode> byObjective(JsonNode nodes) {
        var indexed = new HashMap<String, JsonNode>();
        for (var node : nodes) {
            String id = field(node, "objective_id");
            if (id != null) indexed.put(id, node);
        }
        return indexed;
    }

    private static Map<String, List<JsonNode>> byTurn(JsonNode objectives) {
        var indexed = new HashMap<String, List<JsonNode>>();
        for (var objective : objectives) {
            for (var excerpt : objective.path("evidence")) {
                String id = field(excerpt, "turn_id");
                if (id != null) indexed.computeIfAbsent(id, key -> new ArrayList<>()).add(excerpt);
            }
        }
        return indexed;
    }

    Turn turn(int index) {
        var node = turns.get(index);
        String objectiveId = field(node, "objective_id");
        return new Turn(index + 1, node, blueprint.getOrDefault(objectiveId, MissingNode.getInstance()),
                assessments.getOrDefault(objectiveId, MissingNode.getInstance()),
                evidence.getOrDefault(field(node, "turn_id"), List.of()));
    }

    static String field(JsonNode node, String name) {
        var value = node.path(name);
        return value.isTextual() && !value.textValue().isEmpty() ? value.textValue() : null;
    }

    record Turn(int index, JsonNode node, JsonNode objective, JsonNode assessment, List<JsonNode> evidence) {
        String question() {
            return node.path("question").isObject() ? field(node.path("question"), "text") : field(node, "question");
        }
    }
}
