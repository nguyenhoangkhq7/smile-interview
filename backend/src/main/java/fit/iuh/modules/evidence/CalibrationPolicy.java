package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;

/** Validate the frozen rubric before accepting AI output or aggregating a saved session. */
public final class CalibrationPolicy {
    private CalibrationPolicy() {}

    public static boolean unchanged(JsonNode previous, JsonNode next) {
        if (!previous.path("calibration_version").equals(next.path("calibration_version"))) return false;
        if (!next.has("calibration_version")) return true;
        if (!previous.path("seniority").equals(next.path("seniority"))
                || !previous.path("recheck_target").equals(next.path("recheck_target"))
                || !previous.path("config").equals(next.path("config"))
                || !previous.path("policy").equals(next.path("policy"))
                || previous.path("objectives").size() != next.path("objectives").size()) return false;
        var entries = previous.path("objectives").fields();
        while (entries.hasNext()) {
            var entry = entries.next();
            if (!entry.getValue().path("objective").equals(next.path("objectives").path(entry.getKey()).path("objective")))
                return false;
        }
        if (previous.path("turns").size() > next.path("turns").size()) return false;
        boolean canRecover = previous.path("is_finished").asBoolean() && next.path("is_finished").asBoolean();
        for (int i = 0; i < previous.path("turns").size(); i++) {
            var oldTurn = previous.path("turns").get(i);
            var newTurn = next.path("turns").get(i);
            if (oldTurn.equals(newTurn)) continue;
            if (!canRecover || !recoveredTurn(oldTurn, newTurn)) return false;
            canRecover = false;
        }
        return unchangedPending(previous, next) && followsPlan(previous, next);
    }

    static boolean recoveredTurn(JsonNode before, JsonNode after) {
        if (!before.path("evaluation_pending").asBoolean() || before.hasNonNull("judgment")
                || after.path("evaluation_pending").asBoolean() || !after.path("judgment").isObject()) return false;
        var expected = (com.fasterxml.jackson.databind.node.ObjectNode) before.deepCopy();
        expected.remove("evaluation_pending");
        expected.set("judgment", after.get("judgment"));
        if (!before.hasNonNull("coding_checks") && after.hasNonNull("coding_checks"))
            expected.set("coding_checks", after.get("coding_checks"));
        return expected.equals(after);
    }

    private static boolean followsPlan(JsonNode previous, JsonNode next) {
        JsonNode plan = previous.path("next_question_plan");
        JsonNode pending = next.path("pending_turn");
        if (!plan.isObject() || !pending.isObject()) return true;
        JsonNode objective = previous.path("queue").path(0);
        if (!objective.equals(pending.path("objective_id"))) {
            // Generation may defer an objective to start another untouched one.
            return !previous.hasNonNull("recheck_target") && "INITIAL".equals(pending.path("action").asText())
                    && previous.path("objectives").path(pending.path("objective_id").asText()).path("turns_spent").asInt(-1) == 0;
        }
        for (String field : List.of("variant_id", "mode", "action", "evidence_role"))
            if (!plan.path(field).equals(pending.path(field))) return false;
        return plan.path("criterion_id").equals(pending.at("/question/criterion_ids/0"))
                && plan.path("depth").equals(pending.path("question_depth"))
                && plan.path("difficulty").equals(pending.path("question_difficulty"));
    }

    private static boolean unchangedPending(JsonNode previous, JsonNode next) {
        JsonNode pending = previous.path("pending_turn");
        if (!pending.isObject()) return true;
        JsonNode actual = next.path("turns").path(previous.path("turns").size());
        if (!actual.isObject()) actual = next.path("pending_turn");
        if (!actual.isObject()) return next.path("is_finished").asBoolean();
        for (String field : List.of("turn_id", "objective_id", "skill_id", "question", "mode", "action", "question_depth",
                "question_difficulty", "variant_id", "evidence_role", "evidence_requirements"))
            if (!pending.path(field).equals(actual.path(field))) return false;
        return true;
    }

    public static boolean valid(JsonNode snapshot) {
        if (!snapshot.has("calibration_version")) return legacy(snapshot);
        if (!"v1".equals(snapshot.path("calibration_version").asText()) || !snapshot.path("seniority").isObject()
                || !snapshot.path("objectives").isObject() || snapshot.path("objectives").isEmpty()
                || (snapshot.has("blueprint_seniority")
                    && !snapshot.path("seniority").equals(snapshot.path("blueprint_seniority")))) return false;
        Map<String, JsonNode> turns = new HashMap<>();
        for (JsonNode turn : snapshot.path("turns")) {
            if (turns.put(turn.path("turn_id").asText(), turn) != null || !validTurn(snapshot, turn)) return false;
        }
        JsonNode pending = snapshot.path("pending_turn");
        if (pending.isObject() && (!validTurn(snapshot, pending) || turns.containsKey(pending.path("turn_id").asText()))) return false;
        if (!validPlan(snapshot)) return false;
        for (JsonNode state : snapshot.path("objectives")) if (!validState(state, turns)) return false;
        return true;
    }

