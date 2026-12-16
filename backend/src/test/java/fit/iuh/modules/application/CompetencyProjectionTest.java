package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.*;
import fit.iuh.modules.evidence.*;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionStatus;
import org.junit.jupiter.api.Test;
import java.math.BigDecimal;
import java.nio.file.Path;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.*;
import static org.assertj.core.api.Assertions.*;
import static fit.iuh.modules.application.CompetencyProjection.*;

class CompetencyProjectionTest {
    private final EvidenceJson json = new EvidenceJson(new ObjectMapper());
    private final CompetencyProjection projection = new CompetencyProjection(json);
    private final ApplicationProfile profile = new ApplicationProfile();
    private List<ProfileSkill> skills;
    private record Attempt(Session session, ObjectNode snapshot) {}

    CompetencyProjectionTest() {
        skills = List.of(
                ProfileSkill.builder().id(UUID.randomUUID()).skillCode("sql").semanticAlignment(AnalysisEnums.SemanticAlignment.MISSING).build(),
                ProfileSkill.builder().id(UUID.randomUUID()).skillCode("java").semanticAlignment(AnalysisEnums.SemanticAlignment.MATCH).build()
        );
        profile.setBlueprintJson(json.tree(Map.of("objectives", List.of(definition("sql"), definition("java")))).toString());
    }

    private JsonNodeFactory nodes() { return JsonNodeFactory.instance; }
    private ObjectNode definition(String skill) {
        return (ObjectNode) json.read("{\"objective_id\":\"" + skill + "-task\",\"skill_id\":\"" + skill
                + "\",\"claim\":\"Check " + skill + "\",\"target_depth\":3,\"rubric_fingerprint\":\"" + skill
                + "-rubric\",\"criteria\":[{\"criterion_id\":\"" + skill + "-c1\",\"description\":\"Explain the execution\","
                + "\"at_target\":\"Identify which operation uses the most time\",\"essential\":true}]}");
    }

    private Attempt attempt(int number, Map<String, String> assessments, String context) {
        ObjectNode snapshot = nodes().objectNode().put("is_finished", true);
        ObjectNode objectives = snapshot.putObject("objectives");
        ArrayNode turns = snapshot.putArray("turns");
        for (var entry : assessments.entrySet()) {
            String skill = entry.getKey(), assessment = entry.getValue();
            String turnId = "t" + number + "-" + skill;
            ObjectNode state = objectives.putObject(skill + "-task");
            state.set("objective", definition(skill));
            state.put("assessment", assessment).put("turns_spent", 1).put("lifecycle", "CLOSED");
            state.putArray("contradictions");
            boolean positive = AT.equals(assessment) || ABOVE.equals(assessment);
            ObjectNode evidence = nodes().objectNode().put("criterion_id", skill + "-c1").put("turn_id", turnId)
                    .put("independent", true).put("question_depth", 3).put("evidence_scope", context)
                    .put("response_excerpt", "EXPLAIN ANALYZE").put("rationale", "Grounded finding")
                    .put("observation", positive ? "SUPPORTS" : "CONTRADICTS")
                    .put("performance", positive ? "AT_TARGET" : "BELOW");
            if (INSUFFICIENT.equals(assessment)) evidence.put("observation", "NO_EVIDENCE").put("performance", "UNDETERMINED");
            state.putArray("evidence_history").add(evidence);
            state.putObject("criterion_results").set(skill + "-c1", evidence.deepCopy());
            ObjectNode turn = turns.addObject().put("turn_id", turnId).put("objective_id", skill + "-task")
                    .put("answer", "I use EXPLAIN ANALYZE to inspect the plan.");
            turn.putObject("question").put("text", "How would you diagnose this incident?");
        }
        Session session = Session.builder().id(UUID.randomUUID()).attemptNumber(number).applicationProfile(profile)
                .status(SessionStatus.COMPLETED).stateVersion(1L)
                .endedAt(LocalDateTime.of(2026, 11, 7, 10, number).toInstant(ZoneOffset.UTC)).build();
        return new Attempt(session, snapshot);
    }

