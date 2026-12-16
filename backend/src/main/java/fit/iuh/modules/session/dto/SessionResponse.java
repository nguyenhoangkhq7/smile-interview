package fit.iuh.modules.session.dto;

import fit.iuh.modules.evidence.InterviewReadinessEvidence;
import fit.iuh.modules.evidence.InterviewTurn;
import fit.iuh.modules.session.entity.Session;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class SessionResponse {

    private UUID id;
    private UUID applicationProfileId;
    private String applicationProfileTitle;
    private String applicationProfileCompany;
    private Integer attemptNumber;
    private UUID userId;
    private UUID resumeId;
    private String resumeFileName;
    private String cvFileUrl;
    private UUID jdId;
    private String jdTitle;
    private String jdFileUrl;
    private String status;
    private Boolean hasInterviewRun;
    private String interactionMode;
    private String sessionPurpose;
    private String recheckAssessment;
    private String focusedQuestionMode;
    private String terminationReason;
    private Short weightedReadinessPercent;
    private String roleTitle;
    private List<InterviewReadinessEvidence> readinessObjectives;
    private Integer userRating;
    private String userFeedbackText;
    private String skillGapJson;
    private String gapReportJson;
    private Instant startedAt;
    private Instant endedAt;
    private List<SessionTurnDto> turns;

    public record SessionTurnDto(
            UUID id,
            String externalTurnId,
            int turnIndex,
            String objectiveCode,
            String questionMode,
            Short questionDepth,
            String question,
            String answer,
            String submittedCode,
            String feedback,
            boolean isPending
    ) {
        public static SessionTurnDto from(InterviewTurn t) {
            if (t == null) return null;
            return new SessionTurnDto(
                    t.getId(),
                    t.getExternalTurnId(),
                    t.getTurnIndex(),
                    t.getObjectiveCode(),
                    t.getQuestionMode(),
                    t.getQuestionDepth(),
                    t.getQuestionText(),
                    t.getAnswerText(),
                    t.getSubmittedCode(),
                    t.getFeedbackText(),
                    t.isPending()
            );
        }
    }

    public static SessionResponse from(Session session) {
        return from(session, null, null, null);
    }

    public static SessionResponse from(Session session, List<InterviewTurn> turns) {
        return from(session, turns, null, null);
    }

    public static SessionResponse from(Session session, List<InterviewTurn> turns, String skillGapJson, String gapReportJson) {
        if (session == null) return null;
        var profile = session.getApplicationProfile();
        var resume = session.getEffectiveResume();
        var jd = session.getEffectiveJobDescription();
        return SessionResponse.builder()
                .id(session.getId())
                .applicationProfileId(profile != null ? profile.getId() : null)
                .applicationProfileTitle(profile != null ? profile.getTitle() : null)
                .applicationProfileCompany(profile != null ? profile.getCompany() : null)
                .attemptNumber(session.getAttemptNumber())
                .userId(session.getUserId())
                .resumeId(resume != null ? resume.getId() : null)
                .resumeFileName(resume != null ? resume.getFileName() : null)
                .cvFileUrl(resume != null ? resume.getFileUrl() : null)
                .jdId(jd != null ? jd.getId() : null)
                .jdTitle(jd != null ? jd.getTitle() : null)
                .jdFileUrl(jd != null ? jd.getFileUrl() : null)
                .status(session.getStatus() != null ? session.getStatus().apiLabel() : "Not started")
                .hasInterviewRun(session.hasStartedInterview())
                .interactionMode(session.getInteractionMode())
                .sessionPurpose(session.getSessionPurpose())
                .focusedQuestionMode(session.getFocusedQuestionMode())
                .terminationReason(session.getTerminationReason())
                .weightedReadinessPercent(session.getWeightedReadinessPercent())
                .roleTitle(session.getRoleTitle())
                .userRating(session.getUserRating() != null ? session.getUserRating().intValue() : null)
                .userFeedbackText(session.getUserFeedbackText())
                .skillGapJson(skillGapJson)
                .gapReportJson(gapReportJson)
                .startedAt(session.getStartedAt() != null ? session.getStartedAt() : session.getCreatedAt())
                .endedAt(session.getEndedAt())
                .turns(turns != null ? turns.stream().map(SessionTurnDto::from).toList() : null)
                .build();
    }
}
