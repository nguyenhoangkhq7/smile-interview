package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.skillgap.client.SkillGapClient;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Objects;
import java.util.regex.Pattern;

/** Resolves the C2 contract once, before the immutable interview snapshot is created. */
@Component
@RequiredArgsConstructor
public class EvidenceInputs {
    private static final List<String> INTERVIEW_FIELDS = List.of(
            "jd_skill_id", "required_proficiency", "importance_weight",
            "priority", "job_tasks", "jd_task_coverage", "cv_evidence_spans");
    private static final List<String> PERSONALIZATION_FIELDS = List.of(
            "jd_skill_name", "matched_cv_skill_name", "semantic_alignment", "context_job");
    private static final List<String> RETIRED_OBJECTIVE_FIELDS = List.of(
            "required_proficiency", "extension_criterion_ids", "inferred",
            "rubric_version", "rubric_fingerprint");
    private static final List<String> RETIRED_SUITABLE_MODE_FIELDS = List.of("rationale");
    private static final Pattern WHITESPACE = Pattern.compile("\\s+", Pattern.UNICODE_CHARACTER_CLASS);
    private static final Pattern WORDS = Pattern.compile("\\S+", Pattern.UNICODE_CHARACTER_CLASS);

    private final SkillGapClient gaps;
    private final ProfileRubricSyncService rubricSync;
    private final EvidenceJson json;

    public JsonNode revision(java.util.UUID profileId, int revision) {
        String payload = rubricSync.readRevision(profileId, revision);
        if (payload == null) throw new ResponseStatusException(HttpStatus.CONFLICT, "Không tìm thấy bộ tiêu chí nguồn.");
        return leanBlueprint(json.read(payload));
    }

