package fit.iuh.modules.application;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;
import java.util.UUID;

public interface ProfileSkillTaskRepository extends JpaRepository<ProfileSkillTask, UUID> {
    List<ProfileSkillTask> findByProfileSkillIdInOrderByProfileSkillIdAscSortOrderAscIdAsc(Collection<UUID> profileSkillIds);
    void deleteByProfileSkillIdIn(Collection<UUID> profileSkillIds);
}
