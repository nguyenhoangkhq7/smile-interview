package fit.iuh.modules.application;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import fit.iuh.modules.auth.entity.User;
import fit.iuh.modules.evidence.*;
import fit.iuh.modules.session.entity.*;
import fit.iuh.modules.session.repository.*;
import fit.iuh.modules.skillgap.client.SkillGapClient;
import org.junit.jupiter.api.Test;
import org.springframework.web.server.ResponseStatusException;
import java.util.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

class ApplicationProfileServiceTest {
    private final ApplicationProfileRepository profiles = mock(ApplicationProfileRepository.class);
    private final SessionRepository sessions = mock(SessionRepository.class);
    private final SessionAnalysisRepository analyses = mock(SessionAnalysisRepository.class);
    private final ProfileRubricSyncService rubricSync = mock(ProfileRubricSyncService.class);
    private final EvidenceJson json = new EvidenceJson(new ObjectMapper());
    private final ApplicationProfileService service = new ApplicationProfileService(profiles, sessions, analyses, rubricSync, json);
    private final User owner = User.builder().id(UUID.randomUUID()).build();
    private final String defaultSkillsJson = "[{\"jd_skill_id\":\"sql\",\"job_tasks\":[],\"jd_evidence_spans\":[],\"importance_weight\":1}]";

    private ApplicationProfile profile() {
        ApplicationProfile profile = new ApplicationProfile();
        profile.setId(UUID.randomUUID()); profile.setUserId(owner.getId());
        profile.setRoleTitle("Backend");
        profile.setResume(Resume.builder().id(UUID.randomUUID()).userId(owner.getId()).fileName("cv.pdf").rawText("CV").build());
        profile.setJobDescription(JobDescription.builder().id(UUID.randomUUID()).userId(owner.getId()).title("JD").rawText("JD text").build());
        profile.setGapReportJson("{}");
        return profile;
    }

    @Test void createsProfileFromOwnedAnalysisAndIsIdempotent() {
        when(profiles.saveAndFlush(any())).thenAnswer(invocation -> invocation.getArgument(0));
        when(rubricSync.reconstructSkillsNode(any(UUID.class))).thenReturn((ArrayNode) json.read(defaultSkillsJson));
        var template = profile();
        UUID sourceId = UUID.randomUUID();
        var source = Session.builder().id(sourceId).userId(owner.getId()).resume(template.getResume())
                .jobDescription(template.getJobDescription()).roleTitle("Backend").status(SessionStatus.NOT_STARTED).build();
        when(sessions.lockById(sourceId)).thenReturn(Optional.of(source));
        when(analyses.findById(sourceId)).thenReturn(Optional.of(SessionAnalysis.builder()
                .sessionId(sourceId).skillGapJson(defaultSkillsJson).gapReportJson("{}").build()));
        var request = new ApplicationProfileService.Create(sourceId, "Company A", "A");
        var result = service.create(owner, request);
        assertThat(result.title()).isEqualTo("Company A");
        assertThat(source.getAttemptNumber()).isEqualTo(1);
        assertThat(source.getResume()).isNull();
        assertThat(source.getJobDescription()).isNull();
        assertThat(source.getApplicationProfile().getCvText()).isEqualTo("CV");
        assertThat(service.create(owner, request).id()).isEqualTo(result.id());
        verify(profiles, times(1)).saveAndFlush(any());
        verify(rubricSync, times(1)).syncSkills(any(), any());
        verify(analyses, times(1)).deleteById(sourceId);
    }

