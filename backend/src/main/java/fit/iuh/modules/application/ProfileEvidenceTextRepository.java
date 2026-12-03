package fit.iuh.modules.application;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Collection;
import java.util.List;
import java.util.UUID;

public interface ProfileEvidenceTextRepository extends JpaRepository<ProfileEvidenceText, UUID> {
    List<ProfileEvidenceText> findByProfileSkillIdInOrderByProfileSkillIdAscSortOrderAscIdAsc(Collection<UUID> profileSkillIds);
    List<ProfileEvidenceText> findByCvSkillIdInOrderByCvSkillIdAscSortOrderAscIdAsc(Collection<UUID> cvSkillIds);
    List<ProfileEvidenceText> findByEligibilityConditionIdInOrderByEligibilityConditionIdAscSortOrderAscIdAsc(Collection<UUID> eligibilityConditionIds);
    List<ProfileEvidenceText> findBySkillTaskIdInOrderBySkillTaskIdAscKindAscSortOrderAscIdAsc(Collection<UUID> skillTaskIds);

    void deleteByProfileSkillIdIn(Collection<UUID> profileSkillIds);
    void deleteByCvSkillIdIn(Collection<UUID> cvSkillIds);
    void deleteByEligibilityConditionIdIn(Collection<UUID> eligibilityConditionIds);
    void deleteBySkillTaskIdIn(Collection<UUID> skillTaskIds);
}
