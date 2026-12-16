package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.evidence.CalibrationPolicy;
import fit.iuh.modules.evidence.PublicFeedback;
import fit.iuh.modules.session.entity.Session;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.util.*;

/** Deterministic read model. CV priors and unfinished runs never become observed ability. */
@Component
@RequiredArgsConstructor
public class CompetencyProjection {
    static final String NONE = "NOT_ASSESSED", INSUFFICIENT = "INSUFFICIENT_EVIDENCE";
    static final String AT = "DEMONSTRATED_AT_TARGET", ABOVE = "DEMONSTRATED_ABOVE_TARGET";
    static final String BELOW = "DEMONSTRATED_BELOW_TARGET", NOT_DEMONSTRATED = "NOT_DEMONSTRATED";
    static final String VERIFY = "NEEDS_VERIFICATION", PARTIAL = "PARTIALLY_ASSESSED";
    private final EvidenceJson json;

    public record Source(String sessionId, int attemptNumber, String assessedAt) {}
    public record Evidence(Source source, String turnId, String question, String responseExcerpt,
                           String rationale, String performance, Integer questionDepth, Integer questionDifficulty,
                           String evidenceRole, String variantId, boolean independent) {}
    public record Criterion(String id, boolean essential, String atTarget, String assessment,
                            Source lastAssessment, List<Evidence> evidence, String trend, List<String> questionModes) {}
    public record Objective(String id, String claim, String assessment, Source lastChecked,
                            Source lastAssessment, String explanation, List<Criterion> criteria,
                            Integer targetDepth, Integer targetDifficulty) {}
    public record ProgressPoint(String sessionId, int attemptNumber, String assessedAt, String kind,
                                int essentialCriteriaMet, int essentialCriteriaTotal, int weightedReadinessPercent) {}
    public record Skill(String skillId, String baselineAlignment, String assessment, List<Objective> objectives) {}
    public record View(int completedAttempts, int incompatibleAssessments, List<Skill> skills,
                       int practiceAttempts, List<ProgressPoint> timeline) {
        public View(int completedAttempts, int incompatibleAssessments, List<Skill> skills) {
            this(completedAttempts, incompatibleAssessments, skills, 0, List.of());
        }
    }

    private record BaselineSkill(String skillCode, String alignment, double importanceWeight) {}
    private record Signal(String assessment, Source source, Set<String> contexts) {}
    private record Resolution(String assessment, Source source) {}

    private static class CriterionState {
        final JsonNode definition;
        final List<String> questionModes;
        final List<Signal> signals = new ArrayList<>();
        final Map<String, Evidence> evidence = new LinkedHashMap<>();
        Source lastChecked;
        CriterionState(JsonNode definition, JsonNode modes, int index) {
            this.definition = definition;
            this.questionModes = modes.isArray() && !modes.isEmpty()
                    ? modes.valueStream().filter(mode -> covers(mode.path("criterion_indices"), index))
                        .map(mode -> mode.path("mode").asText()).distinct().toList()
                    : null;
        }
        private static boolean covers(JsonNode indices, int index) {
            // The session planner treats an omitted or empty list as covering all criteria.
            return indices.isEmpty() || indices.valueStream().anyMatch(item -> item.asInt(-1) == index);
        }
        Criterion view(boolean showTarget) {
            Resolution current = resolve(signals);
            String assessment = NONE.equals(current.assessment()) && !evidence.isEmpty()
                    ? INSUFFICIENT : current.assessment();
            return new Criterion(definition.path("criterion_id").asText(),
                    definition.path("essential").asBoolean(true), showTarget ? criterionTargetForDisplay(definition) : "",
                    assessment, current.source(), List.copyOf(evidence.values()), trend(current), questionModes);
        }
        private String trend(Resolution current) {
            if (!VERIFY.equals(current.assessment()) || signals.isEmpty()) return null;
            if (lastChecked != null && !lastChecked.equals(current.source())) return null;
            String latest = signals.getLast().assessment();
            if (VERIFY.equals(latest)) return null;
            for (int i = signals.size() - 2; i >= 0; i--) {
                String previous = signals.get(i).assessment();
                if (VERIFY.equals(previous)) return null;
                if (positive(previous) != positive(latest))
                    return positive(latest) ? "IMPROVING" : "DECLINING";
            }
            return null;
        }
    }

