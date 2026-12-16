package fit.iuh.modules.auth.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.Getter;
import lombok.Setter;

import java.time.Instant;

@Entity
@Table(name = "registration_otps")
@Getter
@Setter
public class RegistrationOtp {
    @Id
    @Column(length = 254)
    private String email;
    @Column(name = "otp_hash", length = 64)
    private String otpHash;
    private Instant expiresAt;
    private Instant sentAt;
    @Column(nullable = false)
    private int attemptCount;
    @Column(nullable = false)
    private int requestCount;
    private Instant windowStartedAt;
}
