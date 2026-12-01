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

    List<Session> findByUserIdOrderByCreatedAtDesc(UUID userId);

    @Query("""
            select s from Session s left join s.applicationProfile p
            where s.userId = :userId and (p is null or p.deletedAt is null)
            order by s.createdAt desc
            """)
    List<Session> findActiveUserSessionsOrderByCreatedAtDesc(@Param("userId") UUID userId);

    @Query("""
            SELECT s.id AS sessionId, s.publicJson AS publicJson
            FROM Session s WHERE s.id IN :ids AND s.publicJson IS NOT NULL
            """)
    List<PublicReport> findPublicReports(@Param("ids") Collection<UUID> ids);

    @Query(value = """
            SELECT * FROM interview_sessions WHERE grading_due_at <= CURRENT_TIMESTAMP
            ORDER BY grading_due_at, id LIMIT 1 FOR UPDATE SKIP LOCKED
            """, nativeQuery = true)
    Optional<Session> lockNextSubmission();

    @Modifying
    @Transactional
    @Query("delete from Session s where s.applicationProfile.id = :profileId")
    int deleteByApplicationProfileId(@Param("profileId") UUID profileId);
}