    private static class ObjectiveState {
        final JsonNode definition;
        final Map<String, CriterionState> criteria = new LinkedHashMap<>();
        final List<Signal> signals = new ArrayList<>();
        Source lastChecked;
        ObjectiveState(JsonNode definition) {
            this.definition = definition;
            int index = 0;
            for (JsonNode criterion : definition.path("criteria"))
                criteria.put(criterion.path("criterion_id").asText(),
                        new CriterionState(criterion, definition.path("suitable_modes"), index++));
        }
        Objective view(boolean includeUnassessedTargets) {
            boolean showTargets = includeUnassessedTargets || lastChecked != null;
            List<Criterion> items = criteria.values().stream().map(criterion -> criterion.view(showTargets)).toList();
            Resolution current = resolve(signals);
            String status = current.assessment();
            Source basis = current.source();
            if (items.stream().anyMatch(c -> c.essential() && VERIFY.equals(c.assessment()))) status = VERIFY;
            if (Set.of(AT, ABOVE, BELOW, NOT_DEMONSTRATED).contains(status) && basis != null) {
                Source previousBasis = basis;
                boolean previousPositive = positive(status);
                if (items.stream().anyMatch(c -> c.essential() && c.lastAssessment() != null
                        && c.lastAssessment().attemptNumber() > previousBasis.attemptNumber()
                        && Set.of(AT, BELOW, NOT_DEMONSTRATED).contains(c.assessment()) && positive(c.assessment()) != previousPositive))
                    status = INSUFFICIENT;
            }
            List<Criterion> essentialItems = items.stream().filter(Criterion::essential).toList();
            if (!positive(status) && !essentialItems.isEmpty()
                    && essentialItems.stream().allMatch(c -> positive(c.assessment()))) {
                status = AT;
                basis = null;
                for (Criterion criterion : essentialItems) basis = newer(basis, criterion.lastAssessment());
            }
            if (NONE.equals(status) && lastChecked != null) status = INSUFFICIENT;
            if (basis == null || VERIFY.equals(status)) {
                for (Criterion criterion : items) basis = newer(basis, criterion.lastAssessment());
            }
            boolean improvingOnly = VERIFY.equals(status)
                    && items.stream().anyMatch(c -> "IMPROVING".equals(c.trend()))
                    && items.stream().filter(c -> c.essential() && VERIFY.equals(c.assessment()))
                            .allMatch(c -> "IMPROVING".equals(c.trend()));
            String explanation = VERIFY.equals(status)
                    ? (improvingOnly
                        ? "Lượt mới nhất đã đạt yêu cầu (đang tiến bộ). Cần thêm một lượt xác nhận ở bối cảnh mới để khóa trạng thái Đáp ứng yêu cầu."
                        : "Có bằng chứng mâu thuẫn. Cần hai lượt xác nhận nhất quán về sau ở các bối cảnh độc lập để cập nhật kết luận.")
                    : NONE.equals(status) ? "Nội dung này chưa được kiểm tra; không được xem là điểm yếu."
                    : INSUFFICIENT.equals(status) ? "Đã kiểm tra nhưng chưa đủ bằng chứng độc lập để kết luận theo yêu cầu JD."
                    : lastChecked != null && basis != null && lastChecked.attemptNumber() > basis.attemptNumber()
                        ? "Giữ kết luận đã có: lượt kiểm tra mới chưa bổ sung đủ bằng chứng để thay đổi."
                        : "Kết luận dựa trên bằng chứng phỏng vấn theo bộ tiêu chí của hồ sơ.";
            return new Objective(definition.path("objective_id").asText(), definition.path("claim").asText(),
                    status, lastChecked, basis, explanation, items, number(definition, "target_depth"),
                    number(definition, "target_difficulty"));
        }
    }

    public View project(ApplicationProfile profile, List<ProfileSkill> profileSkills, List<Session> attempts) {
        return project(profile, profileSkills, attempts, false);
    }

