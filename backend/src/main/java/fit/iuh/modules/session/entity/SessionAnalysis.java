package fit.iuh.modules.session.entity;

import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "session_analyses")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class SessionAnalysis {

    @Id
    @Column(name = "session_id", nullable = false)
    private UUID sessionId;

    @Column(name = "input_key", nullable = false, length = 64)
    private String inputKey;

    @Column(name = "runtime_revision", nullable = false)
    private long runtimeRevision;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "skill_gap_json", columnDefinition = "jsonb", nullable = false)
    private String skillGapJson;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "gap_report_json", columnDefinition = "jsonb", nullable = false)
    private String gapReportJson;

    @Column(name = "analyzed_at", nullable = false)
    private Instant analyzedAt;

    @PrePersist
    protected void onCreate() {
        if (analyzedAt == null) {
            analyzedAt = Instant.now();
        }
    }
}
