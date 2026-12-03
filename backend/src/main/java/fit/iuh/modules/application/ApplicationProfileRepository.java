package fit.iuh.modules.application;

import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.*;
import org.springframework.data.repository.query.Param;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.*;

public interface ApplicationProfileRepository extends JpaRepository<ApplicationProfile, UUID> {
    List<ApplicationProfile> findByUserIdOrderByCreatedAtDesc(UUID userId);
    List<ApplicationProfile> findByUserIdAndStatusAndDeletedAtIsNullOrderByCreatedAtDesc(UUID userId, String status);
    List<ApplicationProfile> findByUserIdAndStatusAndDeletedAtIsNotNullOrderByDeletedAtDesc(UUID userId, String status);
    boolean existsByResumeId(UUID resumeId);
    boolean existsByJobDescriptionId(UUID jobDescriptionId);

    @Query("select p from ApplicationProfile p where p.deletedAt <= :cutoff")
    List<ApplicationProfile> findExpired(@Param("cutoff") Instant cutoff);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select p from ApplicationProfile p where p.id = :id")
    Optional<ApplicationProfile> lockById(@Param("id") UUID id);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Transactional
    @Query("delete from ApplicationProfile p where p.id in :ids")
    void deleteByIds(@Param("ids") Collection<UUID> ids);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Transactional
    @Query(value = """
            UPDATE application_profiles
            SET blueprint_json = rewrite_blueprint_evidence(CAST(:blueprintJson AS jsonb), false)
            WHERE id = :id AND blueprint_json IS NULL
            """, nativeQuery = true)
    int savePrewarmedBlueprintIfAbsent(@Param("id") UUID id, @Param("blueprintJson") String blueprintJson);
}
