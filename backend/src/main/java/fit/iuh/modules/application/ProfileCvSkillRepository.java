package fit.iuh.modules.application;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.UUID;

public interface ProfileCvSkillRepository extends JpaRepository<ProfileCvSkill, UUID> {
    List<ProfileCvSkill> findByApplicationProfileIdOrderBySortOrderAscIdAsc(UUID applicationProfileId);
    @org.springframework.data.jpa.repository.Modifying
    @org.springframework.data.jpa.repository.Query("delete from ProfileCvSkill s where s.applicationProfileId = ?1")
    void deleteByApplicationProfileId(UUID applicationProfileId);
}