    @Test void exposesQuestionModesForEachCriterionBeforeFirstAttempt() {
        var objective = definition("sql");
        objective.withArray("criteria").addObject().put("criterion_id", "sql-c2").put("essential", false);
        var modes = objective.putArray("suitable_modes");
        modes.addObject().put("mode", "DESIGN");
        modes.addObject().put("mode", "DEBUGGING").putArray("criterion_indices");
        modes.addObject().put("mode", "CODING").putArray("criterion_indices").add(1);
        profile.setBlueprintJson(json.tree(Map.of("objectives", List.of(objective))).toString());

        var criteria = sql(view()).objectives().getFirst().criteria();
        assertThat(criteria.getFirst().questionModes()).containsExactly("DESIGN", "DEBUGGING");
        assertThat(criteria.getLast().questionModes()).containsExactly("DESIGN", "DEBUGGING", "CODING");
    }

    @Test void missingModeMetadataIsUnknown() {
        assertThat(sql(view()).objectives().getFirst().criteria().getFirst().questionModes()).isNull();
    }

    @Test void pendingEvaluationsCannotPublishPartialReadiness() {
        var pending = attempt(1, Map.of("sql", AT), "first");
        pending.snapshot().put("pending_evaluations", 1);
        assertThat(view(pending).timeline()).isEmpty();
        pending.snapshot().remove("pending_evaluations");
        assertThat(view(pending).timeline()).hasSize(1);
    }

    private View view(Attempt... attempts) {
        for (Attempt attempt : attempts) {
            attempt.session().setSnapshotJson(attempt.snapshot().toString());
            attempt.session().setPublicJson(attempt.snapshot().toString());
        }
        return projection.project(profile, skills, Arrays.stream(attempts).map(Attempt::session).toList());
    }
    private Skill sql(View view) { return view.skills().getFirst(); }
    private ObjectNode state(Attempt attempt) { return (ObjectNode) attempt.snapshot().path("objectives").path("sql-task"); }

    private ObjectNode fixture(String name) throws Exception {
        return (ObjectNode) new ObjectMapper().readTree(Path.of("..", "tests", "fixtures", "interview", name).toFile());
    }

    private Attempt calibratedAttempt(JsonNode sample) throws Exception {
        var bp = fixture("calibrated_v1.json");
        ObjectNode objective = (ObjectNode) bp.at("/objectives/0");
        objective.put("extension_depth", 4);
        var variants = (ArrayNode) objective.at("/criteria/0/variants");
        variants.add(fixture("calibrated_evidence.json").get("extension"));
        profile.setBlueprintJson(bp.toString());
        var data = nodes().objectNode().put("is_finished", true).put("calibration_version", "v1");
        data.set("blueprint_seniority", bp.get("seniority"));
        data.set("seniority", bp.get("seniority"));
        var state = data.putObject("objectives").putObject("java-task");
        state.set("objective", objective);
        state.put("assessment", sample.path("expected").asText()).put("lifecycle", "CLOSED");
        state.putObject("criterion_results");
        state.putArray("evidence_history");
        data.putArray("turns");
        Set<String> scopes = new HashSet<>();
        for (JsonNode step : sample.path("steps")) {
            for (JsonNode variant : variants) {
                if (variant.get("variant_id").equals(step.get(0)))
                    addStep(data, step, variant, scopes.add(step.get(1).asText()));
            }
        }
        return new Attempt(attempt(1, Map.of(), "case").session(), data);
    }

    private void addStep(ObjectNode data, JsonNode step, JsonNode variant, boolean fresh) {
        String role = variant.get("evidence_role").asText(), outcome = step.get(2).asText();
        boolean failed = outcome.equals("fail"), unable = outcome.equals("unknown");
        boolean independent = fresh && !Set.of("hint", "retry").contains(outcome);
        String scope = step.get(1).asText();
        String action = switch (role) {
            case "EXTENSION" -> "PROBE_DEEPER";
            case "DIAGNOSTIC" -> "SIMPLIFY";
            default -> outcome.equals("retry") ? "CLARIFY" : data.get("turns").isEmpty() ? "INITIAL" : "FOLLOW_UP";
        };
        ObjectNode fields = nodes().objectNode().put("turn_id", "t" + data.get("turns").size())
                .put("evidence_role", role).put("variant_id", step.get(0).asText())
                .put("question_depth", variant.get("depth").asInt()).put("question_difficulty", variant.get("difficulty").asInt());
        var turn = fields.deepCopy().put("objective_id", "java-task").put("skill_id", "java").put("action", action)
                .put("answer", "Answer " + scope).put("mode", "DEBUGGING");
        turn.putObject("question").put("evidence_scope", scope).put("text", "Case " + scope)
                .putArray("criterion_ids").add("java-c1");
        if (outcome.equals("hint")) turn.putArray("clarifications").addObject().put("kind", "HINT");
        if (outcome.equals("retry")) turn.put("practice_step", "RETRY");
        ((ArrayNode) data.get("turns")).add(turn);
        var ev = fields.put("criterion_id", "java-c1").put("response_excerpt", "Answer " + scope)
                .put("evidence_scope", scope).put("independent", independent).put("explicit_inability", unable)
                .put("is_extension", role.equals("EXTENSION"))
                .put("performance", unable ? "UNDETERMINED" : failed ? "BELOW" : role.equals("EXTENSION") ? "ABOVE" : "AT_TARGET")
                .put("observation", unable ? "NO_EVIDENCE" : failed ? "CONTRADICTS" : "SUPPORTS");
        var state = data.at("/objectives/java-task");
        ((ArrayNode) state.get("evidence_history")).add(ev);
        if (independent && role.equals("TARGET") && !unable)
            ((ObjectNode) state.get("criterion_results")).set("java-c1", ev.deepCopy());
    }

