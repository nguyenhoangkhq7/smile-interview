package fit.iuh.modules.hr.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.MissingNode;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.hr.dto.HrInterviewDtos.*;
import fit.iuh.modules.hr.repository.HrInterviewRepository;
import fit.iuh.modules.hr.repository.HrInterviewRepository.SavedTurn;
import fit.iuh.modules.hr.repository.HrInterviewRepository.SessionHead;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class HrInterviewService {
    private final HrInterviewRepository repository;
    private final EvidenceJson json;

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Snapshot read(UUID profileId, String knownRevision) {
        var head = repository.head(profileId);
        var session = head.session();
        String revision = session == null ? "waiting" : session.revision();
        if (revision.equals(knownRevision)) return null;
        return new Snapshot(revision, head.candidate(), head.position(), session == null ? null : interview(session));
    }

    private Interview interview(SessionHead session) {
        String storedState = repository.publicState(session.id());
        JsonNode state = storedState == null ? MissingNode.getInstance() : json.read(storedState);
        var evidence = repository.evidence(session.id());
        var publicTurns = publicTurns(state);
        var submission = state.path("submission");
        var pending = state.path("pending_turn");
        var turns = repository.turns(session.id()).stream()
                .filter(turn -> !turn.pending() || turn.id().equals(submission.path("turn_id").asText())
                        || ("IN_PROGRESS".equals(session.status()) && turn.id().equals(pending.path("turn_id").asText())))
                .map(turn -> toTurn(turn, submission, publicTurns.get(turn.id()), evidence.getOrDefault(turn.id(), List.of())))
                .toList();
        return new Interview(session.id(), session.attempt(), session.purpose(), session.status(), session.startedAt(),
                session.endedAt(), state.path("awaiting_question").asBoolean(), turns);
    }

    private Map<String, JsonNode> publicTurns(JsonNode state) {
        Map<String, JsonNode> turns = new HashMap<>();
        for (JsonNode turn : state.path("turns")) turns.put(turn.path("turn_id").asText(), turn);
        return turns;
    }

    private Turn toTurn(SavedTurn turn, JsonNode submission, JsonNode publicTurn, List<Evidence> evidence) {
        if (!turn.pending()) {
            var checks = publicTurn == null ? null : publicTurn.path("coding_checks");
            CodeChecks code = checks != null && checks.has("passed") && checks.has("total")
                    ? new CodeChecks(checks.path("passed").asInt(), checks.path("total").asInt()) : null;
            String feedback = publicTurn == null ? turn.feedback() : publicTurn.path("feedback").asText(turn.feedback());
            return new Turn(turn.id(), turn.number(), turn.mode(), turn.question(), turn.answer(), turn.code(),
                    TurnStatus.GRADED, feedback, code, evidence);
        }
        boolean submitted = turn.id().equals(submission.path("turn_id").asText());
        return new Turn(turn.id(), turn.number(), turn.mode(), turn.question(),
                submitted ? submission.path("candidate_response").asText(null) : null,
                submitted ? submission.path("submitted_code").asText(null) : null, submissionStatus(submission, submitted),
                null, null, List.of());
    }

    private TurnStatus submissionStatus(JsonNode submission, boolean submitted) {
        if (!submitted) return TurnStatus.WAITING_FOR_ANSWER;
        return switch (submission.path("status").asText()) {
            case "FAILED" -> TurnStatus.GRADING_FAILED;
            case "UNASSESSED" -> TurnStatus.UNASSESSED;
            default -> TurnStatus.GRADING;
        };
    }
}
