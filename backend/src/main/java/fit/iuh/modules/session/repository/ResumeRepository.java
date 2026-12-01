package fit.iuh.modules.session.repository;

import fit.iuh.modules.session.entity.Resume;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface ResumeRepository extends JpaRepository<Resume, UUID> {
    List<Resume> findByUserIdOrderByCreatedAtDesc(UUID userId);
    List<Resume> findAllByOrderByCreatedAtDesc();
    Optional<Resume> findFirstByUserIdAndIsDefaultTrue(UUID userId);

    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE Resume r SET r.isDefault = false WHERE r.userId = :userId AND r.isDefault = true")
    int clearDefaultByUserId(@Param("userId") UUID userId);
}
