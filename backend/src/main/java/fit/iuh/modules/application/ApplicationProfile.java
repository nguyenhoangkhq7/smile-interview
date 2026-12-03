package fit.iuh.modules.application;

import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.ColumnTransformer;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.Objects;
import java.util.UUID;

@Entity
@Table(name = "application_profiles")
@Getter
@Setter
@NoArgsConstructor
public class ApplicationProfile {

    @Id
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "title", nullable = false, length = 200)
    private String title;

    @Column(name = "company", length = 200)
    private String company;

    @Column(name = "role_title", nullable = false)
    private String roleTitle;

    @ManyToOne(optional = false)
    @JoinColumn(name = "resume_id", nullable = false)
    private Resume resume;

    @ManyToOne(optional = false)
    @JoinColumn(name = "jd_id", nullable = false)
    private JobDescription jobDescription;

    @Column(name = "matching_score", precision = 5, scale = 4)
    private BigDecimal matchingScore;

    @Column(name = "analysis_degraded", nullable = false)
    private boolean analysisDegraded;

    public static final String STATUS_DRAFT = "DRAFT";
    public static final String STATUS_ACTIVE = "ACTIVE";

    /** DRAFT while CV/JD are being prepared and analyzed; ACTIVE once the user saved the profile. */
    @Column(name = "status", nullable = false, length = 16)
    private String status = STATUS_ACTIVE;

    @Column(name = "input_key", length = 64)
    private String inputKey;

    @Column(name = "runtime_revision", nullable = false)
    private long runtimeRevision;

    @Column(name = "analyzed_at")
    private Instant analyzedAt;

    /** Null until the analysis of a DRAFT profile completes. */
    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "gap_report_json", columnDefinition = "jsonb")
    private String gapReportJson;

    @Transient
    public boolean isDraft() {
        return STATUS_DRAFT.equals(status);
    }

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "blueprint_json", columnDefinition = "jsonb")
    @ColumnTransformer(read = "rewrite_blueprint_evidence(blueprint_json, true)",
            write = "rewrite_blueprint_evidence(CAST(? AS jsonb), false)")
    private String blueprintJson;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "deleted_at")
    private Instant deletedAt;

    @PrePersist
    protected void onCreate() {
        if (createdAt == null) {
            createdAt = Instant.now();
        }
    }

    @Transient
    public String getCvFilename() {
        return resume == null ? null : resume.getFileName();
    }

    @Transient
    public String getJdTitle() {
        return jobDescription == null ? null : jobDescription.getTitle();
    }

    @Transient
    public String getCvText() {
        return resume == null ? "" : Objects.requireNonNullElse(resume.getRawText(), "");
    }

    @Transient
    public String getJdText() {
        return jobDescription == null ? "" : Objects.requireNonNullElse(jobDescription.getRawText(), "");
    }
}
