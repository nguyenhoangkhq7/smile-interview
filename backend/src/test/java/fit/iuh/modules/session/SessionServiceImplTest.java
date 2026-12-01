package fit.iuh.modules.session;

import com.fasterxml.jackson.databind.ObjectMapper;
import fit.iuh.modules.application.ApplicationProfile;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.EvidenceJson;
import fit.iuh.modules.evidence.InterviewRunRepository;
import fit.iuh.modules.session.entity.JobDescription;
import fit.iuh.modules.session.entity.Resume;
import fit.iuh.modules.session.entity.Session;
import fit.iuh.modules.session.entity.SessionTurn;
import fit.iuh.modules.session.repository.JobDescriptionRepository;
import fit.iuh.modules.session.repository.ResumeRepository;
import fit.iuh.modules.session.repository.SessionRepository;
import fit.iuh.modules.session.repository.SessionTurnRepository;
import fit.iuh.modules.session.service.impl.SessionServiceImpl;
import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDateTime;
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
    private final ResumeRepository resumes = mock(ResumeRepository.class);
    private final JobDescriptionRepository jds = mock(JobDescriptionRepository.class);
    private final SessionTurnRepository turns = mock(SessionTurnRepository.class);
    private final InterviewRunRepository runs = mock(InterviewRunRepository.class);
    private final SessionServiceImpl service = new SessionServiceImpl(
            sessions, resumes, jds, turns, runs, new EvidenceJson(new ObjectMapper()));

    @Test
    void getSessionsByUserNormalizesUploadDraftsAndPropagatesRunAndCompany() {
        UUID userId = UUID.randomUUID();
        UUID profileId = UUID.randomUUID();
        var resume = Resume.builder().id(UUID.randomUUID()).userId(userId).fileName("cv.pdf").build();
        var jd = JobDescription.builder().id(UUID.randomUUID()).userId(userId).title("Backend JD").build();
        var profile = new ApplicationProfile();
        profile.setId(profileId);
        profile.setTitle("Backend Profile");
        profile.setCompany("Smile Corp");

        var staleDraft = Session.builder()
                .id("draft-1")
                .userId(userId)
                .resume(resume)
                .jobDescription(jd)
                .roleTitle("Backend Developer")
                .status("In progress")
                .skillGapJson("[]")
                .gapReportJson("{}")
                .startedAt(LocalDateTime.now())
                .build();

        var activeV2 = Session.builder()
                .id("v2-active")
                .userId(userId)
                .applicationProfile(profile)
                .attemptNumber(2)
                .resume(resume)
                .jobDescription(jd)
                .roleTitle("Backend Developer")
                .status("In progress")
                .startedAt(LocalDateTime.now())
                .build();

        var legacyActive = Session.builder()
                .id("v1-active")
                .userId(userId)
                .roleTitle("Frontend Developer")
                .status("In progress")
                .startedAt(LocalDateTime.now())
                .build();

        when(sessions.findActiveUserSessionsOrderByStartedAtDesc(userId))
                .thenReturn(List.of(staleDraft, activeV2, legacyActive));
        when(runs.findExistingSessionIds(List.of("draft-1", "v2-active", "v1-active")))
                .thenReturn(List.of("v2-active"));
        when(turns.findBySessionIdOrderByIdAsc("draft-1")).thenReturn(List.of());
        when(turns.findBySessionIdOrderByIdAsc("v2-active")).thenReturn(List.of());
        when(turns.findBySessionIdOrderByIdAsc("v1-active")).thenReturn(List.of(
                SessionTurn.builder().id(1L).sessionId("v1-active").question("Q1").answer("A1").build()));

        var result = service.getSessionsByUser(userId);
        assertThat(result).hasSize(3);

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

        var legacyDto = result.get(2);
        assertThat(legacyDto.getStatus()).isEqualTo("In progress");
        assertThat(legacyDto.getHasInterviewRun()).isFalse();
    }

    @Test
    void deleteSessionDeletesDraftAndRejectsProfileAttempts() {
        UUID userId = UUID.randomUUID();
        User owner = User.builder().id(userId).build();

        var draft = Session.builder().id("draft-1").userId(userId).status("Not started").build();
        when(sessions.lockById("draft-1")).thenReturn(Optional.of(draft));
        service.deleteSession(owner, "draft-1");
        verify(turns).deleteBySessionId("draft-1");
        verify(sessions).delete(draft);

        var profile = new ApplicationProfile();
        profile.setId(UUID.randomUUID());
        var attempt = Session.builder().id("attempt-1").userId(userId).applicationProfile(profile).build();
        when(sessions.lockById("attempt-1")).thenReturn(Optional.of(attempt));
        assertThatThrownBy(() -> service.deleteSession(owner, "attempt-1"))
                .isInstanceOfSatisfying(ResponseStatusException.class,
                        ex -> assertThat(ex.getStatusCode().value()).isEqualTo(409));
        verify(sessions, never()).delete(attempt);
    }
}
