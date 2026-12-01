package fit.iuh.modules.application;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface ProfileSkillRepository extends JpaRepository<ProfileSkill, UUID> {
    List<ProfileSkill> findByApplicationProfileIdOrderBySortOrderAscIdAsc(UUID applicationProfileId);
    Optional<ProfileSkill> findByApplicationProfileIdAndSkillCode(UUID applicationProfileId, String skillCode);
    void deleteByApplicationProfileId(UUID applicationProfileId);
}
