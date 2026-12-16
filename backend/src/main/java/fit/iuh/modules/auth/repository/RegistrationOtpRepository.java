package fit.iuh.modules.auth.repository;

import fit.iuh.modules.auth.entity.RegistrationOtp;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Optional;

public interface RegistrationOtpRepository extends JpaRepository<RegistrationOtp, String> {
    @Modifying
    @Query(value = "INSERT INTO registration_otps (email) VALUES (:email) ON CONFLICT (email) DO NOTHING", nativeQuery = true)
    void createIfAbsent(@Param("email") String email);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("SELECT o FROM RegistrationOtp o WHERE o.email = :email")
    Optional<RegistrationOtp> findForUpdate(@Param("email") String email);
}
