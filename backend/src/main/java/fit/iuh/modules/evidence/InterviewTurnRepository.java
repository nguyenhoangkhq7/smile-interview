package fit.iuh.modules.evidence;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.UUID;

public interface InterviewTurnRepository extends JpaRepository<InterviewTurn, UUID> {
    List<InterviewTurn> findBySessionIdOrderByTurnIndexAscCreatedAtAsc(UUID sessionId);
    void deleteBySessionId(UUID sessionId);
}
