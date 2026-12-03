package fit.iuh.modules.application;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.UUID;

public interface ProfileEligibilityConditionRepository extends JpaRepository<ProfileEligibilityCondition, UUID> {
    List<ProfileEligibilityCondition> findByApplicationProfileIdOrderBySortOrderAscIdAsc(UUID applicationProfileId);
    @org.springframework.data.jpa.repository.Modifying
    @org.springframework.data.jpa.repository.Query("delete from ProfileEligibilityCondition s where s.applicationProfileId = ?1")
    void deleteByApplicationProfileId(UUID applicationProfileId);
}