    @Test void newAttemptLinksProfileWithoutDuplicatingDocumentsAndReusesPendingAttempt() {
        var profile = profile();
        when(profiles.lockById(profile.getId())).thenReturn(Optional.of(profile));
        var old = Session.builder().id(UUID.randomUUID()).applicationProfile(profile).attemptNumber(1)
                .status(SessionStatus.COMPLETED).stateVersion(2L).build();
        when(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId())).thenReturn(List.of(old));
        var created = service.newAttempt(profile.getId(), owner);
        var captor = org.mockito.ArgumentCaptor.forClass(Session.class);
        verify(sessions).save(captor.capture());
        var fresh = captor.getValue();
        assertThat(created.number()).isEqualTo(2);
        assertThat(fresh.getApplicationProfile()).isEqualTo(profile);
        assertThat(fresh.getResume()).isNull();
        assertThat(fresh.getJobDescription()).isNull();
        assertThat(fresh.getStateVersion()).isZero();
        assertThat(fresh.getPublicJson()).isNull();
        when(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId())).thenReturn(List.of(fresh, old));
        assertThat(service.newAttempt(profile.getId(), owner).id()).isEqualTo(created.id());
        verify(sessions, times(1)).save(any());
    }

    @Test void runningAttemptBlocksAnotherAndOtherUsersCannotAccess() {
        var profile = profile();
        when(profiles.lockById(profile.getId())).thenReturn(Optional.of(profile));
        when(profiles.findById(profile.getId())).thenReturn(Optional.of(profile));
        when(sessions.findByApplicationProfileIdOrderByAttemptNumberDesc(profile.getId())).thenReturn(List.of(
                Session.builder().id(UUID.randomUUID()).status(SessionStatus.IN_PROGRESS).attemptNumber(1).stateVersion(1L).build()));
        assertThatThrownBy(() -> service.newAttempt(profile.getId(), owner)).isInstanceOfSatisfying(ResponseStatusException.class,
                ex -> assertThat(ex.getStatusCode().value()).isEqualTo(409));
        var stranger = User.builder().id(UUID.randomUUID()).build();
        assertThatThrownBy(() -> service.get(profile.getId(), stranger)).isInstanceOfSatisfying(ResponseStatusException.class,
                ex -> assertThat(ex.getStatusCode().value()).isEqualTo(403));
        assertThatThrownBy(() -> service.newAttempt(profile.getId(), stranger)).isInstanceOf(ResponseStatusException.class);
        verify(sessions, never()).save(any());
    }

    @Test void profileInputNeverCallsAnalysisPipelineAgain() {
        SkillGapClient gaps = mock(SkillGapClient.class);
        var profile = profile();
        var session = Session.builder().id(UUID.randomUUID()).applicationProfile(profile).build();
        when(rubricSync.reconstructSkillsNode(profile.getId())).thenReturn((ArrayNode) json.read("""
                [{"jd_skill_id":"sql","job_tasks":[],"jd_evidence_spans":["Tối ưu SQL"],
                  "importance_weight":1,"candidate_proficiency":3,"suggested_strategy":"PROBE_DEPTH"}]
                """));
        var skills = new EvidenceInputs(gaps, analyses, rubricSync, json).skills(session);
        assertThat(skills).isEqualTo(json.read("""
                [{"jd_skill_id":"sql","job_tasks":[],"jd_evidence_spans":["Tối ưu SQL"],"importance_weight":1}]
                """));
        verifyNoInteractions(gaps);
    }

    @Test void missingAnalysisAndForeignSourceAreRejected() {
        UUID sourceId = UUID.randomUUID();
        Session source = Session.builder().id(sourceId).userId(owner.getId()).build();
        when(sessions.lockById(sourceId)).thenReturn(Optional.of(source));
        when(analyses.findById(sourceId)).thenReturn(Optional.empty());
        var request = new ApplicationProfileService.Create(sourceId, "Profile", null);
        assertThatThrownBy(() -> service.create(owner, request)).isInstanceOfSatisfying(ResponseStatusException.class,
                ex -> assertThat(ex.getStatusCode().value()).isEqualTo(422));
        assertThatThrownBy(() -> service.create(User.builder().id(UUID.randomUUID()).build(), request))
                .isInstanceOfSatisfying(ResponseStatusException.class, ex -> assertThat(ex.getStatusCode().value()).isEqualTo(403));
        verifyNoInteractions(profiles);
    }

    @Test void preservesRichModule2ContextAndPrewarmsBlueprintConditionally() {
        SkillGapClient gaps = mock(SkillGapClient.class);
        var profile = profile();
        profile.setCompany("Smile Tech");
        profile.getJobDescription().setRawText("Thiết kế hệ thống phân tán Java Spring Boot");
        var richSkills = (ArrayNode) json.read("""
                [{"jd_skill_id":"spring_boot","jd_skill_name":"Spring Boot",
                  "matched_cv_skill_name":"Java Spring","semantic_alignment":"PARTIAL",
                  "context_job":"Xây dựng REST API tại công ty cũ","job_tasks":[],
                  "jd_evidence_spans":["Spring Boot"],"importance_weight":0.9}]
                """);
        when(rubricSync.reconstructSkillsNode(profile.getId())).thenReturn(richSkills);
        var session = Session.builder().id(UUID.randomUUID()).applicationProfile(profile).build();
        var evidenceInputs = new EvidenceInputs(gaps, analyses, rubricSync, json);
        var skills = evidenceInputs.enrichPersonalization(evidenceInputs.skills(session), session);
        var first = skills.get(0);
        assertThat(first.path("jd_skill_name").asText()).isEqualTo("Spring Boot");
        assertThat(first.path("matched_cv_skill_name").asText()).isEqualTo("Java Spring");
        assertThat(first.path("semantic_alignment").asText()).isEqualTo("PARTIAL");
        assertThat(first.path("context_job").asText()).isEqualTo("Xây dựng REST API tại công ty cũ");

        EvidenceAiClient ai = mock(EvidenceAiClient.class);
        var blueprint = json.read("{\"objectives\":[{\"objective_id\":\"obj-1\",\"skill_id\":\"spring_boot\"}]}");
        when(ai.blueprint(any())).thenReturn(blueprint);
        when(profiles.savePrewarmedBlueprintIfAbsent(eq(profile.getId()), any())).thenReturn(1);
        when(profiles.findById(profile.getId())).thenReturn(Optional.of(profile));

        var prewarmService = new ApplicationProfileService(profiles, sessions, analyses, rubricSync, json, ai);
        var payload = prewarmService.buildBlueprintPayload(profile, richSkills);
        prewarmService.prewarmBlueprint(profile.getId(), payload);

        verify(ai).blueprint(payload);
        verify(profiles).savePrewarmedBlueprintIfAbsent(profile.getId(), blueprint.toString());
        verify(rubricSync).syncBlueprint(profile.getId(), blueprint);
    }
}