    public View project(ApplicationProfile profile, List<ProfileSkill> profileSkills, List<Session> attempts,
                        boolean includeUnassessedTargets) {
        Map<String, BaselineSkill> baseline = new LinkedHashMap<>();
        if (profileSkills != null) {
            for (ProfileSkill skill : profileSkills) {
                double weight = skill.getImportanceWeight() == null ? 0.5 : skill.getImportanceWeight().doubleValue();
                String alignment = skill.getSemanticAlignment() == null ? "MISSING" : skill.getSemanticAlignment().name();
                baseline.put(skill.getSkillCode(), new BaselineSkill(skill.getSkillCode(), alignment, weight));
            }
        }
        Map<String, ObjectiveState> objectives = new LinkedHashMap<>();
        JsonNode blueprint = null;
        if (profile.getBlueprintJson() != null) {
            blueprint = json.read(profile.getBlueprintJson());
            for (JsonNode definition : blueprint.path("objectives")) {
                if (baseline.containsKey(definition.path("skill_id").asText()))
                    objectives.put(definition.path("objective_id").asText(), new ObjectiveState(definition));
            }
        }
        int completed = 0, incompatible = 0, practice = 0;
        List<ProgressPoint> timeline = new ArrayList<>();
        for (Session attempt : attempts.stream().sorted(Comparator.comparingInt(s -> s.getAttemptNumber() == null ? 0 : s.getAttemptNumber())).toList()) {
            if (profile.getTargetSeniority() != null && !Objects.equals(profile.getBlueprintRevision(), attempt.getBlueprintRevision())) {
                if (attempt.getSnapshotJson() != null) incompatible++;
                continue;
            }
            if (attempt.getSnapshotJson() == null || attempt.getPublicJson() == null) continue;
            JsonNode snapshot = json.read(attempt.getSnapshotJson()), visible = json.read(attempt.getPublicJson());
            if (!snapshot.path("is_finished").asBoolean() || !visible.path("is_finished").asBoolean()
                    || visible.path("pending_evaluations").asInt() > 0) continue;
            if (!CalibrationPolicy.valid(snapshot) || (blueprint != null && blueprint.hasNonNull("calibration_version")
                    && (!blueprint.path("calibration_version").equals(snapshot.path("calibration_version"))
                    || !blueprint.path("seniority").equals(snapshot.path("seniority"))))) {
                incompatible++;
                continue;
            }
            Map<String, JsonNode> turns = new HashMap<>();
            for (JsonNode turn : snapshot.path("turns")) turns.put(turn.path("turn_id").asText(), turn);
            if (turns.values().stream().noneMatch(turn -> !turn.path("answer").asText("").isBlank())) continue;
            if ("PRACTICE".equals(snapshot.path("config").path("session_purpose").asText("ASSESSMENT"))) {
                practice++;
                continue;
            }
            completed++;
            String sessionIdStr = attempt.getId().toString();
            Source source = new Source(sessionIdStr, attempt.getAttemptNumber(),
                    attempt.getEndedAt() == null ? null : attempt.getEndedAt().toString());
            JsonNode target = snapshot.path("recheck_target");
            for (var entry : objectives.entrySet()) {
                if (target.isObject() && !entry.getKey().equals(target.path("objective_id").asText())) continue;
                ObjectiveState objective = entry.getValue();
                JsonNode state = snapshot.path("objectives").path(entry.getKey());
                if (state.isMissingNode()) continue;
                if (!compatible(objective.definition, state.path("objective"))) { incompatible++; continue; }
                boolean visited = turns.values().stream().anyMatch(turn -> entry.getKey().equals(turn.path("objective_id").asText())
                        && !turn.path("answer").asText("").isBlank());
                if (!visited || "EXCLUDED".equals(state.path("lifecycle").asText())) continue;
                objective.lastChecked = source;
                Set<String> contexts = new LinkedHashSet<>();
                boolean hasEvidence = false;
                for (var criterionEntry : objective.criteria.entrySet()) {
                    String criterionId = criterionEntry.getKey();
                    if (target.isObject() && !criterionId.equals(target.path("criterion_id").asText())) continue;
                    CriterionState criterion = criterionEntry.getValue();
                    boolean calibrated = objective.definition.hasNonNull("target_difficulty");
                    if (calibrated && !"v1".equals(snapshot.path("calibration_version").asText())) continue;
                    List<JsonNode> accepted = new ArrayList<>();
                    for (JsonNode evidence : state.path("evidence_history")) {
                        JsonNode turn = turns.get(evidence.path("turn_id").asText());
                        if (turn != null && criterionId.equals(evidence.path("criterion_id").asText())
                                && entry.getKey().equals(turn.path("objective_id").asText())) criterion.lastChecked = source;
                        if (calibrated && criterionId.equals(evidence.path("criterion_id").asText())
                                && CalibrationPolicy.matches(evidence, turn, objective.definition))
                            addEvidence(criterion, source, turn, evidence);
                        if (!validEvidence(evidence, turn, objective.definition, criterionId)) continue;
                        accepted.add(evidence);
                        String context = normalize(evidence.path("evidence_scope").asText());
                        if (!context.isBlank()) contexts.add(context);
                        if (!calibrated) addEvidence(criterion, source, turn, evidence);
                    }
                    if (accepted.isEmpty()) continue;
                    boolean contradictory = contains(state.path("contradictions"), criterionId);
                    String reported = reportedCriterion(visible, entry.getKey(), criterionId);
                    if (target.isObject() && !contradictory && !isConclusive(reported)) continue;
                    JsonNode finalEvidence = state.path("criterion_results").path(criterionId);
                    JsonNode last = accepted.getLast();
                    for (JsonNode evidence : accepted) {
                        if (evidence.equals(finalEvidence)) last = evidence;
                    }
                    boolean explicitInability = last.path("explicit_inability").asBoolean(false);
                    String lastPerf = last.path("performance").asText();
                    String status = contradictory ? VERIFY
                            : "BELOW".equals(lastPerf) ? BELOW
                            : explicitInability ? NOT_DEMONSTRATED : AT;
                    // Legacy reports may omit per-criterion conclusions; a terminal negative objective still corroborates them.
                    String conclusion = reported.isEmpty() ? state.path("assessment").asText() : reported;
                    if (calibrated && !contradictory) {
                        if (positive(status) && (!last.equals(finalEvidence) || last.path("explicit_inability").asBoolean()))
                            continue;
                        if (negative(status)) {
                            int minimum = Math.max(2, snapshot.at("/policy/min_failure_contexts").asInt(2));
                            status = failureStatus(state, turns, criterionId, minimum);
                            if (!negative(status)) continue;
                        }
                        if (AT.equals(status) && hasExtension(state, turns, criterionId)) status = ABOVE;
                    }
                    if (negative(status) && !negative(conclusion)) continue;
                    hasEvidence = true;
                    Set<String> criterionContexts = new LinkedHashSet<>();
                    String context = normalize(last.path("evidence_scope").asText());
                    if (!context.isBlank()) criterionContexts.add(context);
                    criterion.signals.add(new Signal(status, source, criterionContexts));
                }
                String assessment = state.path("assessment").asText();
                if (ABOVE.equals(assessment) && !hasExtensionEvidence(state, turns, objective.definition)) assessment = AT;
                if (hasEvidence && Set.of(AT, ABOVE, BELOW, NOT_DEMONSTRATED).contains(assessment)) {
                    boolean allRequiredSupported = objective.criteria.values().stream()
                            .filter(c -> c.definition.path("essential").asBoolean(true))
                            .allMatch(c -> !c.signals.isEmpty() && c.signals.getLast().source().equals(source)
                                    && positive(c.signals.getLast().assessment()));
                    boolean hasRequiredFailure = objective.criteria.values().stream()
                            .filter(c -> c.definition.path("essential").asBoolean(true))
                            .anyMatch(c -> !c.signals.isEmpty() && c.signals.getLast().source().equals(source)
                                    && Set.of(BELOW, NOT_DEMONSTRATED).contains(c.signals.getLast().assessment()));
                    if (positive(assessment) ? allRequiredSupported : hasRequiredFailure)
                        objective.signals.add(new Signal(assessment, source, contexts));
                }
            }
            timeline.add(snapshotProgress(source, target.isObject() ? "RECHECK" : "ASSESSMENT", baseline, objectives));
        }
        List<Skill> skills = new ArrayList<>();
        for (var entry : baseline.entrySet()) {
            List<Objective> items = objectives.values().stream()
                    .filter(o -> entry.getKey().equals(o.definition.path("skill_id").asText()))
                    .map(o -> o.view(includeUnassessedTargets)).toList();
            String status = skillAssessment(items);
            skills.add(new Skill(entry.getKey(), entry.getValue().alignment(), status, items));
        }
        return new View(completed, incompatible, skills, practice, List.copyOf(timeline));
    }

