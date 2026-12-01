package fit.iuh.modules.evidence;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.UUID;

public interface InterviewObjectiveAssessmentRepository extends JpaRepository<InterviewObjectiveAssessment, UUID> {
    List<InterviewObjectiveAssessment> findBySessionId(UUID sessionId);
    void deleteBySessionId(UUID sessionId);
}
