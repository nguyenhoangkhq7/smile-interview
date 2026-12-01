package fit.iuh.modules.session;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import fit.iuh.modules.application.ApplicationProfile;
import fit.iuh.modules.application.ProfileRubricSyncService;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.evidence.InterviewTurnRepository;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionAnalysis;
import fit.iuh.modules.session.entity.SessionStatus;
import fit.iuh.modules.session.repository.JobDescriptionRepository;
import fit.iuh.modules.session.repository.ResumeRepository;
import fit.iuh.modules.session.repository.SessionAnalysisRepository;
import fit.iuh.modules.session.repository.SessionRepository;
import fit.iuh.modules.session.service.impl.SessionServiceImpl;
import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class SessionServiceImplTest {
    private final SessionRepository sessions = mock(SessionRepository.class);
    private final SessionAnalysisRepository analyses = mock(SessionAnalysisRepository.class);
    private final ProfileRubricSyncService rubricSync = mock(ProfileRubricSyncService.class);
    private final ResumeRepository resumes = mock(ResumeRepository.class);
    private final JobDescriptionRepository jds = mock(JobDescriptionRepository.class);
    private final InterviewTurnRepository turns = mock(InterviewTurnRepository.class);
    private final EvidenceJson json = new EvidenceJson(new ObjectMapper());
    private final SessionServiceImpl service = new SessionServiceImpl(
            sessions, analyses, rubricSync, resumes, jds, turns, json);

    @Test
    void getSessionsByUserNormalizesUploadDraftsAndPropagatesRunAndCompany() {
        UUID userId = UUID.randomUUID();
        UUID profileId = UUID.randomUUID();
        UUID draftId = UUID.randomUUID();
        UUID activeV2Id = UUID.randomUUID();
        var resume = Resume.builder().id(UUID.randomUUID()).userId(userId).fileName("cv.pdf").build();
        var jd = JobDescription.builder().id(UUID.randomUUID()).userId(userId).title("Backend JD").build();
        var profile = new ApplicationProfile();
        profile.setId(profileId);
        profile.setTitle("Backend Profile");
        profile.setCompany("Smile Corp");
        profile.setResume(resume);
        profile.setJobDescription(jd);

        var staleDraft = Session.builder()
                .id(draftId)
                .userId(userId)
                .resume(resume)
                .jobDescription(jd)
                .roleTitle("Backend Developer")
                .status(SessionStatus.IN_PROGRESS)
                .stateVersion(0L)
                .createdAt(Instant.now())
                .build();

        var activeV2 = Session.builder()
                .id(activeV2Id)
                .userId(userId)
                .applicationProfile(profile)
                .attemptNumber(2)
                .roleTitle("Backend Developer")
                .status(SessionStatus.IN_PROGRESS)
                .stateVersion(1L)
                .publicJson("{\"state_version\":1,\"is_finished\":false}")
                .createdAt(Instant.now())
                .startedAt(Instant.now())
                .build();

        when(sessions.findActiveUserSessionsOrderByCreatedAtDesc(userId))
                .thenReturn(List.of(staleDraft, activeV2));
        when(analyses.findAllById(List.of(draftId))).thenReturn(List.of(
                SessionAnalysis.builder().sessionId(draftId).skillGapJson("[]").gapReportJson("{}").build()));
        when(rubricSync.reconstructSkillsNode(profileId)).thenReturn((ArrayNode) json.read("[]"));

        var result = service.getSessionsByUser(userId);
        assertThat(result).hasSize(2);

        var draftDto = result.get(0);
        assertThat(draftDto.getStatus()).isEqualTo("Not started");
        assertThat(draftDto.getHasInterviewRun()).isFalse();
        assertThat(draftDto.getApplicationProfileId()).isNull();

        var activeV2Dto = result.get(1);
        assertThat(activeV2Dto.getStatus()).isEqualTo("In progress");
        assertThat(activeV2Dto.getHasInterviewRun()).isTrue();
        assertThat(activeV2Dto.getApplicationProfileTitle()).isEqualTo("Backend Profile");
        assertThat(activeV2Dto.getApplicationProfileCompany()).isEqualTo("Smile Corp");
        assertThat(activeV2Dto.getAttemptNumber()).isEqualTo(2);
    }

    @Test
    void deleteSessionDeletesDraftAndRejectsProfileAttempts() {
        UUID userId = UUID.randomUUID();
        User owner = User.builder().id(userId).build();
        UUID draftId = UUID.randomUUID();
        UUID attemptId = UUID.randomUUID();

        var draft = Session.builder().id(draftId).userId(userId).status(SessionStatus.NOT_STARTED).build();
        when(sessions.lockById(draftId)).thenReturn(Optional.of(draft));
        service.deleteSession(owner, draftId);
        verify(sessions).delete(draft);

        var profile = new ApplicationProfile();
        profile.setId(UUID.randomUUID());
        var attempt = Session.builder().id(attemptId).userId(userId).applicationProfile(profile).build();
        when(sessions.lockById(attemptId)).thenReturn(Optional.of(attempt));
        assertThatThrownBy(() -> service.deleteSession(owner, attemptId))
                .isInstanceOfSatisfying(ResponseStatusException.class,
                        ex -> assertThat(ex.getStatusCode().value()).isEqualTo(409));
        verify(sessions, never()).delete(attempt);
    }
}