    private Objective javaResult(View result) {
        return result.skills().stream().filter(s -> s.skillId().equals("java")).findFirst().orElseThrow().objectives().getFirst();
    }

    @Test void calibratedScoresAndReadinessMatchPythonFixtures() throws Exception {
        for (var sample : fixture("calibrated_evidence.json").path("cases")) {
            var run = calibratedAttempt(sample);
            var result = view(run);
            var objective = javaResult(result);
            String expected = sample.get("expected").asText();
            assertThat(objective.assessment()).as(sample.toString()).isEqualTo(expected);
            assertThat(objective.targetDifficulty()).isEqualTo(5);
            assertThat(objective.criteria().getFirst().evidence()).hasSize(sample.get("steps").size());
            assertThat(result.timeline().getLast().essentialCriteriaMet()).isEqualTo(Set.of(AT, ABOVE).contains(expected) ? 1 : 0);
        }
    }

    @Test void tamperedTurnOrEvidenceCannotGrantMastery() throws Exception {
        for (String path : List.of("/turns/0", "/objectives/java-task/evidence_history/0")) {
            for (String field : List.of("variant_id", "question_difficulty", "question_depth", "evidence_role")) {
                var run = calibratedAttempt(json.read("{\"expected\":\"DEMONSTRATED_AT_TARGET\",\"steps\":[[\"target\",\"A\",\"pass\"]]}"));
                ((ObjectNode) run.snapshot().at(path)).remove(field);
                assertThat(CalibrationPolicy.valid(run.snapshot())).as(path + field).isFalse();
                assertThat(javaResult(view(run)).assessment()).isEqualTo(NONE);
            }
        }
    }

    @Test void legacyProjectionOnlyKnowsDepth() throws Exception {
        Path file = Path.of("..", "tests", "fixtures", "interview", "depth_difficulty.json");
        JsonNode fixture = new ObjectMapper().readTree(file.toFile());
        JsonNode snapshot = fixture.path("legacy_snapshot");
        JsonNode definition = snapshot.at("/objectives/java-task/objective");
        profile.setBlueprintJson(json.tree(Map.of("objectives", List.of(definition))).toString());
        for (JsonNode sample : fixture.path("cases")) {
            var session = attempt(1, Map.of("java", AT), "counter").session();
            ObjectNode copy = snapshot.deepCopy();
            int depth = sample.get("depth").intValue();
            ((ObjectNode) copy.at("/turns/0")).put("question_depth", depth);
            ((ObjectNode) copy.at("/objectives/java-task/evidence_history/0")).put("question_depth", depth);
            ((ObjectNode) copy.at("/objectives/java-task/criterion_results/java-c1")).put("question_depth", depth);
            var java = view(new Attempt(session, copy)).skills().stream()
                    .filter(item -> "java".equals(item.skillId())).findFirst().orElseThrow();
            assertThat(AT.equals(java.assessment())).as(sample.toString()).isEqualTo(sample.get("legacy_at").asBoolean());
        }
    }

    @Test void redundantExpectedEvidenceDoesNotChangeRubricCompatibility() {
        var compact = definition("sql");
        var expanded = compact.deepCopy();
        ((ObjectNode) compact.at("/criteria/0")).remove("description");
        var criterion = (ObjectNode) expanded.at("/criteria/0");
        criterion.set("expected_evidence", criterion.path("at_target"));

        assertThat(compatible(expanded, compact)).isTrue();
        assertThat(compatible(compact, expanded)).isTrue();

        criterion.put("expected_evidence", "Compare the estimated and actual row counts");
        assertThat(compatible(expanded, compact)).isFalse();
    }