    private static ProgressPoint snapshotProgress(
            Source source, String kind, Map<String, BaselineSkill> baseline, Map<String, ObjectiveState> objectives) {
        int met = 0, total = 0, weightedMet = 0, weightedTotal = 0;
        for (ObjectiveState objective : objectives.values()) {
            String skillId = objective.definition.path("skill_id").asText("");
            double importance = baseline.containsKey(skillId) ? baseline.get(skillId).importanceWeight() : 0.5;
            int weight = importance >= 0.7 ? 2 : 1;
            for (CriterionState criterion : objective.criteria.values()) {
                if (!criterion.definition.path("essential").asBoolean(true)) continue;
                total++;
                weightedTotal += weight;
                if (positive(resolve(criterion.signals).assessment())) {
                    met++;
                    weightedMet += weight;
                }
            }
        }
        int readiness = weightedTotal == 0 ? 0 : (int) Math.round((weightedMet * 100.0) / weightedTotal);
        return new ProgressPoint(source.sessionId(), source.attemptNumber(), source.assessedAt(), kind, met, total, readiness);
    }

    private static String reportedCriterion(JsonNode visible, String objectiveId, String criterionId) {
        for (JsonNode objective : visible.path("report").path("objectives")) {
            if (!objectiveId.equals(objective.path("objective_id").asText())) continue;
            for (JsonNode criterion : objective.path("criteria"))
                if (criterionId.equals(criterion.path("criterion_id").asText()))
                    return criterion.path("assessment").asText();
        }
        return "";
    }

