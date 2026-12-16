package fit.iuh.modules.study.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import fit.iuh.modules.application.ApplicationProfile;
import fit.iuh.modules.application.CompetencyProjection;
import fit.iuh.modules.application.ProfileSkill;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionStatus;
import org.junit.jupiter.api.Test;

import java.util.*;
import static org.assertj.core.api.Assertions.assertThat;

class StudySuggestionProjectionTest {
    private final EvidenceJson json = new EvidenceJson(new ObjectMapper());
    private final CompetencyProjection competency = new CompetencyProjection(json);
    private final StudySuggestionProjection suggestions = new StudySuggestionProjection(json);
    private final ApplicationProfile profile = new ApplicationProfile();
    private final List<ProfileSkill> profileSkills = List.of(
            ProfileSkill.builder().id(UUID.randomUUID()).skillCode("sql").semanticAlignment(fit.iuh.modules.application.AnalysisEnums.SemanticAlignment.MISSING).build()
    );
    private final ObjectNode definition = (ObjectNode) json.read("""
            {"objective_id":"a","skill_id":"sql","claim":"Diagnose SQL", "target_depth":3,
             "rubric_fingerprint":"v1","criteria":[]}
            """);
    private final ObjectNode snapshot = (ObjectNode) json.read("""
            {"is_finished":true,"turns":[],"objectives":{"a":{"assessment":"DEMONSTRATED_BELOW_TARGET",
              "lifecycle":"CLOSED","turns_spent":3,"criterion_progress":{},"evidence_history":[],"criterion_results":{}}}}
            """);
    private final UUID session1Id = UUID.randomUUID();
    private final Session session = Session.builder().id(session1Id).attemptNumber(1)
            .status(SessionStatus.COMPLETED).stateVersion(1L).build();

    StudySuggestionProjectionTest() {
        for (int i = 1; i <= 5; i++) definition.withArray("criteria").addObject()
                .put("criterion_id", "c" + i).put("description", "Criterion " + i).put("essential", true)
                .put("at_target", "Observable outcome " + i);
        profile.setBlueprintJson(json.tree(Map.of("objectives", List.of(definition))).toString());
        state().set("objective", definition.deepCopy());
    }

    private ObjectNode state() { return (ObjectNode) snapshot.path("objectives").path("a"); }
    private void answer(int turn, String criterion, String performance) {
        String turnId = "t" + turn;
        var item = snapshot.withArray("turns").addObject().put("turn_id", turnId).put("objective_id", "a")
                .put("answer", "Original answer " + turn);
        item.putObject("question").put("text", "Explain the example")
                .putArray("criterion_ids").add(criterion);
        var evidence = state().withArray("evidence_history").addObject().put("criterion_id", criterion)
                .put("turn_id", turnId).put("independent", true).put("question_depth", 3)
                .put("evidence_scope", "context-" + turn).put("response_excerpt", "Original answer " + turn)
                .put("rationale", "Observed performance").put("performance", performance)
                .put("observation", "BELOW".equals(performance) ? "CONTRADICTS" : "SUPPORTS");
        state().withObject("criterion_results").set(criterion, evidence.deepCopy());
        state().withObject("criterion_progress").putObject(criterion).put("turns_spent", 1);
    }
    private List<fit.iuh.modules.study.dto.StudyPlanDtos.ObjectiveSuggestion> project() {
        session.setSnapshotJson(snapshot.toString());
        session.setPublicJson(snapshot.toString());
        var attempts = List.of(session);
        return suggestions.project(profile, competency.project(profile, profileSkills, attempts), attempts);
    }

    @Test void checklistKeepsOnlyUnresolvedTargetPointsOfTheSelectedCriterion() {
        answer(1, "c1", "BELOW");
        answer(2, "c2", "BELOW");
        answer(3, "c1", "BELOW");
        answer(4, "c1", "BELOW");
        ((ObjectNode) snapshot.path("turns").get(3)).put("action", "EASIER");
        snapshot.putObject("report").set("turn_reviews", json.read("""
                [{"turn_id":"t3","answer_points":[{"check":"Plan","status":"PRESENT"}]},
                 {"turn_id":"t1","answer_points":[{"check":"Plan.","status":"MISSING"},
                   {"check":"Explain the index","status":"INCORRECT"},{"check":"criterion_id","status":"MISSING"}]},
                 {"turn_id":"t2","answer_points":[{"check":"Locking","status":"MISSING"}]},
                 {"turn_id":"t4","answer_points":[{"check":"Explain the index","status":"PRESENT"}]}]
                """));
        var criteria = project().getFirst().criteria();
        assertThat(criteria.getFirst().studySteps()).containsExactly("Explain the index");
        assertThat(criteria.get(1).studySteps()).containsExactly("Locking");
        assertThat(criteria.get(2).studySteps()).isEmpty();
    }

