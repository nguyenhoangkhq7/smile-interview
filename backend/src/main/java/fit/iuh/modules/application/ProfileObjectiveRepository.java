package fit.iuh.modules.application;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface ProfileObjectiveRepository extends JpaRepository<ProfileObjective, UUID> {
    List<ProfileObjective> findByApplicationProfileIdOrderBySortOrderAscIdAsc(UUID applicationProfileId);
    Optional<ProfileObjective> findByApplicationProfileIdAndObjectiveCode(UUID applicationProfileId, String objectiveCode);
}
