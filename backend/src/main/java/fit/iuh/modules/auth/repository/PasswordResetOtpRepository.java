package fit.iuh.modules.auth.repository;

import fit.iuh.modules.auth.entity.PasswordResetOtp;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface PasswordResetOtpRepository extends JpaRepository<PasswordResetOtp, UUID> {

    Optional<PasswordResetOtp> findFirstByUserIdOrderByCreatedAtDesc(UUID userId);

    long countByUserIdAndCreatedAtAfter(UUID userId, Instant since);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("""
            SELECT o FROM PasswordResetOtp o
            WHERE o.userId = :userId
              AND o.consumedAt IS NULL
              AND o.invalidatedAt IS NULL
            ORDER BY o.createdAt DESC
            """)
    List<PasswordResetOtp> findActiveByUserIdForUpdate(@Param("userId") UUID userId);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("SELECT o FROM PasswordResetOtp o WHERE o.resetTokenHash = :resetTokenHash")
    Optional<PasswordResetOtp> findByResetTokenHashForUpdate(@Param("resetTokenHash") String resetTokenHash);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("""
            UPDATE PasswordResetOtp o
            SET o.invalidatedAt = :now
            WHERE o.userId = :userId
              AND o.consumedAt IS NULL
              AND o.invalidatedAt IS NULL
            """)
    int invalidateActiveByUserId(@Param("userId") UUID userId, @Param("now") Instant now);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("""
            DELETE FROM PasswordResetOtp o
            WHERE o.createdAt < :cutoff
              AND (o.expiresAt < :cutoff OR o.consumedAt IS NOT NULL OR o.invalidatedAt IS NOT NULL)
            """)
    int deleteStaleBefore(@Param("cutoff") Instant cutoff);
}
