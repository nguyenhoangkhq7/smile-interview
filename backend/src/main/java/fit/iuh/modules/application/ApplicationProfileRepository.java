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
    List<ApplicationProfile> findByUserIdAndStatusInAndDeletedAtIsNullOrderByCreatedAtDesc(UUID userId, Collection<String> statuses);
    List<ApplicationProfile> findByUserIdAndStatusAndDeletedAtIsNotNullOrderByDeletedAtDesc(UUID userId, String status);
    boolean existsByResumeId(UUID resumeId);
    boolean existsByJobDescriptionId(UUID jobDescriptionId);

    @Query("select p from ApplicationProfile p where p.deletedAt <= :cutoff")
    List<ApplicationProfile> findExpired(@Param("cutoff") Instant cutoff);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select p from ApplicationProfile p where p.id = :id")
    Optional<ApplicationProfile> lockById(@Param("id") UUID id);

    boolean existsByIdAndAnalysisReportAnalyzedAtIsNotNull(UUID id);

    @Query("""
            select p.analysisReport from ApplicationProfile p
            where p.id = :id and p.analysisReport.analyzedAt is not null
            """)
    Optional<ProfileAnalysisReport> findAnalysisReport(@Param("id") UUID id);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Transactional
    @Query("delete from ApplicationProfile p where p.id in :ids")
    void deleteByIds(@Param("ids") Collection<UUID> ids);

    @Transactional
    @Query(value = """
            SELECT store_profile_blueprint_if_absent(:id, CAST(:blueprintJson AS jsonb))
            """, nativeQuery = true)
    int savePrewarmedBlueprintIfAbsent(@Param("id") UUID id, @Param("blueprintJson") String blueprintJson);

    @Query(value = "SELECT bind_interview_blueprint(:id, CAST(:snapshot AS jsonb))", nativeQuery = true)
    int bindInterviewBlueprint(@Param("id") UUID id, @Param("snapshot") String snapshot);

    @Query(value = """
            SELECT CAST(read_profile_blueprint_revision(:id,:revision) AS text)
            WHERE EXISTS (SELECT 1 FROM profile_objectives WHERE application_profile_id=:id AND blueprint_revision=:revision)
            """, nativeQuery = true)
    String readRevision(@Param("id") UUID id, @Param("revision") int revision);

    @Query(value = "SELECT publish_calibrated_blueprint(:id,:expected,:analysis,CAST(:payload AS jsonb))", nativeQuery = true)
    int publishRevision(@Param("id") UUID id, @Param("expected") int expected,
                        @Param("analysis") UUID analysis, @Param("payload") String payload);
}