    @Test void legacyJavaOopTargetShowsAnActionableExample() {
        var criterion = json.read("""
                {"at_target":"Thể hiện được yêu cầu «Basic to intermediate knowledge of Java and object-oriented programming (OOP).» trong câu trả lời hoặc bài làm."}
                """);
        assertThat(criterionTargetForDisplay(criterion)).startsWith(
                "Giải thích một khái niệm lập trình hướng đối tượng (OOP) bằng ví dụ Java");
    }

    @Test void cvDiagnosisNeverBecomesAbilityAndAbsentBlueprintIsSupported() {
        View result = view();
        assertThat(result.skills()).hasSize(2).allSatisfy(skill -> assertThat(skill.assessment()).isEqualTo(NONE));
        assertThat(result.skills().getFirst().objectives().getFirst().lastAssessment()).isNull();
        assertThat(result.skills().getFirst().objectives().getFirst().criteria().getFirst().atTarget()).isEmpty();
        profile.setBlueprintJson(null);
        assertThat(view().skills()).allSatisfy(skill -> assertThat(skill.assessment()).isEqualTo(NONE));
    }

    @Test void completedInterviewUpdatesAbilityWithTraceableEvidenceWithoutChangingBaseline() {
        var first = attempt(1, Map.of("sql", AT), "query A");
        View result = view(first);
        assertThat(sql(result).assessment()).isEqualTo(AT);
        assertThat(result.skills().getLast().assessment()).isEqualTo(NONE);
        var criterion = sql(result).objectives().getFirst().criteria().getFirst();
        assertThat(criterion.atTarget()).isEqualTo("Identify which operation uses the most time");
        var payload = json.tree(criterion);
        assertThat(payload.path("atTarget").asText()).isEqualTo(criterion.atTarget());
        assertThat(payload.has("description")).isFalse();
        var evidence = criterion.evidence().getFirst();
        assertThat(evidence.source().sessionId()).isEqualTo(first.session().getId().toString());
        assertThat(evidence.responseExcerpt()).isEqualTo("EXPLAIN ANALYZE");
        assertThat(skills.getFirst().getSemanticAlignment()).isEqualTo(AnalysisEnums.SemanticAlignment.MISSING);
        assertThat(result.skills().stream().filter(s -> AT.equals(s.assessment())).count()).isEqualTo(1);
    }

    @Test void unaskedAndInconclusiveLaterChecksKeepPreviousAssessment() {
        var first = attempt(1, Map.of("sql", AT), "query A");
        var other = attempt(2, Map.of("java", AT), "java A");
        var unknown = attempt(3, Map.of("sql", INSUFFICIENT), "query B");
        View result = view(unknown, first, other); // Input order must not affect the result.
        assertThat(sql(result).assessment()).isEqualTo(AT);
        assertThat(sql(result).objectives().getFirst().lastAssessment().attemptNumber()).isEqualTo(1);
        assertThat(sql(result).objectives().getFirst().lastChecked().attemptNumber()).isEqualTo(3);
        assertThat(result.skills()).allSatisfy(s -> assertThat(s.assessment()).isEqualTo(AT));
    }

    @Test void runningAndZeroAnswerCancelledAttemptsDoNotUpdateAbility() {
        var first = attempt(1, Map.of("sql", AT), "A");
        var running = attempt(2, Map.of("sql", BELOW), "B"); running.snapshot().put("is_finished", false);
        var cancelled = attempt(3, Map.of("sql", BELOW), "C"); cancelled.snapshot().putArray("turns");
        var blank = attempt(4, Map.of("sql", BELOW), "D");
        ((ObjectNode) blank.snapshot().path("turns").get(0)).put("answer", " ");
        View result = view(first, running, cancelled, blank);
        assertThat(result.completedAttempts()).isEqualTo(1);
        assertThat(sql(result).assessment()).isEqualTo(AT);
        assertThat(sql(result).objectives().getFirst().lastAssessment().attemptNumber()).isEqualTo(1);
    }

    @Test void oneIndependentPassingAttemptConfirmsRecoveryFromFailure() {
        var first = attempt(1, Map.of("sql", BELOW), "A");
        var second = attempt(2, Map.of("sql", AT), "B");
        assertThat(sql(view(first, second)).assessment()).isEqualTo(AT);
        assertThat(sql(view(first, second)).objectives().getFirst().criteria().getFirst().trend()).isNull();
        var unknown = attempt(3, Map.of("sql", INSUFFICIENT), "query C");
        assertThat(sql(view(first, second, unknown)).assessment()).isEqualTo(AT);
    }

