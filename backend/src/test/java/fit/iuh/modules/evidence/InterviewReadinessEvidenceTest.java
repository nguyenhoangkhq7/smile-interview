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
}