    private static boolean isConclusive(String value) { return positive(value) || negative(value); }

    private static boolean negative(String value) { return BELOW.equals(value) || NOT_DEMONSTRATED.equals(value); }

    public static boolean compatible(JsonNode expected, JsonNode actual) {
        if (expected.hasNonNull("target_difficulty") || actual.hasNonNull("target_difficulty")) {
            for (String key : List.of("target_difficulty", "difficulty_profile", "difficulty_basis", "suitable_modes"))
                if (!expected.path(key).equals(actual.path(key))) return false;
            if (expected.path("extension_depth").asInt(0) != actual.path("extension_depth").asInt(0)) return false;
        }
        if (!expected.path("objective_id").equals(actual.path("objective_id"))
                || !expected.path("skill_id").equals(actual.path("skill_id"))
                || !sameCriteria(expected.path("criteria"), actual.path("criteria"))
                || !expected.path("target_depth").equals(actual.path("target_depth"))) return false;
        String expectedFingerprint = expected.path("rubric_fingerprint").asText();
        String actualFingerprint = actual.path("rubric_fingerprint").asText();
        if (!expectedFingerprint.isBlank() && !actualFingerprint.isBlank()) {
            return expectedFingerprint.equals(actualFingerprint);
        }
        return !expected.path("criteria").isEmpty() && expected.path("target_depth").isInt();
    }

    private static boolean sameCriteria(JsonNode expected, JsonNode actual) {
        if (expected.equals(actual)) return true;
        if (!expected.isArray() || !actual.isArray() || expected.size() != actual.size()) return false;
        for (int i = 0; i < expected.size(); i++) {
            if (!scoringCriterion(expected.get(i)).equals(scoringCriterion(actual.get(i)))) {
                return false;
            }
        }
        return true;
    }

    private static JsonNode scoringCriterion(JsonNode criterion) {
        ObjectNode copy = criterion.deepCopy();
        String atTarget = scoringTarget(criterion);
        if (atTarget.isEmpty()) copy.remove("at_target");
        else copy.put("at_target", atTarget);
        String expected = criterion.path("expected_evidence").asText("");
        if (expected.isEmpty() || atTarget.equals(expected)) copy.remove("expected_evidence");
        copy.remove("description");
        return copy;
    }

    private static String scoringTarget(JsonNode criterion) {
        String target = criterion.path("at_target").asText("");
        if (!target.isEmpty()) return target;
        String expected = criterion.path("expected_evidence").asText("");
        return expected.isEmpty() ? criterion.path("description").asText("") : expected;
    }

    public static String criterionTargetForDisplay(JsonNode criterion) {
        String target = scoringTarget(criterion);
        String legacyPrefix = "Thể hiện được yêu cầu «";
        String legacySuffix = "» trong câu trả lời hoặc bài làm.";
        if (target.startsWith(legacyPrefix) && target.endsWith(legacySuffix)) {
            target = target.substring(legacyPrefix.length(), target.length() - legacySuffix.length());
        }
        if (target.equalsIgnoreCase("Basic to intermediate knowledge of Java and object-oriented programming (OOP).")
                || target.equalsIgnoreCase("Basic to intermediate knowledge of Java and object-oriented programming (OOP)")) {
            return "Giải thích một khái niệm lập trình hướng đối tượng (OOP) bằng ví dụ Java và chỉ ra "
                    + "cách áp dụng khái niệm đó trong ví dụ. Có thể chọn đóng gói, kế thừa hoặc đa hình.";
        }
        return target;
    }