    @Test void oppositeDirectionAlsoRequiresConfirmationAndDoesNotAverageScores() {
        var first = attempt(1, Map.of("sql", AT), "A");
        var second = attempt(2, Map.of("sql", BELOW), "B");
        var third = attempt(3, Map.of("sql", BELOW), "C");
        assertThat(sql(view(first, second)).assessment()).isEqualTo(VERIFY);
        assertThat(sql(view(first, second)).objectives().getFirst().criteria().getFirst().trend()).isEqualTo("DECLINING");
        assertThat(sql(view(first, second, third)).assessment()).isEqualTo(BELOW);
        assertThat(sql(view(first, second, third)).objectives().getFirst().criteria().getFirst().trend()).isNull();
    }

    @Test void easierUnmeasuredAndUngroundedEvidenceCannotReplaceVerifiedAbility() {
        for (String invalid : List.of("easier", "unknown-depth", "invented-excerpt", "not-independent")) {
            var first = attempt(1, Map.of("sql", AT), "A");
            var second = attempt(2, Map.of("sql", BELOW), "B");
            var evidence = (ObjectNode) state(second).path("evidence_history").get(0);
            switch (invalid) {
                case "easier" -> evidence.put("question_depth", 2);
                case "unknown-depth" -> evidence.remove("question_depth");
                case "invented-excerpt" -> evidence.put("response_excerpt", "invented quote");
                case "not-independent" -> evidence.put("independent", false);
            }
            View result = view(first, second);
            assertThat(sql(result).assessment()).as(invalid).isEqualTo(AT);
            assertThat(sql(result).objectives().getFirst().criteria().getFirst().evidence()).hasSize(1);
        }
    }

    @Test void changedRubricCannotOverwriteSameObjectiveId() {
        var first = attempt(1, Map.of("sql", AT), "A");
        var changed = attempt(2, Map.of("sql", BELOW), "B");
        ((ObjectNode) state(changed).path("objective")).put("rubric_fingerprint", "other-rubric");
        View result = view(first, changed);
        assertThat(result.incompatibleAssessments()).isEqualTo(1);
        assertThat(sql(result).assessment()).isEqualTo(AT);
    }

    @Test void compatibleObjectivesMatchWithoutRubricVersion() {
        var blueprint = (ObjectNode) json.read(profile.getBlueprintJson());
        for (var objective : blueprint.path("objectives")) {
            ((ObjectNode) objective).remove("rubric_fingerprint");
        }
        profile.setBlueprintJson(blueprint.toString());
        var currentRun = attempt(1, Map.of("sql", AT), "A");
        ((ObjectNode) state(currentRun).path("objective")).remove("rubric_fingerprint");
        assertThat(sql(view(currentRun)).assessment()).isEqualTo(AT);
    }

    @Test void incompleteCheckDoesNotClaimFailureOrExceedingTheTarget() {
        assertThat(sql(view(attempt(1, Map.of("sql", INSUFFICIENT), "A"))).assessment()).isEqualTo(INSUFFICIENT);
        assertThat(sql(view(attempt(1, Map.of("sql", ABOVE), "A"))).assessment()).isEqualTo(AT);
    }

    @Test void unresolvedWithinAttemptContradictionRequiresVerification() {
        var attempt = attempt(1, Map.of("sql", AT), "A");
        state(attempt).putArray("contradictions").add("sql-c1");
        assertThat(sql(view(attempt)).assessment()).isEqualTo(VERIFY);
    }

    @Test void timeBudgetAfterOneWrongAnswerKeepsTheObservationWithoutConcludingFailure() {
        var expired = attempt(2, Map.of("sql", BELOW), "query B");
        state(expired).put("assessment", INSUFFICIENT);
        expired.snapshot().putObject("report").put("termination_reason", "TIME_BUDGET").putArray("objectives")
                .addObject().put("objective_id", "sql-task").putArray("criteria")
                .addObject().put("criterion_id", "sql-c1").put("assessment", INSUFFICIENT);

        var criterion = sql(view(expired)).objectives().getFirst().criteria().getFirst();
        assertThat(criterion.assessment()).isEqualTo(INSUFFICIENT);
        assertThat(criterion.lastAssessment()).isNull();
        assertThat(criterion.evidence()).singleElement().satisfies(evidence ->
                assertThat(evidence.performance()).isEqualTo("BELOW"));

        var first = attempt(1, Map.of("sql", AT), "A");
        var previous = sql(view(first, expired)).objectives().getFirst().criteria().getFirst();
        assertThat(previous.assessment()).isEqualTo(AT);
        assertThat(previous.lastAssessment().attemptNumber()).isEqualTo(1);
    }