    private static boolean legacy(JsonNode snapshot) {
        if (snapshot.hasNonNull("seniority") || snapshot.hasNonNull("next_question_plan")
                || metadata(snapshot.path("pending_turn"))) return false;
        for (JsonNode turn : snapshot.path("turns")) if (metadata(turn)) return false;
        for (JsonNode state : snapshot.path("objectives")) {
            for (JsonNode row : state.path("evidence_history")) if (metadata(row)) return false;
            for (JsonNode row : state.path("criterion_results")) if (metadata(row)) return false;
        }
        return true;
    }

    private static boolean metadata(JsonNode row) {
        return row.has("question_difficulty") || row.has("evidence_role") || row.has("variant_id");
    }

    private static boolean validPlan(JsonNode snapshot) {
        JsonNode plan = snapshot.path("next_question_plan");
        if (!snapshot.hasNonNull("next_question_action")) return !plan.isObject();
        JsonNode state = snapshot.path("objectives").path(snapshot.path("queue").path(0).asText());
        JsonNode obj = state.path("objective");
        String key = plan.path("criterion_id").asText();
        if ("EXTENSION".equals(plan.path("evidence_role").asText())
                && (!snapshot.at("/policy/allow_extension_probes").asBoolean(true)
                || !"DEMONSTRATED_AT_TARGET".equals(state.path("assessment").asText()))) return false;
        return !snapshot.hasNonNull("pending_turn") && plan.path("action").equals(snapshot.path("next_question_action"))
                && plan.path("criterion_id").equals(state.path("active_criterion_id"))
                && modeAllowed(obj, key, plan.path("mode").asText()) && inScope(snapshot, obj, key)
                && approved(obj, plan, key, "depth", "difficulty");
    }

    private static boolean inScope(JsonNode snapshot, JsonNode obj, String key) {
        JsonNode target = snapshot.path("recheck_target");
        return !target.isObject() || (target.path("objective_id").equals(obj.path("objective_id"))
                && key.equals(target.path("criterion_id").asText()));
    }

    private static boolean validTurn(JsonNode snapshot, JsonNode turn) {
        JsonNode obj = snapshot.path("objectives").path(turn.path("objective_id").asText()).path("objective");
        JsonNode keys = turn.path("question").path("criterion_ids");
        if (keys.size() != 1 || !turn.path("skill_id").equals(obj.path("skill_id"))
                || !modeAllowed(obj, keys.path(0).asText(), turn.path("mode").asText())
                || turn.path("turn_id").asText("").isBlank()) return false;
        if ("EXTENSION".equals(turn.path("evidence_role").asText())
                && !snapshot.at("/policy/allow_extension_probes").asBoolean(true)) return false;
        if ("INITIAL".equals(turn.path("action").asText()) && !"TARGET".equals(turn.path("evidence_role").asText())
                && !"PRACTICE".equals(snapshot.at("/config/session_purpose").asText())) return false;
        return inScope(snapshot, obj, keys.path(0).asText())
                && approved(obj, turn, keys.path(0).asText(), "question_depth", "question_difficulty");
    }

    private static boolean modeAllowed(JsonNode obj, String key, String mode) {
        int index = 0;
        for (JsonNode c : obj.path("criteria")) {
            if (key.equals(c.path("criterion_id").asText())) break;
            index++;
        }
        for (JsonNode item : obj.path("suitable_modes")) {
            if (!mode.equals(item.path("mode").asText())) continue;
            if (item.path("criterion_indices").isEmpty()) return true;
            for (JsonNode i : item.path("criterion_indices")) if (i.asInt() == index) return true;
        }
        return false;
    }

