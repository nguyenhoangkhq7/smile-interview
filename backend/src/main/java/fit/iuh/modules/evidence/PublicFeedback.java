package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.util.Set;
import java.util.regex.Pattern;

/** Presentation boundary for historical AI output. Never rewrite user answers, excerpts or code. */
public final class PublicFeedback {
    private static final int MAX_REASON = 1100;
    private static final String FALLBACK = "Xem từng ý đã chấm và trích dẫn trong phần đối chiếu.";
    private static final Set<String> FEEDBACK = Set.of("reason", "rationale", "feedback");
    private static final Set<String> FINDINGS = Set.of("strengths", "weaknesses", "study_recommendations");
    private static final Pattern INTERNAL = Pattern.compile(
            "(?i)\\b(evidence_form|requirement_id|requires_actual_experience|response_excerpt|"
            + "criterion_id|resolves_contradiction|unresolved_aspects)\\b|"
            + "(checks|observations)\\s*[:=]\\s*\\[|</?think>");

    private PublicFeedback() {}

    public static boolean invalid(String text) {
        return text != null && (text.length() > MAX_REASON || INTERNAL.matcher(text).find());
    }

    public static String safe(String text) {
        return invalid(text) ? FALLBACK : text;
    }

    public static JsonNode clean(JsonNode tree) {
        if (tree == null || !tree.isContainerNode()) return tree;
        if (tree instanceof ObjectNode object) {
            for (String key : FEEDBACK) {
                JsonNode value = object.path(key);
                if (value.isTextual() && invalid(value.asText())) object.put(key, FALLBACK);
            }
            for (String key : FINDINGS) {
                if (object.path(key) instanceof ArrayNode items) cleanFindings(items);
            }
        }
        tree.forEach(PublicFeedback::clean);
        return tree;
    }

    private static void cleanFindings(ArrayNode items) {
        for (int i = 0; i < items.size(); i++) {
            if (items.get(i).isTextual() && invalid(items.get(i).asText())) {
                items.set(i, items.textNode(FALLBACK));
            }
        }
    }
}
