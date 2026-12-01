package fit.iuh.modules.application;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface ProfileCriterionRepository extends JpaRepository<ProfileCriterion, UUID> {
    List<ProfileCriterion> findByProfileObjectiveIdOrderBySortOrderAscIdAsc(UUID profileObjectiveId);
    List<ProfileCriterion> findByProfileObjectiveIdInOrderBySortOrderAscIdAsc(Collection<UUID> profileObjectiveIds);
    Optional<ProfileCriterion> findByProfileObjectiveIdAndCriterionCode(UUID profileObjectiveId, String criterionCode);
}
