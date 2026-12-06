package fit.iuh.modules.application;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface ProfileSkillRepository extends JpaRepository<ProfileSkill, UUID> {
    List<ProfileSkill> findByApplicationProfileIdOrderBySortOrderAscIdAsc(UUID applicationProfileId);
    List<ProfileSkill> findByApplicationProfileIdInOrderBySortOrderAscIdAsc(Collection<UUID> applicationProfileIds);
    Optional<ProfileSkill> findByApplicationProfileIdAndSkillCode(UUID applicationProfileId, String skillCode);
    @org.springframework.data.jpa.repository.Modifying
    @org.springframework.data.jpa.repository.Query("delete from ProfileSkill s where s.applicationProfileId = ?1")
    void deleteByApplicationProfileId(UUID applicationProfileId);
}