    private static Integer number(JsonNode node, String field) {
        return node.path(field).isInt() ? node.path(field).intValue() : null;
    }

    private static void addEvidence(CriterionState criterion, Source source, JsonNode turn, JsonNode ev) {
        String key = source.sessionId() + ":" + ev.path("turn_id").asText() + ":" + ev.path("criterion_id").asText();
        criterion.evidence.put(key, new Evidence(source, ev.path("turn_id").asText(),
                turn.at("/question/text").asText(), ev.path("response_excerpt").asText(),
                PublicFeedback.safe(ev.path("rationale").asText()), ev.path("performance").asText(), number(ev, "question_depth"),
                number(ev, "question_difficulty"), ev.path("evidence_role").asText(null),
                ev.path("variant_id").asText(null), ev.path("independent").asBoolean()));
    }

    private static String failureStatus(JsonNode state, Map<String, JsonNode> turns, String key, int minimum) {
        Set<String> scopes = new HashSet<>();
        boolean substantive = false, supported = false, failed = false;
        for (JsonNode ev : state.path("evidence_history")) {
            if ("EXTENSION".equals(ev.path("evidence_role").asText())) continue;
            JsonNode turn = turns.get(ev.path("turn_id").asText());
            if (!validEvidenceAtDepth(ev, turn, state.path("objective"), key, ev.path("question_depth").asInt())) continue;
            String scope = normalize(ev.path("evidence_scope").asText());
            if (!scope.isBlank()) scopes.add(scope);
            substantive |= Set.of("SUPPORTS", "CONTRADICTS").contains(ev.path("observation").asText());
            boolean pass = "SUPPORTS".equals(ev.path("observation").asText())
                    && Set.of("AT_TARGET", "ABOVE").contains(ev.path("performance").asText());
            supported |= pass;
            failed |= !pass && "TARGET".equals(ev.path("evidence_role").asText());
        }
        if (!substantive || !failed || scopes.size() < minimum) return INSUFFICIENT;
        return supported ? BELOW : NOT_DEMONSTRATED;
    }

    private static boolean validEvidence(JsonNode evidence, JsonNode turn, JsonNode objective, String criterionId) {
        if (objective.hasNonNull("target_difficulty") && !"TARGET".equals(evidence.path("evidence_role").asText()))
            return false;
        if (evidence.path("is_extension").asBoolean(false)
                || (turn != null && "PROBE_DEEPER".equals(turn.path("action").asText()))) {
            return false;
        }
        return validEvidenceAtDepth(evidence, turn, objective, criterionId, objective.path("target_depth").asInt(-1));
    }

    private static boolean validEvidenceAtDepth(JsonNode evidence, JsonNode turn, JsonNode objective, String criterionId, int depth) {
        if (objective.hasNonNull("target_difficulty") && !CalibrationPolicy.matches(evidence, turn, objective))
            return false;
        if (turn == null || !criterionId.equals(evidence.path("criterion_id").asText())
                || !objective.path("objective_id").asText().equals(turn.path("objective_id").asText())
                || !evidence.path("independent").asBoolean(false)
                || !objective.path("target_depth").isInt() || !evidence.path("question_depth").isInt()
                || evidence.path("question_depth").asInt() != depth) return false;
        String performance = evidence.path("performance").asText(), observation = evidence.path("observation").asText();
        boolean explicitInability = evidence.path("explicit_inability").asBoolean(false);
        boolean validSubstantive = Set.of("AT_TARGET", "ABOVE", "BELOW").contains(performance)
                && Set.of("SUPPORTS", "CONTRADICTS").contains(observation)
                && (!"CONTRADICTS".equals(observation) || "BELOW".equals(performance));
        boolean validInability = explicitInability
                && "NO_EVIDENCE".equals(observation)
                && "UNDETERMINED".equals(performance);
        if (!validSubstantive && !validInability) return false;
        String excerpt = evidence.path("response_excerpt").asText();
        return !excerpt.isBlank() && turn.path("answer").asText("").contains(excerpt);
    }