    public JsonNode skills(Session session) {
        var profile = session.getApplicationProfile();
        if (profile != null) {
            return profileSkills(rubricSync.reconstructSkillsNode(profile.getId()));
        }
        var resume = session.getEffectiveResume();
        var jd = session.getEffectiveJobDescription();
        if (resume == null || jd == null) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY,
                    "CV and JD are required to prepare the evidence interview; clone with the original documents");
        }
        var result = gaps.analyzeGap(session.getId().toString(), resume.getRawText(), jd.getRawText());
        if (result == null || result.skills() == null || result.skills().isEmpty()) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_ENTITY, "No JD skills available for interview");
        }
        return selectSkills(json.tree(result.skills()), false);
    }

    public static ArrayNode profileSkills(JsonNode rawSkills) {
        return selectSkills(rawSkills, true);
    }

    private static ArrayNode selectSkills(JsonNode skills, boolean personalize) {
        var result = JsonNodeFactory.instance.arrayNode();
        for (JsonNode skill : skills) {
            var selected = result.addObject();
            copyFields(skill, selected, INTERVIEW_FIELDS);
            // Editing advice is for the applicant only and must not become interview evidence.
            if (selected.has("job_tasks")) {
                JsonNode tasks = selected.get("job_tasks").deepCopy();
                for (var task : tasks) {
                    if (task.path("cv_review") instanceof ObjectNode review) review.remove("cv_suggestion");
                }
                selected.set("job_tasks", tasks);
            }
            var legacySpans = skill.path("jd_evidence_spans");
            if (skill.path("job_tasks").isEmpty() && legacySpans.isArray() && !legacySpans.isEmpty()) {
                selected.set("jd_evidence_spans", legacySpans);
            }
            if (personalize) copyFields(skill, selected, PERSONALIZATION_FIELDS);
        }
        return result;
    }

    private static void copyFields(JsonNode source, ObjectNode selected, List<String> fields) {
        for (String field : fields) {
            if (source.hasNonNull(field)) selected.set(field, source.get(field));
        }
    }

    static ObjectNode verificationSources(Session session, JsonNode skills) {
        var resume = session.getEffectiveResume();
        var job = session.getEffectiveJobDescription();
        return verificationSources(skills, resume == null ? null : resume.getRawText(),
                job == null ? null : job.getRawText());
    }

    public static ObjectNode verificationSources(JsonNode skills, String cvText, String jdText) {
        var cv = DocumentText.from(cvText);
        var jd = DocumentText.from(jdText);
        var sources = JsonNodeFactory.instance.objectNode();
        if (cvText != null && !cvText.isBlank()) sources.put("cv_document", cvText);
        if (jdText != null && !jdText.isBlank()) sources.put("jd_document", jdText);
        var cvSources = sources.putObject("cv");
        var jdSources = sources.putObject("jd");
        for (JsonNode skill : skills) {
            addVerifiedSpans(cvSources, skill.path("cv_evidence_spans"), cv);
            addVerifiedSpans(jdSources, skill.path("jd_evidence_spans"), jd);
            for (JsonNode task : skill.path("job_tasks")) {
                addVerifiedSpans(jdSources, task.path("evidence_spans"), jd);
            }
        }
        return sources;
    }

    private static void addVerifiedSpans(ObjectNode result, JsonNode spans, DocumentText document) {
        for (JsonNode span : spans) {
            if (!span.isTextual() || result.has(span.textValue())) continue;
            var excerpt = document.excerpt(span.textValue());
            if (excerpt != null) result.put(span.textValue(), excerpt);
        }
    }

    private record DocumentText(String original, String collapsed, int[] offsets) {
        static DocumentText from(String text) {
            String original = Objects.requireNonNullElse(text, "");
            var collapsed = new StringBuilder(original.length());
            int[] offsets = new int[original.length()];
            var words = WORDS.matcher(original);
            while (words.find()) {
                if (!collapsed.isEmpty()) collapsed.append(' ');
                for (int index = words.start(); index < words.end(); index++) {
                    offsets[collapsed.length()] = index;
                    collapsed.append(original.charAt(index));
                }
            }
            return new DocumentText(original, collapsed.toString(), offsets);
        }

        String excerpt(String span) {
            String needle = WHITESPACE.matcher(span).replaceAll(" ").strip();
            if (needle.isEmpty()) return null;
            if (original.contains(span)) return span;
            int start = collapsed.indexOf(needle);
            if (start < 0) return null;
            return original.substring(offsets[start], offsets[start + needle.length() - 1] + 1);
        }
    }

    public static boolean hasTaskContract(JsonNode skills) {
        if (skills == null || !skills.isArray() || skills.isEmpty()) return false;
        for (JsonNode skill : skills) {
            if (!skill.path("job_tasks").isArray()
                    || (skill.hasNonNull("jd_evidence_spans") && !skill.get("jd_evidence_spans").isArray())
                    || !skill.path("importance_weight").isNumber()) return false;
        }
        return true;
    }

    public static boolean hasIncompleteJdCoverage(JsonNode skills) {
        for (JsonNode skill : skills) {
            if ("INCOMPLETE".equals(skill.path("jd_task_coverage").asText())) return true;
        }
        return false;
    }

    public static JsonNode leanBlueprint(JsonNode blueprint) {
        if (blueprint == null || !blueprint.isObject()) return blueprint;
        ObjectNode copy = blueprint.deepCopy();
        JsonNode objectives = copy.path("objectives");
        if (objectives.isArray()) {
            for (JsonNode obj : objectives) {
                if (!(obj instanceof ObjectNode objective)) continue;
                for (String retired : RETIRED_OBJECTIVE_FIELDS) objective.remove(retired);
                JsonNode modes = objective.path("suitable_modes");
                if (modes.isArray()) {
                    for (JsonNode mode : modes) {
                        if (mode instanceof ObjectNode m) {
                            for (String retired : RETIRED_SUITABLE_MODE_FIELDS) m.remove(retired);
                        }
                    }
                }
            }
        }
        return copy;
    }
}