    private static boolean approved(JsonNode obj, JsonNode row, String key, String depth, String difficulty) {
        if (!row.path(depth).isInt() || !row.path(difficulty).isInt()) return false;
        int l = row.path(depth).asInt(), d = row.path(difficulty).asInt();
        if (l < 1 || l > 4 || d < 1 || d > 5 || row.path("variant_id").asText("").isBlank()) return false;
        JsonNode variant = variant(obj, key, row.path("variant_id").asText());
        if (variant == null || l != variant.path("depth").asInt() || d != variant.path("difficulty").asInt()
                || !row.path("evidence_role").equals(variant.path("evidence_role"))) return false;
        int dl = l - obj.path("target_depth").asInt(), dd = d - obj.path("target_difficulty").asInt();
        String action = row.path("action").asText();
        return switch (row.path("evidence_role").asText()) {
            case "TARGET" -> dl == 0 && dd == 0 && Set.of("INITIAL", "FOLLOW_UP", "VERIFY_CONTRADICTION", "CLARIFY").contains(action);
            case "DIAGNOSTIC" -> (dl == 0 && dd == -1 || dl == -1 && dd <= 0)
                    && Set.of("INITIAL", "CLARIFY", dl == 0 ? "SIMPLIFY" : "ASK_EASIER").contains(action);
            case "EXTENSION" -> (dl == 0 && dd == 1 || dd == 0 && (dl > 0 || dl == 0 && l == 4))
                    && Set.of("CLARIFY", dd == 1 ? "INCREASE_COMPLEXITY" : "PROBE_DEEPER").contains(action);
            default -> false;
        };
    }

    private static JsonNode variant(JsonNode obj, String key, String id) {
        for (JsonNode criterion : obj.path("criteria")) {
            if (!key.equals(criterion.path("criterion_id").asText())) continue;
            for (JsonNode v : criterion.path("variants")) if (id.equals(v.path("variant_id").asText())) return v;
        }
        return null;
    }

    private static boolean validState(JsonNode state, Map<String, JsonNode> turns) {
        JsonNode obj = state.path("objective");
        if (!obj.path("target_difficulty").isInt() || !obj.path("target_depth").isInt()
                || obj.path("target_difficulty").asInt() < 1 || obj.path("target_difficulty").asInt() > 5
                || obj.path("target_depth").asInt() < 1 || obj.path("target_depth").asInt() > 4) return false;
        Set<String> independentCases = new HashSet<>();
        for (JsonNode ev : state.path("evidence_history")) {
            JsonNode turn = turns.get(ev.path("turn_id").asText());
            if (!matches(ev, turn, obj)) return false;
            String scope = ev.path("criterion_id").asText() + ":" + normalize(ev.path("evidence_scope").asText());
            if (ev.path("independent").asBoolean() && !independentCases.add(scope)
                    && !"CLARIFY".equals(turn.path("action").asText())) return false;
        }
        var results = state.path("criterion_results").fields();
        while (results.hasNext()) {
            var entry = results.next();
            if (!validResult(state, entry.getKey(), entry.getValue())) return false;
        }
        return true;
    }

    private static boolean validResult(JsonNode state, String key, JsonNode result) {
        if (!"TARGET".equals(result.path("evidence_role").asText()) || !result.path("independent").asBoolean()
                || !key.equals(result.path("criterion_id").asText())) return false;
        for (JsonNode ev : state.path("evidence_history")) if (result.equals(ev)) return true;
        return false;
    }

    public static boolean matches(JsonNode ev, JsonNode turn, JsonNode obj) {
        if (turn == null || !obj.path("objective_id").equals(turn.path("objective_id"))
                || !turn.at("/question/evidence_scope").equals(ev.path("evidence_scope"))) return false;
        for (String field : List.of("question_depth", "question_difficulty", "variant_id", "evidence_role"))
            if (!turn.path(field).equals(ev.path(field))) return false;
        if (ev.path("is_extension").asBoolean() != "EXTENSION".equals(ev.path("evidence_role").asText())) return false;
        if (Set.of("SUPPORTS", "CONTRADICTS").contains(ev.path("observation").asText()) || ev.path("explicit_inability").asBoolean()) {
            String excerpt = ev.path("response_excerpt").asText("");
            if (excerpt.isBlank() || !turn.path("answer").asText("").contains(excerpt)) return false;
        }
        if (ev.path("independent").asBoolean()) {
            if ("RETRY".equals(turn.path("practice_step").asText())) return false;
            for (JsonNode help : turn.path("clarifications")) if ("HINT".equals(help.path("kind").asText())) return false;
        }
        String key = ev.path("criterion_id").asText();
        String main = turn.at("/question/criterion_ids/0").asText();
        if (!approved(obj, turn, key, "question_depth", "question_difficulty")) return false;
        if (key.equals(main)) return true;
        String id = turn.path("variant_id").asText();
        JsonNode primary = variant(obj, main, id);
        return primary != null && "TARGET".equals(ev.path("evidence_role").asText())
                && primary.path("task_features").equals(variant(obj, key, id).path("task_features"));
    }

    private static String normalize(String value) {
        return value.toLowerCase(Locale.ROOT).strip().replaceAll("\\s+", " ");
    }
}