    private static boolean hasExtension(JsonNode state, Map<String, JsonNode> turns, String key) {
        boolean supported = false;
        for (JsonNode ev : state.path("evidence_history")) {
            if (!"EXTENSION".equals(ev.path("evidence_role").asText())) continue;
            JsonNode turn = turns.get(ev.path("turn_id").asText());
            if (!validEvidenceAtDepth(ev, turn, state.path("objective"), key, ev.path("question_depth").asInt())) continue;
            if (!"SUPPORTS".equals(ev.path("observation").asText()) || !"ABOVE".equals(ev.path("performance").asText()))
                return false;
            supported = true;
        }
        return supported;
    }

    private static boolean hasExtensionEvidence(JsonNode state, Map<String, JsonNode> turns, JsonNode objective) {
        if (objective.hasNonNull("target_difficulty")) {
            for (JsonNode c : objective.path("criteria"))
                if (c.path("essential").asBoolean(true) && !hasExtension(state, turns, c.path("criterion_id").asText()))
                    return false;
            return true;
        }
        int depth = objective.path("extension_depth").asInt(-1);
        int target = objective.path("target_depth").asInt(-1);
        boolean allowL4Stretch = target == 4 && depth == 4;
        if (depth <= target && !allowL4Stretch) return false;
        for (JsonNode criterion : objective.path("criteria")) {
            if (!criterion.path("essential").asBoolean(true)) continue;
            boolean found = false;
            for (JsonNode evidence : state.path("evidence_history")) {
                JsonNode turn = turns.get(evidence.path("turn_id").asText());
                boolean isStretchTurn = !allowL4Stretch
                        || evidence.path("is_extension").asBoolean(false)
                        || (turn != null && "PROBE_DEEPER".equals(turn.path("action").asText()));
                if (isStretchTurn
                        && "ABOVE".equals(evidence.path("performance").asText())
                        && "SUPPORTS".equals(evidence.path("observation").asText())
                        && validEvidenceAtDepth(evidence, turn, objective,
                            criterion.path("criterion_id").asText(), depth)) found = true;
            }
            if (!found) return false;
        }
        return true;
    }

    private static Resolution resolve(List<Signal> signals) {
        Signal current = null;
        boolean conflict = false;
        Set<String> contexts = new HashSet<>();
        Set<String> attempts = new HashSet<>();
        for (Signal signal : signals) {
            if (VERIFY.equals(signal.assessment())) {
                current = signal; conflict = true; contexts.clear(); attempts.clear(); continue;
            }
            if (positive(signal.assessment())) {
                // One independent passing attempt at target depth confirms recovery from prior failure or conflict.
                conflict = false; contexts.clear(); attempts.clear();
                current = signal;
                continue;
            }
            if (current != null && (VERIFY.equals(current.assessment()) || positive(current.assessment()) != positive(signal.assessment()))) {
                conflict = true; contexts.clear(); attempts.clear();
            }
            if (!signal.contexts().isEmpty() && Collections.disjoint(contexts, signal.contexts())) {
                contexts.addAll(signal.contexts()); attempts.add(signal.source().sessionId());
            }
            current = signal;
            if (conflict && attempts.size() >= 2) conflict = false;
        }
        return current == null ? new Resolution(NONE, null) : new Resolution(conflict ? VERIFY : current.assessment(), current.source());
    }

    private static boolean positive(String value) { return AT.equals(value) || ABOVE.equals(value); }
    private static Source newer(Source a, Source b) {
        return a == null ? b : b == null || a.attemptNumber() >= b.attemptNumber() ? a : b;
    }
    private static boolean contains(JsonNode values, String value) {
        for (JsonNode item : values) if (value.equals(item.asText())) return true;
        return false;
    }
    private static String normalize(String value) { return value.strip().toLowerCase(Locale.ROOT).replaceAll("\\s+", " "); }
    private static String skillAssessment(List<Objective> objectives) {
        if (objectives.isEmpty() || objectives.stream().allMatch(o -> NONE.equals(o.assessment()))) return NONE;
        if (objectives.stream().anyMatch(o -> VERIFY.equals(o.assessment()))) return VERIFY;
        if (objectives.stream().anyMatch(o -> BELOW.equals(o.assessment()) || NOT_DEMONSTRATED.equals(o.assessment()))) return BELOW;
        if (objectives.stream().allMatch(o -> positive(o.assessment())))
            return objectives.stream().allMatch(o -> ABOVE.equals(o.assessment())) ? ABOVE : AT;
        if (objectives.stream().anyMatch(o -> positive(o.assessment()))) return PARTIAL;
        return INSUFFICIENT;
    }
}