    @Test void fiveCriteriaThreeQuestionsTwoFailuresSelectExactlyTwoCriteria() {
        answer(1, "c1", "AT_TARGET"); answer(2, "c2", "BELOW"); answer(3, "c3", "BELOW");
        var criteria = project().getFirst().criteria();
        assertThat(criteria).hasSize(5);
        assertThat(criteria.stream().filter(c -> Set.of("REVIEW", "VERIFY").contains(c.kind())).map(c -> c.criterionId()))
                .containsExactly("c2", "c3");
        assertThat(criteria.stream().map(c -> c.kind())).containsExactly("MET", "REVIEW", "REVIEW", "UNASSESSED", "UNASSESSED");
        assertThat(criteria.get(3).source()).isNull();
        assertThat(criteria.get(1).goal()).isEqualTo("Observable outcome 2");
    }

    @Test void repeatedQuestionsForOneCriterionProduceOneChecklistSuggestion() {
        answer(1, "c2", "BELOW"); answer(2, "c2", "BELOW"); answer(3, "c2", "BELOW");
        assertThat(project().getFirst().criteria().stream().filter(c -> Set.of("REVIEW", "VERIFY").contains(c.kind())).map(c -> c.criterionId()))
                .containsExactly("c2");
    }

    @Test void inconclusiveAnswerIsVerificationRatherThanConfirmedWeakness() {
        answer(1, "c1", "UNDETERMINED");
        state().put("assessment", "INSUFFICIENT_EVIDENCE");
        var item = project().getFirst().criteria().getFirst();
        assertThat(item.kind()).isEqualTo("VERIFY");
        assertThat(item.assessment()).isEqualTo("NOT_ASSESSED");
    }

    @Test void contradictoryEvidenceRequiresVerification() {
        answer(1, "c1", "BELOW"); state().putArray("contradictions").add("c1");
        assertThat(project().getFirst().criteria().getFirst().kind()).isEqualTo("VERIFY");
    }

    @Test void runningAndIncompatibleInterviewsDoNotCreateSuggestions() {
        answer(1, "c1", "BELOW"); snapshot.put("is_finished", false);
        assertThat(project()).isEmpty();
        snapshot.put("is_finished", true);
        ((ObjectNode) state().path("objective")).put("rubric_fingerprint", "changed");
        assertThat(project()).isEmpty();
    }

    @Test void passingAfterAssistanceIsOptionalReinforcement() {
        answer(1, "c1", "AT_TARGET"); state().putArray("assisted_criteria").add("c1");
        var item = project().getFirst().criteria().getFirst();
        assertThat(item.kind()).isEqualTo("REINFORCE");
    }

    @Test void passingAfterHintTriggersReinforceAndPracticeSessionsAreIgnored() {
        answer(1, "c1", "AT_TARGET");
        state().putArray("hinted_criteria").add("c1");
        assertThat(project().getFirst().criteria().getFirst().kind()).isEqualTo("REINFORCE");

        // A later PRACTICE attempt must not override official ASSESSMENT activity or source.
        session.setSnapshotJson(snapshot.toString());
        session.setPublicJson(snapshot.toString());

        ObjectNode practiceSnap = snapshot.deepCopy();
        practiceSnap.putObject("config").put("session_purpose", "PRACTICE");
        ((ObjectNode) practiceSnap.path("objectives").path("a")).putArray("hinted_criteria");
        var practiceSession = Session.builder().id(UUID.randomUUID()).attemptNumber(2)
                .status(SessionStatus.COMPLETED).stateVersion(1L)
                .snapshotJson(practiceSnap.toString()).publicJson(practiceSnap.toString()).build();

        var attempts = List.of(session, practiceSession);
        var result = suggestions.project(profile, competency.project(profile, profileSkills, attempts), attempts);
        var c1 = result.getFirst().criteria().getFirst();
        assertThat(c1.kind()).isEqualTo("REINFORCE");
        assertThat(c1.source().sessionId()).isEqualTo(session1Id.toString());
    }
}
