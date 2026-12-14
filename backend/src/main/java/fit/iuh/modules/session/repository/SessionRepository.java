package fit.iuh.modules.session.repository;

import fit.iuh.modules.session.entity.Session;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface SessionRepository extends JpaRepository<Session, UUID> {

    interface PublicReport {
        UUID getSessionId();
        String getPublicJson();
    }

    List<Session> findByApplicationProfileIdOrderByAttemptNumberDesc(UUID profileId);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select s from Session s where s.id = :id")
    Optional<Session> lockById(@Param("id") UUID id);

    @Query("""
            select s from Session s left join s.applicationProfile p
            where coalesce(s.userId, p.userId) = :userId order by s.createdAt desc
            """)
    List<Session> findByUserIdOrderByCreatedAtDesc(@Param("userId") UUID userId);

    @Query("""
            select s from Session s left join s.applicationProfile p
            where coalesce(s.userId, p.userId) = :userId and (p is null or p.deletedAt is null)
            order by s.createdAt desc
            """)
    List<Session> findActiveUserSessionsOrderByCreatedAtDesc(@Param("userId") UUID userId);

    @Query(value = """
            SELECT id AS "sessionId", read_relational_payload(public_payload_id)::text AS "publicJson"
            FROM interview_sessions WHERE id IN (:ids) AND public_payload_id IS NOT NULL
            """, nativeQuery = true)
    List<PublicReport> findPublicReports(@Param("ids") Collection<UUID> ids);

    @Query(value = """
            SELECT id FROM interview_sessions WHERE grading_due_at <= CURRENT_TIMESTAMP
            ORDER BY (ended_at IS NOT NULL), grading_due_at, id LIMIT 1 FOR UPDATE SKIP LOCKED
            """, nativeQuery = true)
    Optional<UUID> lockNextSubmissionId();

    default Optional<Session> lockNextSubmission() {
        return lockNextSubmissionId().flatMap(this::findById);
    }

    @Query(value = """
            SELECT id FROM interview_sessions
            WHERE status = 'IN_PROGRESS' AND grading_due_at IS NULL AND expires_at <= :now
            ORDER BY expires_at, id LIMIT 16
            """, nativeQuery = true)
    List<UUID> findExpiredInterviews(@Param("now") Instant now);

    @Query(value = """
            SELECT id FROM interview_sessions
            WHERE application_profile_id = :profileId AND application_profile_owner(:profileId) = :owner
                AND status = 'IN_PROGRESS' AND grading_due_at IS NULL AND expires_at <= :now
            """, nativeQuery = true)
    Optional<UUID> findExpiredProfileInterview(@Param("profileId") UUID profileId, @Param("owner") UUID owner,
                                               @Param("now") Instant now);

    @Transactional
    @Query(value = """
            SELECT CAST(store_interview_configuration(CAST(:config AS jsonb), :id) AS text)
            """, nativeQuery = true)
    String storeConfiguration(@Param("id") UUID id, @Param("config") String config);

    @Transactional
    @Query(value = """
            SELECT store_interview_payloads(:id, CAST(:snapshot AS jsonb), CAST(:visible AS jsonb))
            """, nativeQuery = true)
    Long storePayloads(@Param("id") UUID id, @Param("snapshot") String snapshot, @Param("visible") String visible);

    @Modifying
    @Transactional
    @Query("delete from Session s where s.applicationProfile.id = :profileId")
    int deleteByApplicationProfileId(@Param("profileId") UUID profileId);
}
