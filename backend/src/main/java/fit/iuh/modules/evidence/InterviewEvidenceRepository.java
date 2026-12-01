package fit.iuh.modules.evidence;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;
import java.util.UUID;

public interface InterviewEvidenceRepository extends JpaRepository<InterviewEvidence, UUID> {
    List<InterviewEvidence> findByTurnIdIn(Collection<UUID> turnIds);
    void deleteByTurnIdIn(Collection<UUID> turnIds);
}
