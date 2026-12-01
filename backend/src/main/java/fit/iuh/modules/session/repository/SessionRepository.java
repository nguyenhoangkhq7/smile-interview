package fit.iuh.modules.session.repository;

import fit.iuh.modules.session.entity.Session;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

@Repository
public interface SessionRepository extends JpaRepository<Session, String> {

    java.util.List<Session> findByApplicationProfileIdOrderByAttemptNumberDesc(java.util.UUID profileId);

    @org.springframework.data.jpa.repository.Lock(jakarta.persistence.LockModeType.PESSIMISTIC_WRITE)
    @org.springframework.data.jpa.repository.Query("select s from Session s where s.id = :id")
    java.util.Optional<Session> lockById(@org.springframework.data.repository.query.Param("id") String id);

    java.util.List<Session> findByUserIdOrderByStartedAtDesc(java.util.UUID userId);

    @org.springframework.data.jpa.repository.Query("""
            select s from Session s left join s.applicationProfile p
            where s.userId = :userId and (p is null or p.deletedAt is null)
            order by s.startedAt desc
            """)
    java.util.List<Session> findActiveUserSessionsOrderByStartedAtDesc(@org.springframework.data.repository.query.Param("userId") java.util.UUID userId);

    @org.springframework.data.jpa.repository.Modifying
    @org.springframework.transaction.annotation.Transactional
    @org.springframework.data.jpa.repository.Query("delete from Session s where s.applicationProfile.id = :profileId")
    int deleteByApplicationProfileId(@org.springframework.data.repository.query.Param("profileId") java.util.UUID profileId);
}