    @Test void oneVerifiedRequirementCannotClaimTheWholeSkillMeetsTheJd() {
        var blueprint = (ObjectNode) json.read(profile.getBlueprintJson());
        ObjectNode secondSqlTask = definition("sql");
        secondSqlTask.put("objective_id", "sql-second-task");
        ((ArrayNode) blueprint.path("objectives")).add(secondSqlTask);
        profile.setBlueprintJson(blueprint.toString());
        View result = view(attempt(1, Map.of("sql", AT), "A"));
        assertThat(sql(result).assessment()).isEqualTo(PARTIAL);
    }

    @Test void aboveTargetRequiresIndependentExtensionEvidence() {
        var blueprint = (ObjectNode) json.read(profile.getBlueprintJson());
        ((ObjectNode) blueprint.path("objectives").get(0)).put("extension_depth", 4);
        profile.setBlueprintJson(blueprint.toString());
        var attempt = attempt(1, Map.of("sql", ABOVE), "A");
        state(attempt).set("objective", blueprint.path("objectives").get(0).deepCopy());
        ObjectNode extension = ((ObjectNode) state(attempt).path("evidence_history").get(0)).deepCopy()
                .put("turn_id", "extension-turn").put("question_depth", 4).put("performance", "ABOVE");
        ((ArrayNode) state(attempt).path("evidence_history")).add(extension);
        ObjectNode turn = ((ObjectNode) attempt.snapshot().path("turns").get(0)).deepCopy().put("turn_id", "extension-turn");
        ((ArrayNode) attempt.snapshot().path("turns")).add(turn);
        assertThat(sql(view(attempt)).assessment()).isEqualTo(ABOVE);
        extension.put("independent", false);
        assertThat(sql(view(attempt)).assessment()).isEqualTo(AT);
    }

    @Test void optionalFailureCannotDiagnoseAnUnobservedEssentialCriterion() {
        var blueprint = (ObjectNode) json.read(profile.getBlueprintJson());
        ObjectNode definition = (ObjectNode) blueprint.path("objectives").get(0);
        ((ObjectNode) definition.path("criteria").get(0)).put("essential", false);
        ((ArrayNode) definition.path("criteria")).addObject().put("criterion_id", "sql-core")
                .put("description", "Essential requirement").put("essential", true);
        profile.setBlueprintJson(blueprint.toString());
        var attempt = attempt(1, Map.of("sql", BELOW), "A");
        state(attempt).set("objective", definition.deepCopy());
        assertThat(sql(view(attempt)).assessment()).isEqualTo(INSUFFICIENT);
    }

    @Test void newestEvidenceSourceIsSeparateFromTheBasisForTheFullAssessment() {
        var first = attempt(1, Map.of("sql", AT), "A");
        var second = attempt(2, Map.of("sql", AT), "B"); state(second).put("assessment", INSUFFICIENT);
        var result = view(first, second);
        assertThat(sql(result).objectives().getFirst().criteria().getFirst().lastAssessment().attemptNumber()).isEqualTo(2);
        assertThat(sql(result).objectives().getFirst().lastAssessment().attemptNumber()).isEqualTo(1);
        assertThat(sql(result).assessment()).isEqualTo(AT);
    }

    @Test void legacyBlueprintFingerprintRemainsCompatibleWithLeanAttemptSnapshot() {
        var currentRun = attempt(1, Map.of("sql", AT), "A");
        ((ObjectNode) state(currentRun).path("objective")).remove("rubric_fingerprint");
        View result = view(currentRun);
        assertThat(result.incompatibleAssessments()).isZero();
        assertThat(sql(result).assessment()).isEqualTo(AT);
    }

