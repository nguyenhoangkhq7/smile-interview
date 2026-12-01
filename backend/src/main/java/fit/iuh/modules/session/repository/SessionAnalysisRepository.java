package fit.iuh.modules.session.repository;

import fit.iuh.modules.session.entity.SessionAnalysis;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.UUID;

@Repository
public interface SessionAnalysisRepository extends JpaRepository<SessionAnalysis, UUID> {
}
