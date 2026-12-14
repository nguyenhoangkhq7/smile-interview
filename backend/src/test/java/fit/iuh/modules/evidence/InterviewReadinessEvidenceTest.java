package fit.iuh.modules.evidence;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

class InterviewReadinessEvidenceTest {
    private final ObjectMapper mapper = new ObjectMapper();

    @Test
    void readinessExcludesInconclusiveResponsesAndRetainsAProvenZero() throws Exception {
        var session = mapper.readTree("""
                {"is_finished":true,"turns":[{"turn_id":"t","objective_id":"o"}],
                 "report":{"objectives":[{"objective_id":"o","assessment":"INSUFFICIENT_EVIDENCE"}]}}
                """);
        assertNull(InterviewProjectionSyncService.computeWeightedReadiness(session));
        var objective = (com.fasterxml.jackson.databind.node.ObjectNode) session.at("/report/objectives/0");
        objective.put("assessment", "NOT_DEMONSTRATED");
        assertEquals((short) 0, InterviewProjectionSyncService.computeWeightedReadiness(session));
    }

    @Test
    void includesOnlyObjectivesLinkedToCompletedTurnsAndPreservesScoreInputs() throws Exception {
        var interview = mapper.readTree("""
                {"is_finished":true,"turns":[{"turn_id":"t1","objective_id":"o1"}],"report":{"objectives":[
                  {"objective_id":"o1","skill_id":"react","assessment":"DEMONSTRATED_ABOVE_TARGET","is_core":true},
                  {"objective_id":"o2","skill_id":"nodejs","assessment":"INSUFFICIENT_EVIDENCE","importance_weight":0.8,
                   "evidence":[{"turn_id":"t1","observation":"CONTRADICTS"}]},
                  {"objective_id":"o3","skill_id":"unused","assessment":"NOT_ASSESSED"}]}}
                """);

        var evidence = InterviewReadinessEvidence.from(interview);
        assertEquals(2, evidence.size());
        assertEquals(new InterviewReadinessEvidence("react", "DEMONSTRATED_ABOVE_TARGET", true, null, false), evidence.getFirst());
        assertEquals(new InterviewReadinessEvidence("nodejs", "INSUFFICIENT_EVIDENCE", null, 0.8, true), evidence.getLast());
    }

    @Test
    void excludesUnfinishedRunsAndSingleCriterionRechecks() throws Exception {
        var unfinished = mapper.readTree("""
                {"is_finished":false,"turns":[{"turn_id":"t1","objective_id":"o1"}],
                 "report":{"objectives":[{"objective_id":"o1","skill_id":"react"}]}}
                """);
        var recheck = mapper.readTree("""
                {"is_finished":true,"turns":[{"turn_id":"t1","objective_id":"o1"}],
                 "report":{"recheck_criterion":{"description":"Test criteria"},
                           "objectives":[{"objective_id":"o1","skill_id":"react"}]}}
                """);

        assertTrue(InterviewReadinessEvidence.from(unfinished).isEmpty());
        assertTrue(InterviewReadinessEvidence.from(recheck).isEmpty());
    }

    @Test
    void riskCountsOnceButDoesNotTurnUnassessedSkillsIntoFailures() throws Exception {
        var session = mapper.readTree("""
                {"is_finished":true,"turns":[{"objective_id":"a"},{"objective_id":"b"},{"objective_id":"c"},{"objective_id":"d"}],
                 "report":{"objectives":[
                  {"objective_id":"a","is_core":true,"assessment":"DEMONSTRATED_AT_TARGET"},
                  {"objective_id":"b","is_core":true,"assessment":"DEMONSTRATED_AT_TARGET"},
                  {"objective_id":"c","is_core":true,"assessment":"DEMONSTRATED_AT_TARGET"},
                  {"objective_id":"d","is_core":true,"assessment":"INSUFFICIENT_EVIDENCE",
                    "weaknesses":["missing"],"evidence":[{"performance":"BELOW"}]},
                  {"objective_id":"never","is_core":true,"assessment":"INSUFFICIENT_EVIDENCE"}]}}
                """);
        assertEquals((short) 75, InterviewProjectionSyncService.computeWeightedReadiness(session));
        for (int index : new int[]{0,1}) {
            ((com.fasterxml.jackson.databind.node.ObjectNode) session.at("/report/objectives/" + index))
                    .put("assessment", "INSUFFICIENT_EVIDENCE");
        }
        assertNull(InterviewProjectionSyncService.computeWeightedReadiness(session));
    }

    @Test
    void oldGeneratedTextIsFilteredWithoutEditingTheSubmission() throws Exception {
        var session = mapper.readTree("""
            {"turns":[{"answer":"requirement_id"}],"report":{"turn_reviews":[{"reason":"checks: [internal]"}],
             "objectives":[{"evidence":[{"rationale":"evidence_form: ACTUAL"}],"strengths":["criterion_id"]}]}}
            """);
        var safe = PublicFeedback.clean(session.deepCopy());
        assertEquals("requirement_id", safe.at("/turns/0/answer").asText());
        assertFalse(safe.path("report").toString().contains("evidence_form"));
        assertFalse(safe.path("report").toString().contains("checks:"));
        assertFalse(safe.path("report").toString().contains("criterion_id"));
        assertTrue(PublicFeedback.invalid("a".repeat(7775)));
    }
}