    @Test void practiceSessionsAreIsolatedAndTimelineTracksWeightedProgression() {
        skills = List.of(
                ProfileSkill.builder().id(UUID.randomUUID()).skillCode("sql").semanticAlignment(AnalysisEnums.SemanticAlignment.MISSING)
                        .importanceWeight(new BigDecimal("0.9")).build(),
                ProfileSkill.builder().id(UUID.randomUUID()).skillCode("java").semanticAlignment(AnalysisEnums.SemanticAlignment.MATCH)
                        .importanceWeight(new BigDecimal("0.4")).build()
        );
        var practice = attempt(1, Map.of("sql", AT), "P1");
        practice.snapshot().putObject("config").put("session_purpose", "PRACTICE");
        var assess1 = attempt(2, Map.of("java", AT), "A1");
        var assess2 = attempt(3, Map.of("sql", AT), "A2");

        View result = view(practice, assess1, assess2);
        assertThat(result.practiceAttempts()).isEqualTo(1);
        assertThat(result.completedAttempts()).isEqualTo(2);
        assertThat(result.timeline()).hasSize(2);
        assertThat(result.timeline().get(0).weightedReadinessPercent()).isEqualTo(33);
        assertThat(result.timeline().get(1).weightedReadinessPercent()).isEqualTo(100);
        assertThat(result.timeline().get(1).essentialCriteriaMet()).isEqualTo(2);
    }

    @Test void l4DesignStretchProbeGrantsAboveTargetAndPassingAttemptRecoversImmediately() {
        var blueprint = (ObjectNode) json.read(profile.getBlueprintJson());
        ObjectNode sqlDef = (ObjectNode) blueprint.path("objectives").get(0);
        sqlDef.put("target_depth", 4).put("extension_depth", 4);
        profile.setBlueprintJson(blueprint.toString());

        var l4Run = attempt(1, Map.of("sql", ABOVE), "design-core");
        state(l4Run).set("objective", sqlDef.deepCopy());
        ((ObjectNode) state(l4Run).path("evidence_history").get(0)).put("question_depth", 4).put("performance", "AT_TARGET");
        ((ObjectNode) state(l4Run).path("criterion_results").path("sql-c1")).put("question_depth", 4).put("performance", "AT_TARGET");
        ObjectNode stretch = ((ObjectNode) state(l4Run).path("evidence_history").get(0)).deepCopy()
                .put("turn_id", "l4-stretch").put("question_depth", 4).put("performance", "ABOVE").put("is_extension", true);
        ((ArrayNode) state(l4Run).path("evidence_history")).add(stretch);
        ObjectNode stretchTurn = ((ObjectNode) l4Run.snapshot().path("turns").get(0)).deepCopy()
                .put("turn_id", "l4-stretch").put("action", "PROBE_DEEPER");
        ((ArrayNode) l4Run.snapshot().path("turns")).add(stretchTurn);
        assertThat(sql(view(l4Run)).assessment()).isEqualTo(ABOVE);

        var firstFail = attempt(1, Map.of("java", BELOW), "java-A");
        var secondPass = attempt(2, Map.of("java", AT), "java-B");
        var javaObj = view(firstFail, secondPass).skills().getLast().objectives().getFirst();
        assertThat(javaObj.assessment()).isEqualTo(AT);
    }

    @Test void explicitInabilityPreservesNotDemonstratedInCompetencyProjection() {
        var unable = attempt(1, Map.of("sql", NOT_DEMONSTRATED), "query-inability");
        var sqlState = state(unable);
        var ev = (ObjectNode) sqlState.path("evidence_history").get(0);
        ev.put("observation", "NO_EVIDENCE")
                .put("performance", "UNDETERMINED")
                .put("explicit_inability", true)
                .put("response_excerpt", "Em không biết.")
                .put("rationale", "Ứng viên cho biết chưa trả lời được câu hỏi này.");
        sqlState.putObject("criterion_results");
        ((ObjectNode) unable.snapshot().path("turns").get(0)).put("answer", "Em không biết.");

        View projected = view(unable);
        assertThat(sql(projected).assessment()).isEqualTo(BELOW);
        var objective = sql(projected).objectives().getFirst();
        assertThat(objective.assessment()).isEqualTo(NOT_DEMONSTRATED);
        var criterion = objective.criteria().getFirst();
        assertThat(criterion.assessment()).isEqualTo(NOT_DEMONSTRATED);
        assertThat(criterion.evidence()).hasSize(1);
        assertThat(criterion.evidence().getFirst().responseExcerpt()).isEqualTo("Em không biết.");

        // Subsequent AT_TARGET attempt immediately confirms mastery after prior explicit inability.
        var improved = attempt(2, Map.of("sql", AT), "query-recovered");
        var afterImprove = view(unable, improved);
        assertThat(sql(afterImprove).assessment()).isEqualTo(AT);
        assertThat(sql(afterImprove).objectives().getFirst().criteria().getFirst().assessment()).isEqualTo(AT);
    }

