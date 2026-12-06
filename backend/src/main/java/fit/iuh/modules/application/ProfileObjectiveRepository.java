package fit.iuh.modules.application;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface ProfileObjectiveRepository extends JpaRepository<ProfileObjective, UUID> {
    List<ProfileObjective> findByApplicationProfileIdAndBlueprintRevisionOrderBySortOrderAscIdAsc(UUID applicationProfileId, int blueprintRevision);

    @Query(value = """
            SELECT o.* FROM profile_objectives o JOIN application_profiles p ON p.id=o.application_profile_id
            WHERE p.id=:profile AND o.blueprint_revision=p.blueprint_revision AND o.objective_code=:code
            """, nativeQuery = true)
    Optional<ProfileObjective> findByApplicationProfileIdAndObjectiveCode(@Param("profile") UUID profile, @Param("code") String code);
}
