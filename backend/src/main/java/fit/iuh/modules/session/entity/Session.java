package fit.iuh.modules.session.entity;

import fit.iuh.modules.application.ApplicationProfile;
import jakarta.persistence.*;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.Formula;

import java.time.Instant;
import java.util.UUID;

@Entity
@Table(name = "interview_sessions")
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class Session {

    @Id
    @Column(name = "id", updatable = false, nullable = false)
    private UUID id;

    @Column(name = "standalone_user_id")
    private UUID userId;

    @ManyToOne
    @JoinColumn(name = "application_profile_id")
    private ApplicationProfile applicationProfile;

    @Column(name = "attempt_number")
    private Integer attemptNumber;

    @Column(name = "blueprint_revision")
    private Integer blueprintRevision;

    @ManyToOne(fetch = FetchType.EAGER)
    @JoinColumn(name = "resume_id")
    private Resume resume;

    @ManyToOne(fetch = FetchType.EAGER)
    @JoinColumn(name = "jd_id")
    private JobDescription jobDescription;

    @Column(name = "role_title", length = 255)
    private String roleTitle;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false, length = 32)
    @Builder.Default
    private SessionStatus status = SessionStatus.NOT_STARTED;

    @Column(name = "interaction_mode", length = 16)
    private String interactionMode;

    @Column(name = "session_purpose", nullable = false, length = 16)
    @Builder.Default
    private String sessionPurpose = "ASSESSMENT";

    @Column(name = "focused_question_mode", length = 32)
    private String focusedQuestionMode;

    @Column(name = "termination_reason", length = 64)
    private String terminationReason;

    @Column(name = "weighted_readiness_percent")
    private Short weightedReadinessPercent;

    @Column(name = "user_rating")
    private Short userRating;

    @Column(name = "user_feedback_text", columnDefinition = "text")
    private String userFeedbackText;

    @Column(name = "state_version", nullable = false)
    @Builder.Default
    private long stateVersion = 0L;

    @Formula("read_interview_session_configuration(id)")
    private String configJson;

    @Formula("read_interview_snapshot(id)")
    private String snapshotJson;

    @Formula("cast(read_relational_payload(public_payload_id) as text)")
    private String publicJson;

    @Column(name = "grading_due_at")
    private Instant gradingDueAt;

    @Column(name = "expires_at")
    private Instant expiresAt;

    @Column(name = "grading_attempt", nullable = false)
    @Builder.Default
    private int gradingAttempt = 0;

    @Column(name = "created_at", updatable = false, nullable = false)
    private Instant createdAt;

    @Column(name = "started_at")
    private Instant startedAt;

    @Column(name = "ended_at")
    private Instant endedAt;

    @PrePersist
    protected void onCreate() {
        prepareOwner();
        if (createdAt == null) {
            createdAt = Instant.now();
        }
        if (status == null) {
            status = SessionStatus.NOT_STARTED;
        }
        if (sessionPurpose == null || sessionPurpose.isBlank()) {
            sessionPurpose = "ASSESSMENT";
        }
    }

    @PreUpdate
    void prepareOwner() {
        if (applicationProfile != null) userId = null;
    }

    public UUID getUserId() {
        UUID profileOwner = applicationProfile == null ? null : applicationProfile.getUserId();
        return profileOwner == null ? userId : profileOwner;
    }

    @Transient
    public Resume getEffectiveResume() {
        return applicationProfile != null ? applicationProfile.getResume() : resume;
    }

    @Transient
    public JobDescription getEffectiveJobDescription() {
        return applicationProfile != null ? applicationProfile.getJobDescription() : jobDescription;
    }

    @Transient
    public boolean hasStartedInterview() {
        return stateVersion > 0 && publicJson != null;
    }
}
