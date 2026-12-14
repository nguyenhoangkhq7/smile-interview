package fit.iuh.modules.application;

import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.DynamicUpdate;
import org.hibernate.annotations.Formula;

import java.time.Instant;
import java.util.Objects;
import java.util.UUID;

@Entity
@DynamicUpdate
@Table(name = "application_profiles")
@Getter
@Setter
@NoArgsConstructor
public class ApplicationProfile {

    @Id
    private UUID id;

    @Formula("job_description_owner(jd_id)")
    private UUID userId;

    @Column(name = "title", nullable = false, length = 200)
    private String title;

    @Column(name = "company", length = 200)
    private String company;

    @Column(name = "role_title", nullable = false)
    private String roleTitle;

    @Column(name = "target_seniority", length = 16)
    private String targetSeniority;

    @Column(name = "seniority_source", length = 20)
    private String senioritySource;

    @Column(name = "seniority_evidence", columnDefinition = "text[]")
    private String[] seniorityEvidence;

    @ManyToOne
    @JoinColumn(name = "resume_id")
    private Resume resume;

    @ManyToOne(optional = false)
    @JoinColumn(name = "jd_id", nullable = false)
    private JobDescription jobDescription;

    public static final String STATUS_DRAFT = "DRAFT";
    public static final String STATUS_ACTIVE = "ACTIVE";
    public static final String STATUS_PRACTICE = "PRACTICE";

    /** DRAFT while CV/JD are being prepared and analyzed; ACTIVE once the user saved the profile. */
    @Column(name = "status", nullable = false, length = 16)
    private String status = STATUS_ACTIVE;

    @Embedded
    private ProfileAnalysisReport analysisReport;

    @Transient
    public boolean isDraft() {
        return STATUS_DRAFT.equals(status);
    }

    @Transient
    public boolean isPractice() {
        return STATUS_PRACTICE.equals(status);
    }

    @Formula("cast(read_profile_blueprint(id) as text)")
    private String blueprintJson;

    @Column(name = "blueprint_revision", insertable = false, updatable = false)
    private int blueprintRevision;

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
