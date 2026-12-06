package fit.iuh.modules.application;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;
import java.util.UUID;

public interface ProfileSkillTaskCvFindingRepository extends JpaRepository<ProfileSkillTaskCvFinding, UUID> {
    List<ProfileSkillTaskCvFinding> findBySkillTaskIdInOrderBySkillTaskIdAscSortOrderAscIdAsc(Collection<UUID> skillTaskIds);
}
