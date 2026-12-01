package fit.iuh.modules.session.dto;

import fit.iuh.modules.evidence.InterviewReadinessEvidence;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionTurn;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class SessionResponse {

    private String id;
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
    private String interviewType;
    private String roleTitle;
    private Integer overallScore;
    private List<InterviewReadinessEvidence> readinessObjectives;
    private String overallFeedback;
    private Integer userRating;
    private String userFeedbackText;
    private String skillGapJson;
    private String gapReportJson;
    private String aiInterviewSessionId;
    private String interviewReportJson;
    private LocalDateTime startedAt;
    private LocalDateTime endedAt;
    private List<SessionTurnDto> turns;

    public record SessionTurnDto(
            Long id,
            String question,
            String answer,
            Integer score,
            String strengths,
            String improvements,
            String suggestedAnswer,
            String topicTag,
            Boolean isDeepDive
    ) {
        public static SessionTurnDto from(SessionTurn t) {
            if (t == null) return null;
            return new SessionTurnDto(
                    t.getId(),
                    t.getQuestion(),
                    t.getAnswer(),
                    t.getScore(),
                    t.getStrengths(),
                    t.getImprovements(),
                    t.getSuggestedAnswer(),
                    t.getTopicTag(),
                    t.getIsDeepDive()
            );
        }
    }

    public static SessionResponse from(Session session) {
        return from(session, null);
    }

    public static SessionResponse from(Session session, List<SessionTurn> turns) {
        return from(session, turns, false);
    }

    public static SessionResponse from(Session session, List<SessionTurn> turns, boolean hasInterviewRun) {
        if (session == null) return null;
        return SessionResponse.builder()
                .id(session.getId())
                .applicationProfileId(session.getApplicationProfile() != null ? session.getApplicationProfile().getId() : null)
                .applicationProfileTitle(session.getApplicationProfile() != null ? session.getApplicationProfile().getTitle() : null)
                .applicationProfileCompany(session.getApplicationProfile() != null ? session.getApplicationProfile().getCompany() : null)
                .attemptNumber(session.getAttemptNumber())
                .userId(session.getUserId())
                .resumeId(session.getResume() != null ? session.getResume().getId() : null)
                .resumeFileName(session.getResume() != null ? session.getResume().getFileName() : null)
                .cvFileUrl(session.getResume() != null ? session.getResume().getFileUrl() : null)
                .jdId(session.getJobDescription() != null ? session.getJobDescription().getId() : null)
                .jdTitle(session.getJobDescription() != null ? session.getJobDescription().getTitle() : null)
                .jdFileUrl(session.getJobDescription() != null ? session.getJobDescription().getFileUrl() : null)
                .status(session.getStatus())
                .hasInterviewRun(hasInterviewRun)
                .interviewType(session.getInterviewType())
                .roleTitle(session.getRoleTitle())
                .overallScore(session.getOverallScore())
                .overallFeedback(session.getOverallFeedback())
                .userRating(session.getUserRating())
                .userFeedbackText(session.getUserFeedbackText())
                .skillGapJson(session.getSkillGapJson())
                .gapReportJson(session.getGapReportJson())
                .aiInterviewSessionId(session.getAiInterviewSessionId())
                .interviewReportJson(session.getInterviewReportJson())
                .startedAt(session.getStartedAt())
                .endedAt(session.getEndedAt())
                .turns(turns != null ? turns.stream().map(SessionTurnDto::from).toList() : null)
                .build();
    }
}
