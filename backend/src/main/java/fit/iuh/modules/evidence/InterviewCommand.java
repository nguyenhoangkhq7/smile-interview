package fit.iuh.modules.evidence;

import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.Formula;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "interview_commands")
@Getter
@Setter
@NoArgsConstructor
public class InterviewCommand {

    @Id
    private UUID id;

    @Column(name = "session_id", nullable = false)
    private UUID sessionId;

    @Column(name = "request_id", nullable = false)
    private UUID requestId;

    @Column(name = "request_hash", length = 64, nullable = false)
    private String requestHash;

    @Column(name = "response_payload_id", nullable = false)
    private Long responsePayloadId;

    @Formula("cast(read_relational_payload(response_payload_id) as text)")
    private String responseJson;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @PrePersist
    protected void onCreate() {
        if (createdAt == null) {
            createdAt = Instant.now();
        }
    }
}