    @Test void objectiveAndSkillPromoteToAtTargetWhenAllEssentialCriteriaPassAcrossAttempts() {
        var blueprint = (ObjectNode) json.read("""
                {"objectives":[{"objective_id":"java-task","skill_id":"java","claim":"Java Core","target_depth":2,
                  "rubric_fingerprint":"java-v1","criteria":[
                    {"criterion_id":"java-c1","description":"Exception","at_target":"Handle checked/unchecked","essential":true},
                    {"criterion_id":"java-c2","description":"Collections","at_target":"Choose right structure","essential":true},
                    {"criterion_id":"java-c3","description":"Memory","at_target":"Explain heap and GC","essential":true}
                  ]}]}
                """);
        profile.setBlueprintJson(blueprint.toString());
        var javaDef = blueprint.path("objectives").get(0);

        // Attempt 1: c1 fails, c2 and c3 pass.
        var a1 = multiCriteriaAttempt(1, javaDef, Map.of("java-c1", "BELOW", "java-c2", "AT_TARGET", "java-c3", "AT_TARGET"),
                "DEMONSTRATED_BELOW_TARGET", "ctx-1");
        View v1 = view(a1);
        var java1 = v1.skills().stream().filter(s -> "java".equals(s.skillId())).findFirst().orElseThrow();
        assertThat(java1.assessment()).isEqualTo(BELOW);
        assertThat(java1.objectives().getFirst().assessment()).isEqualTo(BELOW);

        // Attempt 2: only c1 is re-asked and passes (ctx-2) -> all 3 essential criteria met -> AT immediately!
        var a2 = multiCriteriaAttempt(2, javaDef, Map.of("java-c1", "AT_TARGET"), "INSUFFICIENT_EVIDENCE", "ctx-2");
        View v2 = view(a1, a2);
        var java2 = v2.skills().stream().filter(s -> "java".equals(s.skillId())).findFirst().orElseThrow();
        assertThat(java2.objectives().getFirst().criteria()).allSatisfy(c -> assertThat(c.assessment()).isEqualTo(AT));
        assertThat(java2.objectives().getFirst().assessment()).isEqualTo(AT);
        assertThat(java2.objectives().getFirst().lastAssessment().attemptNumber()).isEqualTo(2);
        assertThat(java2.assessment()).isEqualTo(AT);
    }

    private Attempt multiCriteriaAttempt(int number, JsonNode objDef, Map<String, String> criterionPerfs,
                                         String objAssessment, String context) {
        ObjectNode snapshot = nodes().objectNode().put("is_finished", true);
        ObjectNode state = snapshot.putObject("objectives").putObject(objDef.path("objective_id").asText());
        state.set("objective", objDef.deepCopy());
        state.put("assessment", objAssessment).put("turns_spent", criterionPerfs.size()).put("lifecycle", "CLOSED");
        state.putArray("contradictions");
        ArrayNode history = state.putArray("evidence_history");
        ObjectNode results = state.putObject("criterion_results");
        ArrayNode turns = snapshot.putArray("turns");
        int idx = 0;
        for (var entry : criterionPerfs.entrySet()) {
            String cid = entry.getKey();
            String perf = entry.getValue();
            boolean ok = "AT_TARGET".equals(perf) || "ABOVE".equals(perf);
            String turnId = "t" + number + "-" + (++idx);
            String answer = ok ? "Grounded answer for " + cid : "Wrong answer for " + cid;
            ObjectNode ev = nodes().objectNode().put("criterion_id", cid).put("turn_id", turnId)
                    .put("independent", true).put("question_depth", 2).put("evidence_scope", context)
                    .put("response_excerpt", answer).put("rationale", "Evidence for " + cid)
                    .put("observation", ok ? "SUPPORTS" : "CONTRADICTS").put("performance", perf);
            history.add(ev);
            results.set(cid, ev.deepCopy());
            ObjectNode turn = turns.addObject().put("turn_id", turnId)
                    .put("objective_id", objDef.path("objective_id").asText()).put("answer", answer);
            turn.putObject("question").put("text", "Question for " + cid).putArray("criterion_ids").add(cid);
        }
        Session session = Session.builder().id(UUID.randomUUID()).attemptNumber(number).applicationProfile(profile)
                .status(SessionStatus.COMPLETED).stateVersion(1L)
                .endedAt(LocalDateTime.of(2026, 11, 7, 10, number).toInstant(ZoneOffset.UTC)).build();
        return new Attempt(session, snapshot);
    }
}
